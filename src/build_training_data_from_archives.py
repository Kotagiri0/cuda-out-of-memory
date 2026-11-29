"""Verify archived contest inputs and export training and evaluation JSONL."""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from agent import TaskRun
from contest_runner import Runner, sources

TASK_MEMBER = re.compile(
    r"(?:tasks/)?([1-9][0-9]*)/(statement\.md|[1-9][0-9]*-(?:correct|[1-9][0-9]*)\.(?:py|cpp))"
)
MAIN_TEST = re.compile(r"(?:tests/(?:main|submission-example)/)?([1-9][0-9]*-[1-9][0-9]*)\.in")
ALT_TEST = re.compile(r"tests/alternatives/([1-9][0-9]*-[1-9][0-9]*)/variant-[0-9]+\.in")
LANGUAGE = {".py": "python", ".cpp": "cpp"}
SYSTEM = (
    "Найди допустимый вход, на котором проверяемое решение алгоритмической "
    "задачи даёт неверный ответ или завершается с ошибкой, а эталон работает "
    "корректно. Верни только stdin без Markdown и пояснений."
)


def task_catalog(bundle, folder):
    with ZipFile(bundle) as archive:
        for member in archive.infolist():
            match = TASK_MEMBER.fullmatch(member.filename)
            if not match:
                continue
            task, name = match.groups()
            target = folder / task / name
            if target.exists() or member.file_size > 4 * 1024 * 1024:
                raise ValueError(f"Недопустимый или повторный файл: {member.filename}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(member))
    if not folder.is_dir():
        raise ValueError(f"В архиве нет задач: {bundle}")
    return {task: sources(folder, task) for task in sorted(int(p.name) for p in folder.iterdir())}


def prompts(catalog, stage):
    for task, (statement, reference, solutions) in catalog.items():
        key = hashlib.sha256(" ".join(statement.casefold().split()).encode()).hexdigest()
        reference_source = reference.read_text(encoding="utf-8")
        for solution in solutions:
            target_source = solution.read_text(encoding="utf-8")
            yield {
                "messages": [
                    {"role": "system", "content": SYSTEM},
                    {
                        "role": "user",
                        "content": (
                            f"Условие:\n{statement}\n\n"
                            f"Эталон ({LANGUAGE[reference.suffix]}):\n{reference_source}\n\n"
                            f"Проверяемое решение ({LANGUAGE[solution.suffix]}):\n{target_source}"
                        ),
                    },
                ],
                "metadata": {
                    "stage": stage,
                    "problem_key": key,
                    "task": task,
                    "pair": solution.stem,
                    "reference_language": LANGUAGE[reference.suffix],
                    "target_language": LANGUAGE[solution.suffix],
                },
            }


def gather_inputs(bundles):
    candidates = defaultdict(list)
    for bundle in bundles:
        with ZipFile(bundle) as archive:
            for member in archive.infolist():
                match = MAIN_TEST.fullmatch(member.filename) or ALT_TEST.fullmatch(member.filename)
                if not match:
                    continue
                if member.file_size > 15 * 1024 * 1024:
                    raise ValueError(f"Слишком большой вход: {bundle.name}/{member.filename}")
                raw = archive.read(member).decode("ascii")
                candidates[(match[1], raw)].append(f"{bundle.name}/{member.filename}")
    return candidates


def verify(catalog, prompt_rows, candidates, work, build):
    runner = Runner(build, work)
    runs = {task: TaskRun(task, reference, runner) for task, (_, reference, _) in catalog.items()}
    programs = {p.stem: (task, p) for task, (_, _, paths) in catalog.items() for p in paths}
    for (pair, raw), origins in candidates.items():
        if pair not in programs:
            raise ValueError(f"Для {pair} нет исходной программы")
        task, program = programs[pair]
        result, reason = runs[task].evaluate(program, raw)
        if result and not result["assumption"]:
            row = prompt_rows[pair]
            yield {
                "messages": [*row["messages"], {"role": "assistant", "content": raw}],
                "metadata": {**row["metadata"], "origins": origins, "verification": result},
            }, None
        else:
            yield None, {
                "pair": pair,
                "stdin": raw,
                "origins": origins,
                "reason": reason or result["assumption"],
            }


def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")


def export(args):
    destination = args.out.resolve()
    if destination.exists():
        raise ValueError(f"Укажите новый каталог. Уже существует: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temporary:
        work = Path(temporary)
        online = task_catalog(args.online, work / "online")
        tasks = list(prompts(online, "online"))
        by_pair = {row["metadata"]["pair"]: row for row in tasks}
        bundles = list(dict.fromkeys(path.resolve() for path in [args.online, *args.tests]))
        candidates = gather_inputs(bundles)
        if not candidates:
            raise ValueError("В архивах нет файлов .in для проверки")

        evaluation = []
        if args.final:
            final = task_catalog(args.final, work / "final")
            evaluation = list(prompts(final, "final"))
            online_keys = {row["metadata"]["problem_key"] for row in tasks}
            if any(row["metadata"]["problem_key"] in online_keys for row in evaluation):
                raise ValueError("Задача финала совпала с задачей онлайн-этапа")

        valid, rejected = [], []
        for example, failure in verify(online, by_pair, candidates, work, work / "build"):
            (valid if example is not None else rejected).append(example or failure)
        if not valid:
            raise ValueError("Ни один контртест не подтвердился")

        problem_keys = sorted({row["metadata"]["problem_key"] for row in valid})
        holdout_count = max(1, len(problem_keys) // 5) if len(problem_keys) > 1 else 0
        holdout = set(problem_keys[:holdout_count])
        train, validation = [], []
        for row in valid:
            group = validation if row["metadata"]["problem_key"] in holdout else train
            group.append(row)

        files = {
            "train.jsonl": train,
            "validation.jsonl": validation,
            "online_tasks.jsonl": tasks,
            "rejected_candidates.jsonl": rejected,
        }
        if args.final:
            files["evaluation.jsonl"] = evaluation
        package = work / "output"
        package.mkdir()
        for name, rows in files.items():
            write_jsonl(package / name, rows)
        rejected_counts = Counter(row["reason"] for row in rejected)
        manifest = {
            "online_problems": len(online),
            "online_programs": len(tasks),
            "unique_candidates": len(candidates),
            "confirmed_programs": len({row["metadata"]["pair"] for row in valid}),
            "validation_tasks": sorted({row["metadata"]["task"] for row in validation}),
            "records": {name: len(rows) for name, rows in files.items()},
            "rejected_reasons": dict(rejected_counts),
            "inputs_sha256": {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in bundles + ([args.final] if args.final else [])
            },
        }
        (package / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        package.rename(destination)
    print(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"Готово: {destination}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", type=Path, required=True, help="архив онлайн-этапа с задачами")
    parser.add_argument("--tests", type=Path, action="append", default=[], help="дополнительный ZIP с .in")
    parser.add_argument("--final", type=Path, help="архив задач финала")
    parser.add_argument("--out", type=Path, default=Path("artifacts/training-data"))
    args = parser.parse_args()
    sys.set_int_max_str_digits(max(5010, sys.get_int_max_str_digits()))
    try:
        export(args)
    except (OSError, ValueError, RuntimeError, BadZipFile) as exc:
        parser.exit(1, f"Ошибка: {exc}\n")


if __name__ == "__main__":
    main()
