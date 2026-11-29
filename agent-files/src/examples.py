"""Worked examples of bugs and the tests that caught them, for the model prompt.

Each example is one JSON file in a folder (by default examples/), so several
people or agents can add files independently and the folders merge by copying.
The format is described in examples/README.md.
"""

import json
import re
from pathlib import Path

CLASSES = {
    "overflow": "переполнение целого типа",
    "array_bounds": "выход за границы массива или контейнера",
    "complexity_tl": "лишняя асимптотика, превышение времени",
    "recursion_depth": "слишком глубокая рекурсия, переполнение стека",
    "memory": "превышение памяти",
    "edge_case": "пропущенный крайний случай: минимальные размеры, нули, равные значения",
    "wrong_formula": "неверная формула или логика",
    "greedy_wrong": "неверный жадный выбор или эвристика",
    "input_parsing": "неверное чтение ввода",
    "precision": "погрешность вещественных вычислений",
    "uninitialized_ub": "неинициализированные данные, неопределённое поведение, сброс между тестами",
    "tie_order": "неверная обработка равенств или порядка",
    "other": "другое",
}
VERDICTS = {"WA", "RE", "TL", "ML"}
LANGUAGES = {"cpp", "python"}
REQUIRED = {
    "id": str,
    "author": str,
    "task_title": str,
    "pair": str,
    "language": str,
    "bug_class": str,
    "bug": str,
    "how_to_break": str,
    "verdict": str,
}
OPTIONAL = {
    "buggy_snippet": str,
    "statement_brief": str,
    "test": str,
    "test_note": str,
    "verified": bool,
}
LIMITS = {"buggy_snippet": 1200, "bug": 600, "how_to_break": 800, "test": 1500}


def problems(item):
    """Reasons why an example is unusable; an empty list means it is fine."""
    if not isinstance(item, dict):
        return ["не JSON-объект"]
    found = []
    for key, kind in REQUIRED.items():
        if not isinstance(item.get(key), kind) or not str(item.get(key)).strip():
            found.append(f"нет поля {key}")
    for key, kind in OPTIONAL.items():
        if key in item and item[key] is not None and not isinstance(item[key], kind):
            found.append(f"поле {key} должно быть {kind.__name__}")
    unknown = set(item) - set(REQUIRED) - set(OPTIONAL)
    if unknown:
        found.append("лишние поля: " + ", ".join(sorted(unknown)))
    if item.get("bug_class") not in CLASSES:
        found.append(f"bug_class не из списка: {item.get('bug_class')}")
    if item.get("verdict") not in VERDICTS:
        found.append(f"verdict не из списка: {item.get('verdict')}")
    if item.get("language") not in LANGUAGES:
        found.append(f"language не из списка: {item.get('language')}")
    if not re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*", str(item.get("pair", ""))):
        found.append("pair должен иметь вид 8-3")
    for key, limit in LIMITS.items():
        if isinstance(item.get(key), str) and len(item[key]) > limit:
            found.append(f"{key} длиннее {limit} символов")
    return found


def load(folder):
    """All examples from *.json files of a folder (each file: object or list)."""
    examples, issues = [], []
    folder = Path(folder)
    if not folder.is_dir():
        return [], [f"{folder}: папка не найдена"]
    seen = {}
    for path in sorted(folder.rglob("*.json")):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            issues.append(f"{path.name}: не JSON: {exc}")
            continue
        for item in value if isinstance(value, list) else [value]:
            bad = problems(item)
            if bad:
                issues.append(
                    f"{path.name}: {item.get('id') if isinstance(item, dict) else '?'}: "
                    + "; ".join(bad)
                )
                continue
            if item["id"] in seen:
                issues.append(
                    f"{path.name}: id {item['id']} уже есть в {seen[item['id']]}"
                )
                continue
            seen[item["id"]] = path.name
            examples.append(item)
    return examples, issues


def same_task(example, statement):
    """True if the example comes from the task being attacked (by its title)."""
    title = example["task_title"].strip().lower()
    head = "\n".join(statement.splitlines()[:6]).lower()
    return bool(title) and title in head


def select(examples, statement, limit=8):
    """Diverse examples from other tasks: one per bug class in turn."""
    pool = sorted(
        (e for e in examples if not same_task(e, statement)),
        key=lambda e: (not e.get("verified", False), e["id"]),
    )
    by_class = {}
    for example in pool:
        by_class.setdefault(example["bug_class"], []).append(example)
    chosen = []
    while len(chosen) < limit and any(by_class.values()):
        for name in sorted(by_class):
            if by_class[name] and len(chosen) < limit:
                chosen.append(by_class[name].pop(0))
    return [for_prompt(e) for e in chosen]


def for_prompt(example):
    shown = {
        "bug_class": CLASSES[example["bug_class"]],
        "language": example["language"],
        "bug": example["bug"],
        "how_to_break": example["how_to_break"],
        "verdict": example["verdict"],
    }
    if example.get("buggy_snippet"):
        shown["buggy_snippet"] = example["buggy_snippet"]
    if example.get("statement_brief"):
        shown["task"] = example["statement_brief"][:400]
    if example.get("test"):
        shown["test"] = example["test"][:600]
    return shown
