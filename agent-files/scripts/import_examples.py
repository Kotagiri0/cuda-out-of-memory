"""Convert a merged JSONL of bug analyses into worked-example files.

Each line has pair_id, task_name, expected_behavior, error_class, explanation
and test_summary. The test input is taken from the saved online tests.

    python3.11 scripts/import_examples.py ~/Desktop/examples_merged.jsonl \
        --data data/online/tasks --tests data/online/tests --output examples_merged
"""

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import examples as worked  # noqa: E402

# The first matching rule decides the class; the order goes from specific to general.
RULES = [
    ("overflow", r"переполн"),
    (
        "complexity_tl",
        r"O\(|Θ|не выдала ответ|кубическ|линейн\w* (перебор|число)|повторн\w* обход|перебрал\w* миллиард",
    ),
    (
        "input_parsing",
        r"int\(|разбор десятичн|преобразовани\w* строки|лимит\w* преобразовани|знак числа|чтени\w* ввода",
    ),
    ("precision", r"sqrt|вещественн|точност"),
    ("recursion_depth", r"глубин\w* рекурс|переполнени\w* стека"),
    ("array_bounds", r"размер массива|за границ|отрицательный индекс"),
    ("greedy_wrong", r"жадн"),
    (
        "edge_case",
        r"пуст|начальное значение|не учтена|пропущена проверка|граница перебора|преждевременн",
    ),
]


def classify(row):
    text = " ".join(
        str(row.get(k, "")) for k in ("error_class", "explanation", "test_summary")
    )
    for name, pattern in RULES:
        if re.search(pattern, text, re.I):
            return name
    return "wrong_formula"


def verdict(row, bug_class):
    text = row.get("test_summary", "")
    if re.search(r"ValueError|Error|заверш\w+ с (ошибкой|исключ)|упал", text):
        return "RE"
    if bug_class == "complexity_tl" or re.search(
        r"не выдала ответ|TL\b|превыш\w+ врем", text
    ):
        return "TL"
    return "WA"


def saved_test(tests, pair):
    candidates = [tests / "main" / f"{pair}.in"]
    candidates += sorted((tests / "alternatives" / pair).glob("*.in"))
    for path in candidates:
        if path.is_file():
            text = path.read_text()
            return text if len(text) <= worked.LIMITS["test"] else None
    return None


def language(data, pair):
    task = pair.split("-")[0]
    for suffix, name in ((".cpp", "cpp"), (".py", "python")):
        if (data / task / f"{pair}{suffix}").exists():
            return name
    return "cpp"


def clip(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("jsonl", type=Path)
    parser.add_argument("--data", type=Path, default=ROOT / "data/online/tasks")
    parser.add_argument("--tests", type=Path, default=ROOT / "data/online/tests")
    parser.add_argument("--output", type=Path, default=ROOT / "examples_merged")
    parser.add_argument("--author", default="merged")
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    written = 0
    for number, line in enumerate(
        args.jsonl.read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            continue
        row = json.loads(line)
        pair = row["pair_id"]
        bug_class = classify(row)
        item = {
            "id": f"{pair}.{args.author}",
            "author": args.author,
            "task_title": row["task_name"],
            "pair": pair,
            "language": language(args.data, pair),
            "bug_class": bug_class,
            "statement_brief": clip(row.get("expected_behavior"), 400),
            "bug": clip(
                f"{row.get('error_class', '')}. {row.get('explanation', '')}", 600
            ),
            "how_to_break": clip(row.get("test_summary"), 800),
            "verdict": (
                row.get("verdict")
                if row.get("verdict") in worked.VERDICTS
                else verdict(row, bug_class)
            ),
            "test": saved_test(args.tests, pair),
        }
        if item["test"] is None:
            item["test_note"] = "Сохранённого короткого теста нет; см. how_to_break."
        item["verified"] = False
        problems = worked.problems(item)
        if problems:
            print(f"строка {number} ({pair}): " + "; ".join(problems))
            continue
        path = args.output / f"{pair}.{args.author}.json"
        path.write_text(
            json.dumps(item, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        written += 1
    print(f"Записано разборов: {written} в {args.output}")


if __name__ == "__main__":
    main()
