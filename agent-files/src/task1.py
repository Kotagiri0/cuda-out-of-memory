"""Find and replay wrong numerical answers for the ambulance contest task."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "data/online/1"
MODEL = "Qwen/Qwen3-Coder-Next"
API = "https://hack-contest.hse-hack-club.ru/v1/chat/completions"


def parse_case(line):
    if not re.fullmatch(r"[0-9]{1,7}(?:[ \t]+[0-9]{1,7}){4}", line.strip()):
        raise ValueError("Ожидалась строка из пяти натуральных чисел")
    case = tuple(map(int, line.split()))
    if not all(1 <= number <= 10**6 for number in case):
        raise ValueError("Числа должны лежать в диапазоне от 1 до 10⁶")
    return case


def address(flat, floors, per_floor):
    entrance, floor = divmod((flat - 1) // per_floor, floors)
    return entrance + 1, floor + 1


def expected(case):
    first, floors, known, entrance, floor = case
    places = set()
    # Larger capacities put both apartments on the very first floor.
    for capacity in range(1, max(first, known) + 1):
        if address(known, floors, capacity) == (entrance, floor):
            places.add(address(first, floors, capacity))
    if not places:
        return (-1, -1)
    entrances, levels = zip(*places)
    return (
        entrances[0] if min(entrances) == max(entrances) else 0,
        levels[0] if min(levels) == max(levels) else 0,
    )


def local_cases():
    for floors in (2, 1, 3):
        yield (1, floors, 1, 1, 1)
        yield (floors + 1, floors, floors + 1, 1, floors + 1)
        for capacity in (1, 2, 10, 100, 1000):
            for floor in (1, floors):
                known = floor * capacity
                for first in (known, 1, known + 1):
                    yield (first, floors, known, 1, floor)


def model_cases(source, token):
    prompt = (
        "Предложи до 12 допустимых входов задачи, на которых программа "
        "печатает неверные числа. Одна строка из пяти чисел на вход. "
        "Только строки входов, без кода и объяснений."
    )
    materials = {
        "условие": (TASK / "statement.md").read_text(),
        "эталон": (TASK / "1-correct.py").read_text(),
        "программа": source.read_text(),
    }
    payload = {
        "model": MODEL,
        "max_tokens": 1500,
        "messages": [
            {"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(materials, ensure_ascii=False)},
        ],
    }
    request = Request(
        API,
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    with urlopen(request, timeout=120) as response:
        message = json.load(response)["choices"][0]["message"]["content"]
    for line in message.splitlines():
        try:
            yield parse_case(line)
        except ValueError:
            continue


def run(source, line):
    try:
        result = subprocess.run(
            [sys.executable, "-I", str(source)],
            input=line,
            text=True,
            capture_output=True,
            timeout=3,
            env={},
        )
    except subprocess.TimeoutExpired:
        return None
    if result.returncode:
        return None
    try:
        return tuple(map(int, result.stdout.split()))
    except ValueError:
        return None


def confirm(source, case):
    line = " ".join(map(str, case)) + "\n"
    answer = expected(case)
    if run(TASK / "1-correct.py", line) != answer:
        return None
    actual = run(source, line)
    if actual is None or len(actual) != 2 or actual == answer:
        return None
    print(f"{source.stem}.in | {line.strip()} | эталон {answer} | программа {actual}")
    return line


def replay(archive, programs):
    with zipfile.ZipFile(archive) as bundle:
        names = {p.stem + ".in" for p in programs}
        if sorted(bundle.namelist()) != sorted(names):
            raise ValueError("В ZIP ожидается по одному файлу на каждую программу")
        for source in programs:
            case = parse_case(bundle.read(source.stem + ".in").decode("ascii"))
            if not confirm(source, case):
                raise ValueError(
                    f"{source.stem}: расхождение численных ответов не подтверждено"
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--qwen", action="store_true", help="получить варианты у конкурсной модели"
    )
    mode.add_argument("--replay", type=Path, help="повторно проверить готовый ZIP")
    args = parser.parse_args()
    programs = sorted(TASK.glob("1-[1-5].py"))
    if len(programs) != 5:
        parser.error(f"Распакуйте пять программ задачи № 1 в {TASK}")
    if args.replay:
        replay(args.replay, programs)
        return
    token = os.environ.get("TEAM_API_KEY") or os.environ.get("HACK_TOKEN")
    if args.qwen and not token:
        parser.error("Для --qwen нужен TEAM_API_KEY или HACK_TOKEN")
    found = {}
    for source in programs:
        cases = model_cases(source, token) if args.qwen else local_cases()
        seen = set()
        for case in cases:
            if case in seen:
                continue
            seen.add(case)
            line = confirm(source, case)
            if line:
                found[source.stem + ".in"] = line
                break
    if len(found) != len(programs):
        missing = [p.stem for p in programs if p.stem + ".in" not in found]
        raise SystemExit("Полный пакет не собран. Остались: " + ", ".join(missing))
    origin = "qwen" if args.qwen else "local"
    output = ROOT / "artifacts" / f"task1-{origin}.zip"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temporary_dir:
        temporary_zip = Path(temporary_dir) / output.name
        with zipfile.ZipFile(temporary_zip, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name, line in found.items():
                bundle.writestr(name, line)
        temporary_zip.replace(output)
    print(output)


if __name__ == "__main__":
    main()
