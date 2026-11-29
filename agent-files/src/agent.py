"""Generate and independently verify counterexamples for the ten online tasks."""

import argparse
import collections
import functools
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError

import examples as worked
from candidates import extreme, generated, samples
from checks import CHECKS, checker, plain, same_output
from contest_runner import (
    LONG_ERROR,
    ONLINE_CPU,
    SIGN_ERROR,
    CHECKER_INSTRUCTION,
    STRESS_INSTRUCTION,
    Runner,
    ask_code,
    ask_model,
    ask_validator,
)
from task1 import ROOT

KINDS = {
    "wrong_answer": "неверный ответ",
    "numeric_parse_error": "ошибка чтения числа",
    "runtime_error": "аварийное завершение",
    "tle": "превышение времени",
}


def discover(data):
    if not data.is_dir():
        raise ValueError(f"{data}: набор задач не найден")
    return sorted(
        int(p.name)
        for p in data.iterdir()
        if p.is_dir() and re.fullmatch(r"[1-9][0-9]*", p.name)
    )


def sources(data, task):
    folder = data / str(task)

    def source(name):
        files = [
            p
            for p in (folder / (name + ".py"), folder / (name + ".cpp"))
            if p.is_file()
        ]
        if len(files) != 1:
            raise ValueError(f"{folder}/{name}: нужен один исходный файл")
        return files[0]

    ids = {
        int(m[1])
        for p in folder.iterdir()
        if (m := re.fullmatch(rf"{task}-([1-9][0-9]*)\.(?:cpp|py)", p.name))
    }
    if not ids:
        raise ValueError(f"{folder}: нет проверяемых программ")
    if data == (ROOT / "data/online").resolve() and not set(range(1, 6)) <= ids:
        raise ValueError(f"{folder}: отсутствует часть официального комплекта")
    return (
        folder.joinpath("statement.md").read_text(),
        source(f"{task}-correct"),
        [source(f"{task}-{i}") for i in sorted(ids)],
    )


def brief(output):
    return output[:350] if output is not None else None


def sample_pairs(statement):
    return re.findall(
        r"\*\*Ввод\*\*\s*`{3}[^\n]*\n(.*?)\n`{3}\s*\*\*Вывод\*\*\s*`{3}[^\n]*\n(.*?)\n`{3}",
        statement,
        re.S,
    )


def builtin_fits(task, statement):
    """Tell whether the built-in checker of this number matches the statement."""
    if task not in CHECKS:
        return False
    for data, answer in sample_pairs(statement):
        try:
            if checker(task, normalize(data), True)(answer) is not None:
                return False
        except (ValueError, IndexError):
            return False
    return True


def stated_limit(statement):
    found = re.search(
        r"(?:времени|time\s*limit)[^0-9\n]{0,40}([0-9]+(?:[.,][0-9]+)?)\s*(?:с|сек|s)",
        statement,
        re.I,
    )
    value = float(found[1].replace(",", ".")) if found else 0
    return value if 0.1 <= value <= 30 else None


