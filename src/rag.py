"""Retrieval-augmented hints for Qwen: similar problems and verified failing tests.

The corpus (CodeContests) is English while contest statements are Russian, so the
query goes through a small algorithmic glossary. For each retrieved problem we
run a few of its incorrect solutions on the stored tests and keep the smallest
input where the output differs: a concrete "bug → countertest" example.
"""

import hashlib
import json
import re
import tempfile
from pathlib import Path

import knowledge
from task1 import ROOT

CACHE = ROOT / "data" / "training" / "rag_cache.json"

GLOSSARY = {
    "сортир": "sort sorting", "слиян": "merge", "массив": "array", "дерев": "tree",
    "красно": "red", "черн": "black", "чёрн": "black", "высот": "height",
    "граф": "graph", "вершин": "vertex vertices", "ребр": "edge edges", "ребер": "edge edges",
    "путь": "path", "пути": "path shortest", "кратчайш": "shortest", "расстоян": "distance",
    "двудол": "bipartite", "раскрас": "coloring color", "цвет": "color",
    "радио": "radio station", "станц": "station", "радиус": "radius",
    "окружн": "circle", "точк": "point points", "отрез": "segment",
    "многоугольн": "polygon", "прямоугольн": "rectangle", "площад": "area",
    "блок": "block blocks", "параллелепип": "box parallelepiped", "склеи": "glue connected",
    "перекрыт": "cover covering", "пересеч": "intersect intersection",
    "фибоначч": "fibonacci", "простых": "prime", "делител": "divisor gcd",
    "нод": "gcd", "евклид": "euclid gcd", "рюкзак": "knapsack", "вес": "weight",
    "стоимост": "cost price", "цен": "price", "динамич": "dp dynamic programming",
    "жадн": "greedy", "бинарн": "binary", "двоичн": "binary search", "поиск": "search",
    "строк": "string strings", "префикс": "prefix", "подстрок": "substring",
    "очеред": "queue", "стек": "stack", "куч": "heap", "запрос": "query queries",
    "сумм": "sum", "максимал": "maximum", "минимал": "minimum", "турнир": "tournament",
    "команд": "team", "очк": "points score", "матч": "match game", "время": "time",
    "минут": "minutes", "час": "hour", "интервал": "interval segment", "касс": "cashier",
    "файл": "file", "курсор": "cursor", "клавиш": "key press", "карточ": "card cards",
    "покуп": "buy purchase", "координат": "coordinates", "плоскост": "plane",
    "перестанов": "permutation", "подпоследоват": "subsequence", "четн": "even parity",
    "модул": "modulo", "остат": "remainder modulo", "перебор": "brute force",
    "геометр": "geometry", "сет": "grid", "клетк": "cell grid", "матриц": "matrix",
    "компонент": "component connected", "связн": "connected", "цикл": "cycle",
    "поток": "flow", "паросочет": "matching", "бит": "bits bitmask", "xor": "xor",
}


def query(statement):
    """English keywords for a Russian statement (English words pass through)."""
    text = statement.casefold()
    words = set(re.findall(r"[a-z]{3,}", text))
    for stem, english in GLOSSARY.items():
        if stem in text:
            words.update(english.split())
    title = re.search(r"^#\s+(.+)$", statement, re.M)
    if title:
        words.update(re.findall(r"[a-z]{3,}", title.group(1).casefold()))
    return " ".join(sorted(words))


def _load_cache():
    try:
        return json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(cache):
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE.with_suffix(".tmp")
    temporary.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    temporary.replace(CACHE)


def same(expected, actual):
    """Token comparison with a float tolerance, close to typical CF checkers."""
    a, b = expected.split(), actual.split()
    if len(a) != len(b):
        return False
    for x, y in zip(a, b):
        if x == y:
            continue
        try:
            fx, fy = float(x), float(y)
        except ValueError:
            return False
        if abs(fx - fy) > 1e-6 * max(1.0, abs(fx)):
            return False
    return True


def failures(row, runner, limit=2, programs=4, tests=40):
    """Up to ``limit`` verified (incorrect code, smallest failing input) pairs."""
    cases = sorted(
        (t for t in row.get("tests") or () if t.get("input") and t.get("output") is not None),
        key=lambda t: len(t["input"]),
    )[:tests]
    found = []
    with tempfile.TemporaryDirectory(prefix="rag-") as folder:
        for number, item in enumerate((row.get("incorrect_solutions") or ())[:programs]):
            if len(found) >= limit:
                break
            suffix = {"cpp": ".cpp", "python3": ".py"}.get(item.get("language"))
            if not suffix or len(item.get("code", "")) > 6000:
                continue
            source = Path(folder) / f"wrong{number}{suffix}"
            source.write_text(item["code"], encoding="utf-8")
            try:
                runner.command(source)
            except Exception:  # noqa: BLE001 - dataset code may not compile here
                continue
            for case in cases:
                output, error = runner.execute_contest(source, case["input"], 2, 256)
                if error or not same(case["output"], output or ""):
                    found.append({
                        "language": item["language"],
                        "code": item["code"][:2500],
                        "input": case["input"][:600],
                        "expected": case["output"][:200],
                        "actual": (error or output or "")[:200],
                    })
                    break
    return found


class Retriever:
    def __init__(self, runner=None, index=None, top=2):
        self.index = index or knowledge.BM25()
        self.runner = runner
        self.top = top
        self.cache = _load_cache()

    def hints(self, statement):
        """Compact JSON-serialisable block for the GENERATE prompt."""
        found = self.index.search(query(statement), self.top)
        block = []
        changed = False
        for row, score in found:
            key = row["id"]
            if key not in self.cache and self.runner is not None:
                self.cache[key] = failures(row, self.runner)
                changed = True
            block.append({
                "name": row.get("name"),
                "tags": row.get("tags") or [],
                "rating": row.get("rating"),
                "score": round(score, 2),
                "statement_excerpt": " ".join((row.get("statement") or "").split())[:500],
                "wrong_solution_failures": self.cache.get(key, [])[:1],
            })
        if changed:
            _save_cache(self.cache)
        return block


def fingerprint(block):
    return hashlib.sha256(json.dumps(block, sort_keys=True).encode()).hexdigest()[:12]
