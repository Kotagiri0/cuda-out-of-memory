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
import zipfile
from pathlib import Path
from urllib.error import URLError

from candidates import generated, samples
from checks import checker
from contest_runner import Runner, prompt_candidates
from task1 import ROOT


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


class TaskRun:
    def __init__(self, number, ref, runner, boundary_inside=False):
        self.number = number
        self.ref = ref
        self.runner = runner
        self.boundary_inside = boundary_inside
        self.known_inputs = []
        self.prepare = functools.lru_cache(maxsize=24)(self.prepare_uncached)

    def prepare_uncached(self, data):
        try:
            check = checker(self.number, data, self.boundary_inside)
        except (ValueError, IndexError) as exc:
            return None, None, f"вход отклонён: {exc}"
        answer, error = self.runner.execute(self.ref, data, self.number)
        if error:
            return None, None, "эталон: " + error
        problem = check(answer)
        if problem:
            return None, None, "эталон: " + problem
        return check, answer, None

    def evaluate(self, program, data):
        check, answer, error = self.prepare(data)
        if error:
            return None, error
        out, error = self.runner.execute(program, data, self.number)
        numeric_parse_error = error in (
            "не обработан знак целого числа",
            "не обработано допустимое длинное целое число",
        )
        if error and not numeric_parse_error:
            return None, error
        reason = error if numeric_parse_error else check(out)
        if reason is None:
            return None, "корректный ответ"
        again, repeat_error = self.runner.execute(program, data, self.number)
        if repeat_error != error or again != out:
            return None, "повтор не подтвердил вывод"
        return {
            "reason": reason,
            "kind": "numeric_parse_error" if error else "wrong_answer",
            "assumption": getattr(check, "assumption", None),
            "reference": brief(answer),
            "actual": brief(out),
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


def examine(task, statement, reference, program, run, args, model, previous):
    counts = collections.Counter()
    seen = set()
    feedback = []

    def try_batch(batch, origin):
        for raw in batch:
            data = normalize(raw)
            if data in seen:
                continue
            seen.add(data)
            found, reason = run.evaluate(program, data)
            counts[reason or "подтверждено"] += 1
            if origin == "Qwen" and not found and len(feedback) < 8:
                feedback.append({"input": data[:400], "result": reason})
            if found:
                return review_row(program, task, data, origin, counts, found)
        return None

    if program.stem in previous:
        row = try_batch([previous[program.stem]], "проверено из предыдущего прогона")
        if row:
            return row
    for _ in range(args.model_rounds if model["available"] else 0):
        model["requests"] += 1
        try:
            hints, usage = prompt_candidates(
                statement,
                reference.read_text(),
                program.read_text(),
                model["token"],
                feedback,
            )
        except (URLError, OSError) as exc:
            model["errors"].append(f"{program.stem}: {exc}")
            model["available"] = False
            break
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            model["errors"].append(f"{program.stem}: ответ модели: {exc}")
            continue
        model["responses"] += 1
        for key in ("prompt_tokens", "completion_tokens"):
            model["usage"][key] += usage.get(key, 0) or 0
        row = try_batch(hints, "Qwen")
        if row:
            return row
    row = try_batch(run.known_inputs, "пример другой программы этой задачи")
    if row:
        return row
    row = try_batch(samples(statement), "пример условия")
    if row:
        return row
    row = try_batch(
        generated(task, args.seed, args.random_cases), "локальная генерация"
    )
    return row or review_row(program, task, None, None, counts, None)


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


def replay(archive, data, runner, verbose=True, boundary_inside=False):
    checked = {}
    tasks = {}
    with zipfile.ZipFile(archive) as inputs:
        names = inputs.namelist()
        if not names or len(set(names)) != len(names):
            raise ValueError("пустой ZIP или повтор имени")
        for entry in inputs.infolist():
            match = re.fullmatch(r"(10|[1-9])-([1-9][0-9]*)\.in", entry.filename)
            if not match or entry.file_size > 2400000:
                raise ValueError(f"неверное имя или размер: {entry.filename}")
            task = int(match[1])
            if task not in tasks:
                _, reference, programs = sources(data, task)
                tasks[task] = (
                    TaskRun(task, reference, runner, boundary_inside),
                    {p.stem: p for p in programs},
                )
            run, programs = tasks[task]
            raw = inputs.read(entry).decode("ascii")
            pair = Path(entry.filename).stem
            if pair not in programs:
                raise ValueError(f"{entry.filename}: нет программы в выбранном наборе")
            found, reason = run.evaluate(programs[pair], raw)
            if not found:
                raise ValueError(f"{entry.filename}: {reason}")
            checked[entry.filename] = found
            if verbose:
                print(f"{entry.filename}: {found['reason']}")
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/online")
    parser.add_argument("--task", type=int, choices=range(1, 11), action="append")
    parser.add_argument(
        "--variant", type=int, help="номер программы при выборе одной задачи"
    )
    parser.add_argument(
        "--random-cases", type=int, default=24, help="случайные примеры на пару"
    )
    parser.add_argument("--seed", type=int, default=27)
    parser.add_argument("--qwen", action="store_true")
    parser.add_argument("--model-rounds", type=int, default=2)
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
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Нужен Python 3.11+ для исходников организаторов")
    sys.set_int_max_str_digits(max(5010, sys.get_int_max_str_digits()))
    if args.random_cases < 0 or args.model_rounds < 1:
        parser.error("Нужны --random-cases >= 0 и --model-rounds >= 1")
    if args.variant is not None and (len(args.task or []) != 1 or args.variant < 1):
        parser.error("--variant требует одну --task и положительный номер")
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
        runner = Runner(output / "build", work)
        if args.replay:
            result = replay(
                args.replay, data, runner, boundary_inside=args.boundary_inside
            )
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
        }
        folder = Path(tempfile.mkdtemp(prefix="online-", dir=output))
        print(f"Каталог прогона: {folder}", flush=True)
        info = {
            "python": sys.version.split()[0],
            "compiler": runner.version,
            "seed": args.seed,
            "random_cases": args.random_cases,
            "model_requested": args.qwen,
            "boundary_inside": args.boundary_inside,
        }
        rows = []
        for task in sorted(set(args.task or range(1, 11))):
            statement, reference, programs = sources(data, task)
            if args.variant is not None:
                programs = [p for p in programs if p.stem == f"{task}-{args.variant}"]
                if not programs:
                    parser.error(f"программа {task}-{args.variant} отсутствует")
            run = TaskRun(task, reference, runner, args.boundary_inside)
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
                info["model"] = {
                    k: v for k, v in model.items() if k not in ("token", "available")
                }
                write_review(folder, rows, info)
                print(f"{row['pair']}: {row['status']} ({row['attempts']})", flush=True)
        archive = make_archive(folder, rows)
        total = sum(r["status"] == "confirmed" for r in rows)
        if total:
            replay(
                archive,
                data,
                runner,
                verbose=False,
                boundary_inside=args.boundary_inside,
            )
        info["replayed"] = total
        write_review(folder, rows, info)
        write_summary(folder, rows, info)
        print(f"Повторно подтверждено {total}/{len(rows)}. {archive}", flush=True)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, RuntimeError, zipfile.BadZipFile) as exc:
        sys.exit(str(exc))