class TaskRun:
    def __init__(
        self,
        number,
        ref,
        runner,
        boundary_inside=False,
        generic=False,
        validator=None,
        unique=True,
        answer_checker=None,
    ):
        self.number = number
        self.ref = ref
        self.runner = runner
        self.boundary_inside = boundary_inside
        self.generic = generic
        self.validator = validator
        self.answer_checker = answer_checker
        self.stress = []
        if answer_checker:
            notes = ["ответ проверен чекером Qwen по выводу эталона"]
        else:
            notes = ["ответ сравнивается с выводом эталона"]
            if not unique:
                notes.append("по оценке модели верных ответов может быть несколько")
        notes.append(
            "вход проверен валидатором Qwen"
            if validator
            else "формат входа отдельным валидатором не проверен"
        )
        self.assumption = ", ".join(notes) if generic else None
        self.known_inputs = []
        # Every program of a task meets the same inputs; the reference runs once.
        self.prepare = functools.lru_cache(maxsize=1024)(self.prepare_uncached)

    def prepare_uncached(self, data):
        check = None
        try:
            if self.generic:
                plain(data)
            else:
                check = checker(self.number, data, self.boundary_inside)
        except (ValueError, IndexError) as exc:
            return None, None, f"вход отклонён: {exc}"
        if self.generic and self.validator:
            problem = self.validator(data)
            if problem:
                return None, None, "вход отклонён: " + problem
        ref = self.runner.execute(self.ref, data, self.number)
        if ref.status != "ok":
            return None, None, "эталон: " + ref.detail
        if check is None and self.answer_checker:
            judge = self.answer_checker

            def check(output):
                return judge(data, ref.output, output)

            check.assumption = self.assumption
        elif check is None:
            check = same_output(ref.output)
            check.assumption = self.assumption
        else:
            problem = check(ref.output)
            if problem:
                return None, None, "эталон: " + problem
        return check, ref, None

    def evaluate(self, program, data, confirm_slow=True):
        check, ref, error = self.prepare(data)
        if error:
            return None, error
        limit = self.runner.limit(self.number)
        first = self.runner.execute(program, data, self.number)
        if first.status == "ok":
            reason = check(first.output)
            if reason is None:
                if first.cpu > limit:
                    return None, "корректный ответ, но CPU выше лимита задачи"
                return None, "корректный ответ"
            kind = "wrong_answer"
        else:
            reason = first.detail
            kind = first.status
            if reason in (SIGN_ERROR, LONG_ERROR):
                kind = "numeric_parse_error"
            if kind == "tle" and ref.cpu > limit / 2:
                return (
                    None,
                    "превышение времени, но эталон тратит больше половины лимита",
                )
            if kind == "tle" and not confirm_slow:
                return None, "превышение времени, повтор пропущен"
        notes = [getattr(check, "assumption", None)]
        risky = False
        threshold = limit * self.runner.tle_factor
        if kind == "tle":
            # The repeat may run 1.5 times past the platform's TL threshold.
            again = self.runner.execute(program, data, self.number, stretch=1.5)
            if again.status != "tle":
                return None, "повтор не подтвердил превышение времени"
            margin = again.cpu >= threshold * 1.5 - 0.05
            risky = not margin
            notes.append(
                f"время измерено локально: {'не меньше ' if margin else ''}"
                f"{again.cpu:.2f} с CPU при пороге TL {threshold:g} с "
                f"(лимит {limit:g} с), эталон {ref.cpu:.2f} с"
                + ("" if margin else "; запас меньше 1,5 раза")
            )
        else:
            again = self.runner.execute(program, data, self.number)
            if (again.status, again.output, again.detail) != (
                first.status,
                first.output,
                first.detail,
            ):
                return None, "повтор не подтвердил вывод"
        if kind != "tle" and first.note and "SIGSEGV" not in reason:
            # Allocation failure under the 256 MiB address-space limit.
            roomy = self.runner.execute(program, data, self.number, memory=2 << 30)
            if roomy.status == "runtime_error":
                notes.append("не хватает и 2 ГиБ адресного пространства")
            else:
                risky = True
                notes.append(
                    "с 2 ГиБ адресного пространства "
                    + (
                        "превышает время"
                        if roomy.status == "tle"
                        else "программа завершается: вердикт зависит от учёта памяти на судье"
                    )
                )
        elif kind != "tle" and first.note:
            risky = True
            note = first.note
            if "SIGSEGV" in reason:
                roomy = self.runner.execute(program, data, self.number, big_stack=True)
                if roomy.status == "ok":
                    note = "переполнение локального стека: с большим стеком программа завершается"
                elif roomy.status == "runtime_error" and roomy.detail == first.detail:
                    # The crash does not depend on the stack size, as on a judge with any stack.
                    risky = False
                    note = "падение повторяется и со стеком 256 МиБ"
            notes.append(note)
        if ref.cpu > limit:
            risky = True
            notes.append(
                f"эталон локально тратит {ref.cpu:.2f} с CPU при лимите {limit:g} с"
            )
        return {
            "reason": reason,
            "kind": kind,
            "risky": risky,
            "assumption": "; ".join(n for n in notes if n) or None,
            "reference": brief(ref.output),
            "actual": brief(first.output),
            "cpu": round(first.cpu, 3),
            "reference_cpu": round(ref.cpu, 3),
        }, None


def normalize(data):
    return data.replace("\r\n", "\n").strip("\n") + "\n"


def review_row(program, task, raw, origin, counts, found):
    return {
        "pair": program.stem,
        "task": task,
        "status": "confirmed" if found else "open",
        "source": origin,
        "input": raw,
        "attempts": sum(counts.values()),
        "outcomes": dict(counts),
        **(found or {}),
    }


