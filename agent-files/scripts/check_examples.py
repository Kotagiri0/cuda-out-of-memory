"""Check the worked-example files and, with --data, the tests inside them.

    python3.11 scripts/check_examples.py examples
    python3.11 scripts/check_examples.py examples --data data/online/tasks

Exit code 1 if any file is malformed or any test does not break its program.
"""

import argparse
import collections
import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import examples as worked  # noqa: E402
from agent import Session, normalize  # noqa: E402
from contest_runner import Runner  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path, nargs="?", default=ROOT / "examples")
    parser.add_argument("--data", type=Path, help="набор задач для проверки тестов")
    args = parser.parse_args()

    library, issues = worked.load(args.folder)
    for issue in issues:
        print("ОШИБКА ФОРМАТА " + issue)
    classes = collections.Counter(e["bug_class"] for e in library)
    print(f"Разборов: {len(library)}; по классам: {dict(sorted(classes.items()))}")
    failed = 0
    if args.data:
        options = types.SimpleNamespace(
            time_limit=None,
            generic=False,
            model_code=False,
            boundary_inside=True,
            stress=0,
        )
        with tempfile.TemporaryDirectory() as work:
            session = Session(
                args.data.resolve(), Runner(Path(work) / "build", work), options
            )
            runs = {}
            for example in library:
                if not example.get("test"):
                    continue
                task, variant = map(int, example["pair"].split("-"))
                folder = args.data / str(task)
                statement = folder / "statement.md"
                if not statement.exists() or not worked.same_task(
                    example, statement.read_text()
                ):
                    continue
                if task not in runs:
                    runs[task] = session.task(task)
                _, _, programs, run = runs[task]
                program = {p.stem: p for p in programs}.get(example["pair"])
                try:
                    found, reason = run.evaluate(program, normalize(example["test"]))
                except (ValueError, RuntimeError) as exc:
                    failed += 1
                    print(f"НЕ СОБИРАЕТСЯ {example['id']}: {str(exc)[:300]}")
                    continue
                if found:
                    print(f"ok  {example['id']}: {found['reason']}")
                elif example["verdict"] == "TL":
                    # Time depends on the machine; the platform's verdict stands.
                    print(
                        f"не воспроизведён TL (зависит от машины) {example['id']}: {reason}"
                    )
                else:
                    failed += 1
                    print(f"НЕ ЛОМАЕТ {example['id']}: {reason}")
    sys.exit(1 if issues or failed else 0)


if __name__ == "__main__":
    main()
