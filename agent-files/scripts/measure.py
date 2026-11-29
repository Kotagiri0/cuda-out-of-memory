"""Measure one agent configuration on a task set and write a comparison row.

Every task runs as its own agent process, several at a time. Afterwards each
confirmed input is checked again with the built-in validators where the task
has them (the online tasks), so a pair counts only if its input is valid.

    python3.11 scripts/measure.py --label before --data data/online -- --qwen --generic
"""

import argparse
import collections
import concurrent.futures
import json
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent import Session, discover, replay  # noqa: E402
from checks import CHECKS  # noqa: E402
from contest_runner import Runner  # noqa: E402


def run_task(task, data, folder, extra):
    out = folder / str(task)
    out.mkdir(parents=True, exist_ok=True)
    log = folder / f"task{task}.log"
    command = [sys.executable, str(ROOT / "src/agent.py"), "--data", str(data)]
    command += ["--task", str(task), "--output", str(out), *extra]
    start = time.monotonic()
    with log.open("w") as stream:
        code = subprocess.run(
            command, stdout=stream, stderr=subprocess.STDOUT
        ).returncode
    seconds = time.monotonic() - start
    reviews = sorted(out.glob("online-*/review.json"), key=lambda p: p.stat().st_mtime)
    return task, code, seconds, reviews[-1] if reviews else None


def revalidate(data, archive):
    """Pairs whose input also passes the built-in validator and checker."""
    args = types.SimpleNamespace(
        time_limit=None,
        generic=False,
        model_code=False,
        boundary_inside=False,
        stress=0,
    )
    with tempfile.TemporaryDirectory() as work:
        runner = Runner(Path(work) / "build", work)
        failed = []
        checked = replay(
            archive, Session(data, runner, args), verbose=False, failed=failed
        )
    return {Path(name).stem for name in checked}, dict(failed)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--label", required=True, help="имя конфигурации, например before"
    )
    parser.add_argument("--data", type=Path, default=ROOT / "data/online")
    parser.add_argument("--tasks", type=int, nargs="*")
    parser.add_argument("--jobs", type=int, default=5)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/measure")
    parser.add_argument("extra", nargs=argparse.REMAINDER, help="после -- флаги агента")
    args = parser.parse_args()
    extra = args.extra[1:] if args.extra[:1] == ["--"] else args.extra
    data = args.data.resolve()
    tasks = args.tasks or discover(data)
    folder = (args.output / args.label).resolve()
    folder.mkdir(parents=True, exist_ok=True)

    start = time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        results = list(pool.map(lambda t: run_task(t, data, folder, extra), tasks))
    wall = time.monotonic() - start

    rows, usage, sources, problems = (
        [],
        collections.Counter(),
        collections.Counter(),
        [],
    )
    requests = responses = 0
    for task, code, seconds, review in results:
        if code or review is None:
            problems.append(
                f"задача {task}: агент завершился с кодом {code}, см. task{task}.log"
            )
            continue
        record = json.loads(review.read_text())
        model = record["environment"].get("model") or {}
        usage.update(model.get("usage") or {})
        requests += model.get("requests", 0)
        responses += model.get("responses", 0)
        problems += model.get("errors", [])
        confirmed = [p for p in record["pairs"] if p["status"] == "confirmed"]
        valid, rejected = set(), {}
        archive = review.parent / "countertests.zip"
        if task in CHECKS and confirmed and archive.exists():
            valid, rejected = revalidate(data, archive)
        for pair in record["pairs"]:
            found = pair["status"] == "confirmed"
            if found:
                sources[pair.get("source")] += 1
            rows.append(
                {
                    "pair": pair["pair"],
                    "found": found,
                    "valid": (pair["pair"] in valid) if task in CHECKS else None,
                    "rejected_by_builtin": rejected.get(pair["pair"]),
                    "kind": pair.get("kind"),
                    "source": pair.get("source"),
                    "task_seconds": round(seconds),
                }
            )

    found = sum(r["found"] for r in rows)
    checked = [r for r in rows if r["valid"] is not None]
    summary = {
        "label": args.label,
        "agent_flags": extra,
        "pairs": len(rows),
        "found": found,
        "valid_by_builtin": sum(bool(r["valid"]) for r in checked) if checked else None,
        "by_source": dict(sources),
        "prompt_tokens": usage.get("prompt_tokens", 0),
        "completion_tokens": usage.get("completion_tokens", 0),
        "requests": requests,
        "responses": responses,
        "wall_seconds": round(wall),
        "problems": problems,
        "rows": rows,
    }
    (folder / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2)
    )

    print(f"\nКонфигурация: {args.label}  флаги агента: {' '.join(extra) or '(нет)'}")
    print(f"Найдено пар: {found} из {len(rows)}")
    if summary["valid_by_builtin"] is not None:
        print(f"Из них прошли встроенную проверку входа: {summary['valid_by_builtin']}")
    print(f"По источникам: {dict(sources)}")
    print(
        f"Токены: вход {summary['prompt_tokens']}, выход {summary['completion_tokens']}; "
        f"запросов {requests}, ответов {responses}"
    )
    print(f"Время: {wall / 60:.1f} мин")
    if problems:
        print(f"Ошибки ({len(problems)}): " + "; ".join(problems[:5]))
    print(f"Подробности: {folder / 'summary.json'}")


if __name__ == "__main__":
    main()