def call_model(program, args, model):
    """One model request; None means that this program gets no more requests."""
    pause = model["retry_at"] - time.monotonic()
    if pause > 0:
        if pause > args.model_wait:
            return None
        time.sleep(pause)
    model["requests"] += 1
    try:
        reply = ask_model(
            *model["materials"],
            model["token"],
            model["feedback"],
            args.model_code,
            examples=model.get("examples"),
        )
    except HTTPError as exc:
        model["errors"].append(f"{program.stem}: HTTP {exc.code}")
        if exc.code in (401, 403):
            model["available"] = False
            return None
        if exc.code not in (408, 429) and exc.code < 500:
            # A rejected request, e.g. too long a prompt: only this program is skipped.
            return None
        # Quota and overload pass with time; later programs ask again.
        delay = exc.headers.get("Retry-After", "") if exc.headers else ""
        model["retry_at"] = time.monotonic() + (
            min(int(delay), 900) if delay.isdigit() else 120
        )
        return {}
    except (URLError, OSError) as exc:
        model["errors"].append(f"{program.stem}: {exc}")
        model["failures"] += 1
        if model["failures"] >= 3:
            model["available"] = False
        return None
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        model["errors"].append(f"{program.stem}: ответ модели: {exc}")
        return {}
    model["failures"] = 0
    model["responses"] += 1
    for key in ("prompt_tokens", "completion_tokens"):
        model["usage"][key] += reply["usage"].get(key, 0) or 0
    return reply


def examine(task, statement, reference, program, run, args, model, previous):
    counts = collections.Counter()
    seen = set()
    feedback = []
    extra = {}
    spare = None
    after_spare = 0

    def finish(data, origin, found):
        return {**review_row(program, task, data, origin, counts, found), **extra}

    def try_batch(batch, origin):
        nonlocal spare, after_spare
        for raw in batch:
            data = normalize(raw)
            if data in seen:
                continue
            seen.add(data)
            if spare:
                # A less certain finding is kept while a plain wrong answer is sought.
                after_spare += 1
                if after_spare > 20:
                    return finish(*spare)
            found, reason = run.evaluate(program, data, confirm_slow=spare is None)
            counts[reason or "подтверждено"] += 1
            if origin.endswith("Qwen") and not found and len(feedback) < 8:
                feedback.append({"input": data[:400], "result": reason})
            if found and found["risky"]:
                spare = spare or (data, origin, found)
            elif found:
                return finish(data, origin, found)
        return None

    if program.stem in previous:
        row = try_batch([previous[program.stem]], "проверено из предыдущего прогона")
        if row:
            return row
    model["materials"] = (statement, reference.read_text(), program.read_text())
    model["examples"] = worked.select(
        model.get("library", []), statement, args.examples_count
    )
    model["feedback"] = feedback
    for _ in range(args.model_rounds if model["available"] else 0):
        reply = call_model(program, args, model)
        if reply is None:
            break
        if reply.get("bug"):
            extra["model_bug"] = reply["bug"]
        row = try_batch(reply.get("inputs", []), "Qwen")
        if row:
            return row
        produced = []
        for code in reply.get("generators", []):
            for seed in (1, 2, 3):
                text, error = run.runner.script(code, args=[seed])
                if error:
                    counts["генератор Qwen: ошибка запуска"] += 1
                    if len(feedback) < 8:
                        feedback.append({"generator": code[:400], "result": error})
                    break
                produced.append(text)
        row = try_batch(produced, "генератор Qwen")
        if row:
            return row
    stages = [
        (run.known_inputs, "пример другой программы этой задачи"),
        (samples(statement), "пример условия"),
        (run.stress, "стресс-тест генератором Qwen"),
    ]
    if not run.generic:
        stages.append(
            (generated(task, args.seed, args.random_cases), "локальная генерация")
        )
        if args.extreme:
            stages.append((extreme(task, args.seed), "предельные входы"))
    for batch, origin in stages:
        row = try_batch(batch, origin)
        if row:
            return row
    if spare:
        return finish(*spare)
    return finish(None, None, None)


def write_review(folder, rows, info):
    result = {"environment": info, "pairs": rows}
    tmp = folder / "review.tmp"
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    tmp.replace(folder / "review.json")


def write_summary(folder, rows, info):
    confirmed = sum(row["status"] == "confirmed" for row in rows)
    lines = [
        "# Проверка онлайн-этапа",
        "",
        f"Обработано программ — {len(rows)}. Перепроверено из ZIP — {confirmed}.",
        f"Python {info['python']}. Компилятор — {info['compiler'] or 'не использовался'}.",
        f"Получено ответов от Qwen — {info['model']['responses']}.",
        "В таблице приведены локальные результаты. Официальный зачёт выставляет платформа.",
        "",
        "| Пара | Итог | Что установлено |",
        "| --- | --- | --- |",
    ]
    for row in rows:
        if row["status"] == "open":
            label = "Открыта"
            reason = ", ".join(
                f"{name} ({count})" for name, count in row["outcomes"].items()
            )
        else:
            label = "Подтверждена" if row["status"] == "confirmed" else "Ошибка сборки"
            reason = row["reason"]
            if row.get("kind") in KINDS:
                reason = KINDS[row["kind"]].capitalize() + ": " + reason
            if row.get("risky"):
                label = "Подтверждена локально, под риском"
            if row.get("assumption"):
                reason += ". Допущение — " + row["assumption"]
        reason = " ".join(reason.split()).replace("|", "/")
        lines.append(f"| {row['pair']} | {label} | {reason[:420]} |")
    (folder / "review.md").write_text("\n".join(lines) + "\n")


def make_archive(folder, rows):
    archive = folder / "countertests.zip"
    tmp = folder / "countertests.tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
        for row in rows:
            if row["status"] == "confirmed":
                out.writestr(row["pair"] + ".in", row["input"])
    tmp.replace(archive)
    return archive


def limit_options(values):
    limits = {}
    for value in values or []:
        found = re.fullmatch(r"([1-9][0-9]*)=([0-9]+(?:\.[0-9]+)?)", value)
        if not found or not 0.1 <= float(found[2]) <= 60:
            raise ValueError(f"--time-limit {value}: нужен вид ЗАДАЧА=СЕКУНДЫ")
        limits[int(found[1])] = float(found[2])
    return limits


class Session:
    """Per-task settings shared by a search and a replay."""

    def __init__(self, data, runner, args, model=None):
        self.data = data
        self.runner = runner
        self.args = args
        self.model = model
        self.chosen = limit_options(args.time_limit)
        self.notes = {}

    def validator(self, task, statement):
        model = self.model
        if not (model and model["available"] and self.args.model_code):
            return None, True
        script = self.runner.script
        known = [normalize(raw) for raw in samples(statement)]
        feedback, unique = None, True
        for _ in range(3):
            model["requests"] += 1
            try:
                code, unique, usage = ask_validator(statement, model["token"], feedback)
            except (
                URLError,
                OSError,
                ValueError,
                KeyError,
                TypeError,
                IndexError,
            ) as exc:
                model["errors"].append(f"валидатор задачи {task}: {exc}")
                feedback = {"error": f"ответ не разобран: {str(exc)[:300]}"}
                continue
            model["responses"] += 1
            for key in ("prompt_tokens", "completion_tokens"):
                model["usage"][key] += usage.get(key, 0) or 0
            rejected = [(raw, script(code, stdin=raw)[1]) for raw in known]
            rejected = [(raw, error) for raw, error in rejected if error]
            if rejected:
                raw, error = rejected[0]
                model["errors"].append(
                    f"валидатор задачи {task}: отклонил пример условия"
                )
                feedback = {
                    "code": code[:4000],
                    "error": f"отклонил пример условия: {error[:300]}",
                    "input": raw[:500],
                }
                continue
            if not script(code, stdin="@ не вход @\n")[1]:
                model["errors"].append(f"валидатор задачи {task}: принимает любой вход")
                feedback = {
                    "code": code[:4000],
                    "error": "принял заведомо неверный вход",
                }
                continue

            def verdict(raw, code=code):
                return "валидатор Qwen" if script(code, stdin=raw)[1] else None

            return verdict, unique
        return None, unique

    def helper(self, task, instruction, field, statement, feedback=None):
        """Ask the model for a task-level program; None if unavailable."""
        model = self.model
        if not (model and model["available"] and self.args.model_code):
            return None
        for _ in range(2):
            model["requests"] += 1
            try:
                code, usage = ask_code(
                    instruction, field, statement, model["token"], feedback
                )
            except (
                URLError,
                OSError,
                ValueError,
                KeyError,
                TypeError,
                IndexError,
            ) as exc:
                model["errors"].append(f"{field} задачи {task}: {exc}")
                feedback = {"error": f"ответ не разобран: {str(exc)[:300]}"}
                continue
            model["responses"] += 1
            for key in ("prompt_tokens", "completion_tokens"):
                model["usage"][key] += usage.get(key, 0) or 0
            return code
        return None

    def answer_checker(self, task, statement, reference):
        script = self.runner.script
        tried = []
        for raw in samples(statement):
            data = normalize(raw)
            ref = self.runner.execute(reference, data, task)
            if ref.status == "ok":
                tried.append((data, ref.output))
        feedback = None
        for _ in range(2):
            code = self.helper(
                task, CHECKER_INSTRUCTION, "checker", statement, feedback
            )
            if not code:
                return None

            def judge(data, expected, output, code=code):
                body = json.dumps(
                    {"input": data, "expected": expected, "output": output}
                )
                text, error = script(code, stdin=body, seconds=20)
                if error:
                    return "чекер Qwen не дал вердикт: " + error
                verdict = (text or "").split()
                if verdict[:1] == ["OK"]:
                    return None
                if verdict[:1] == ["WA"]:
                    return "чекер Qwen: неверный ответ"
                return "чекер Qwen не дал вердикт: " + (text or "")[:80]

            # The reference must pass on the examples, and an empty answer must fail.
            failure = None
            for data, expected in tried:
                problem = judge(data, expected, expected)
                if problem:
                    failure = f"ответ эталона отклонён: {problem}; вход {data[:300]!r}"
                    break
                if not judge(data, expected, ""):
                    failure = "пустой ответ принят"
                    break
            if not failure:
                return judge
            self.model["errors"].append(f"чекер задачи {task} не прошёл самопроверку")
            feedback = {"code": code[:4000], "error": failure}
        return None

    def stress_inputs(self, task, statement, count):
        code = self.helper(task, STRESS_INSTRUCTION, "generator", statement)
        if not code or count <= 0:
            return []
        produced, failures = [], 0
        for seed in range(1, count + 1):
            text, error = self.runner.script(code, args=[seed], seconds=5)
            if error:
                failures += 1
                if failures >= 5 and not produced:
                    self.model["errors"].append(f"генератор задачи {task}: {error}")
                    break
                continue
            data = normalize(text)
            if data.strip() and data not in produced:
                produced.append(data)
        return produced

    def task(self, number):
        statement, reference, programs = sources(self.data, number)
        generic = self.args.generic or not builtin_fits(number, statement)
        check, unique = self.validator(number, statement) if generic else (None, True)
        judge = (
            self.answer_checker(number, statement, reference)
            if generic and not unique
            else None
        )
        limit = self.chosen.get(number)
        if limit is None:
            limit = (
                stated_limit(statement) if generic else ONLINE_CPU.get(number)
            ) or 2.0
        self.runner.limits[number] = limit
        self.notes[str(number)] = {
            "checker": "сравнение с эталоном" if generic else "встроенная проверка",
            "validator": "Qwen" if check else ("нет" if generic else "встроенный"),
            "answer_checker": "Qwen" if judge else "нет",
            "cpu_limit": limit,
        }
        if generic and number in CHECKS and not self.args.generic:
            print(
                f"Задача {number}: примеры условия не проходят встроенную проверку, "
                "включено сравнение с эталоном",
                flush=True,
            )
        run = TaskRun(
            number,
            reference,
            self.runner,
            self.args.boundary_inside,
            generic,
            check,
            unique,
            judge,
        )
        if generic:
            run.stress = self.stress_inputs(number, statement, self.args.stress)
            self.notes[str(number)]["stress_inputs"] = len(run.stress)
        return statement, reference, programs, run


def replay(archive, session, verbose=True, tasks=None, failed=None):
    """Check every archive entry; with a failed list, collect misses there."""
    checked = {}
    tasks = {} if tasks is None else tasks
    with zipfile.ZipFile(archive) as inputs:
        names = inputs.namelist()
        if not names or len(set(names)) != len(names):
            raise ValueError("пустой ZIP или повтор имени")
        for entry in inputs.infolist():
            match = re.fullmatch(r"([1-9][0-9]*)-([1-9][0-9]*)\.in", entry.filename)
            if not match or entry.file_size > 2400000:
                raise ValueError(f"неверное имя или размер: {entry.filename}")
            task = int(match[1])
            if task not in tasks:
                _, _, programs, run = session.task(task)
                tasks[task] = (run, {p.stem: p for p in programs})
            run, programs = tasks[task]
            raw = inputs.read(entry).decode("ascii")
            pair = Path(entry.filename).stem
            if pair not in programs:
                raise ValueError(f"{entry.filename}: нет программы в выбранном наборе")
            found, reason = run.evaluate(programs[pair], raw)
            if not found:
                if failed is None:
                    raise ValueError(f"{entry.filename}: {reason}")
                failed.append((pair, reason))
                continue
            checked[entry.filename] = found
            if verbose:
                print(f"{entry.filename}: {found['reason']}")
    return checked


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/online")
    parser.add_argument(
        "--task", type=int, action="append", help="номер папки задачи, можно повторять"
    )
    parser.add_argument(
        "--variant", type=int, help="номер программы при выборе одной задачи"
    )
    parser.add_argument(
        "--random-cases", type=int, default=24, help="случайные примеры на пару"
    )
    parser.add_argument("--seed", type=int, default=27)
    parser.add_argument("--qwen", action="store_true")
    parser.add_argument("--model-rounds", type=int, default=2)
    parser.add_argument(
        "--examples",
        type=Path,
        help="папка с разборами ошибок (examples/) для запроса к Qwen",
    )
    parser.add_argument("--examples-count", type=int, default=8)
    parser.add_argument(
        "--stress",
        type=int,
        default=200,
        help="сколько маленьких случайных входов генератора Qwen проверить в задаче",
    )
    parser.add_argument(
        "--model-code",
        action="store_true",
        help="запускать написанные моделью генераторы и валидаторы входа",
    )
    parser.add_argument(
        "--model-wait",
        type=int,
        default=300,
        help="сколько секунд ждать восстановления квоты модели",
    )
    parser.add_argument(
        "--generic",
        action="store_true",
        help="новый набор: сравнивать вывод с эталоном без встроенных проверок",
    )
    parser.add_argument(
        "--time-limit",
        action="append",
        metavar="ЗАДАЧА=СЕКУНДЫ",
        help="лимит CPU задачи, можно повторять",
    )
    parser.add_argument(
        "--tle-factor",
        type=float,
        default=2.0,
        help="во сколько раз программа должна превысить лимит CPU локально",
    )
    parser.add_argument(
        "--no-extreme",
        dest="extreme",
        action="store_false",
        help="не проверять большие и крайние входы",
    )
    parser.add_argument("--replay", type=Path)
    parser.add_argument(
        "--resume",
        type=Path,
        help="перепроверить найденные входы из review.json и продолжить поиск",
    )
    parser.add_argument(
        "--boundary-inside",
        action="store_true",
        help="№ 10: включать границу по трактовке эталона",
    )
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts")
    args = parser.parse_args(argv)
    if sys.version_info < (3, 11):
        parser.error("Нужен Python 3.11+ для исходников организаторов")
    sys.set_int_max_str_digits(max(5010, sys.get_int_max_str_digits()))
    if args.random_cases < 0 or args.model_rounds < 1:
        parser.error("Нужны --random-cases >= 0 и --model-rounds >= 1")
    if not 1 <= args.tle_factor <= 10 or args.model_wait < 0:
        parser.error("Нужны --tle-factor от 1 до 10 и --model-wait >= 0")
    if any(n < 1 for n in args.task or []):
        parser.error("--task принимает положительный номер")
    if args.variant is not None and (len(args.task or []) != 1 or args.variant < 1):
        parser.error("--variant требует одну --task и положительный номер")
    if args.model_code and not args.qwen:
        parser.error("--model-code работает вместе с --qwen")
    if args.replay and (args.qwen or args.task or args.resume):
        parser.error("--replay проверяет все записи архива без запросов к Qwen")
    data = args.data.resolve()
    output = args.output.resolve()
    output.mkdir(exist_ok=True, parents=True)
    previous = {}
    if args.resume:
        record = json.loads(args.resume.read_text())
        previous = {
            row["pair"]: row["input"]
            for row in record["pairs"]
            if row.get("status") == "confirmed" and isinstance(row.get("input"), str)
        }
    with tempfile.TemporaryDirectory() as work:
        runner = Runner(output / "build", work, tle_factor=args.tle_factor)
        if args.replay:
            result = replay(args.replay, Session(data, runner, args))
            print(f"Повторно подтверждено {len(result)}")
            return
        token = os.environ.get("TEAM_API_KEY") or os.environ.get("HACK_TOKEN")
        if not token and args.qwen and os.environ.get("HACK_TOKEN_FILE"):
            token = Path(os.environ["HACK_TOKEN_FILE"]).read_text().strip()
        if args.qwen and not token:
            parser.error("--qwen требует TEAM_API_KEY, HACK_TOKEN или HACK_TOKEN_FILE")
        model = {
            "available": args.qwen,
            "requests": 0,
            "responses": 0,
            "errors": [],
            "usage": collections.Counter(),
            "token": token,
            "retry_at": 0.0,
            "failures": 0,
            "library": [],
        }
        if args.examples:
            library, issues = worked.load(args.examples)
            model["library"] = library
            print(f"Разборов ошибок для Qwen: {len(library)}", flush=True)
            for issue in issues:
                print("Пропущен разбор: " + issue, flush=True)
        session = Session(data, runner, args, model)
        hidden = (
            "token",
            "available",
            "retry_at",
            "failures",
            "materials",
            "feedback",
            "library",
            "examples",
        )
        folder = Path(tempfile.mkdtemp(prefix="online-", dir=output))
        print(f"Каталог прогона: {folder}", flush=True)
        info = {
            "python": sys.version.split()[0],
            "compiler": runner.version,
            "seed": args.seed,
            "random_cases": args.random_cases,
            "model_requested": args.qwen,
            "model_code": args.model_code,
            "boundary_inside": args.boundary_inside,
            "tle_factor": args.tle_factor,
            "examples": len(model["library"]),
            "tasks": session.notes,
        }
        rows = []
        runs = {}
        for task in sorted(set(args.task or discover(data))):
            statement, reference, programs, run = session.task(task)
            runs[task] = (run, {p.stem: p for p in programs})
            if args.variant is not None:
                programs = [p for p in programs if p.stem == f"{task}-{args.variant}"]
                if not programs:
                    parser.error(f"программа {task}-{args.variant} отсутствует")
            for program in programs:
                try:
                    runner.command(reference)
                    runner.command(program)
                except (
                    ValueError,
                    OSError,
                    RuntimeError,
                    subprocess.SubprocessError,
                ) as exc:
                    row = {
                        "pair": program.stem,
                        "task": task,
                        "status": "build_error",
                        "reason": str(exc),
                        "attempts": 0,
                    }
                else:
                    row = examine(
                        task, statement, reference, program, run, args, model, previous
                    )
                if (
                    row["status"] == "confirmed"
                    and row["input"] not in run.known_inputs
                ):
                    run.known_inputs.append(row["input"])
                rows.append(row)
                info["compiler"] = runner.version
                info["model"] = {k: v for k, v in model.items() if k not in hidden}
                write_review(folder, rows, info)
                kind = KINDS.get(row.get("kind"), "")
                print(
                    f"{row['pair']}: {row['status']} ({row['attempts']})"
                    + (f", {kind}" if kind else "")
                    + (", под риском" if row.get("risky") else ""),
                    flush=True,
                )
        archive = make_archive(folder, rows)
        total = sum(r["status"] == "confirmed" for r in rows)
        if total:
            # The archive is checked with the task settings used in the search.
            failed = []
            replay(archive, session, verbose=False, tasks=runs, failed=failed)
            for pair, reason in failed:
                row = next(r for r in rows if r["pair"] == pair)
                row["status"] = "open"
                row["outcomes"]["проверка архива: " + reason] = 1
            if failed:
                archive = make_archive(folder, rows)
                total -= len(failed)
        info["replayed"] = total
        write_review(folder, rows, info)
        write_summary(folder, rows, info)
        print(f"Повторно подтверждено {total}/{len(rows)}. {archive}", flush=True)
        return folder


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, zipfile.BadZipFile) as exc:
        sys.exit(str(exc))
