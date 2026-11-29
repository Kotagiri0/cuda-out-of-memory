"""Read-only access to the CodeContests knowledge base: stats, snapshot, BM25, RAG."""

import json
import math
import re
import sqlite3
import time
from collections import Counter
from pathlib import Path

from task1 import ROOT

DB = ROOT / "data" / "training" / "dataset.sqlite3"
SNAPSHOT = ROOT / "data" / "training" / "snapshot.sqlite3"

# Russian tokens that carry no discriminating power but dominate short statements.
STOP = frozenset("""
и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по
только ее мне было вот от меня еще нет о из ему теперь когда даже ну вдруг ли если
уже или ни быть был него до вас нибудь опять уж вам ведь там потом себя ничего ей
может они тут где есть надо ней для мы тебя их чем была сам чтоб без будто чего раз
тоже себе под будет ж тогда кто этот того потому этого какой совсем ним здесь этом
один почти мой тем чтобы нее сейчас были куда зачем всех никогда можно при наконец
два об другой хоть после над больше тот через эти нас про всего них какая много
разве три эту моя впрочем хорошо свою этой перед иногда лучше чуть том нельзя такой
им более всегда конечно всю между задача задачи вход выход формат ввода вывода
программа пример примеры данные числа число ответ ограничения гарантируется
первой первой строке содержит строк разделенных пробелами нужно найти вывести
""".split())


def connect(path=DB, **kwargs):
    """Open any knowledge base read-only with a bounded wait for the live writer."""
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=60, **kwargs)


def snapshot(destination=SNAPSHOT, attempts=5):
    """Copy the live database through the SQLite Backup API.

    The parser keeps writing, so a failed attempt is retried; an interrupted copy
    leaves only a temporary file that is removed before the next attempt.
    """
    destination.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(attempts):
        temporary = destination.with_suffix(f".tmp{attempt}")
        temporary.unlink(missing_ok=True)
        try:
            source = connect()
            try:
                target = sqlite3.connect(temporary)
                try:
                    source.backup(target)
                finally:
                    target.close()
            finally:
                source.close()
            check = sqlite3.connect(f"file:{temporary}?mode=ro", uri=True)
            try:
                (count,) = check.execute("SELECT COUNT(*) FROM problems").fetchone()
                (ok,) = check.execute("PRAGMA integrity_check").fetchone()
            finally:
                check.close()
            if ok != "ok":
                raise RuntimeError(f"копия повреждена: {ok}")
        except (sqlite3.Error, RuntimeError, OSError) as exc:
            temporary.unlink(missing_ok=True)
            if attempt + 1 == attempts:
                raise RuntimeError(f"не удалось снять копию: {exc}") from exc
            time.sleep(2 * (attempt + 1))
            continue
        temporary.replace(destination)
        return destination, count
    raise RuntimeError("не удалось снять копию")


def stats(path=DB):
    db = connect(path)
    try:
        total = correct = incorrect = tests = statements = 0
        tags, ratings = Counter(), Counter()
        for (raw,) in db.execute("SELECT payload FROM problems ORDER BY id"):
            row = json.loads(raw)
            total += 1
            statements += bool(row.get("statement"))
            correct += len(row.get("correct_solutions") or ())
            incorrect += len(row.get("incorrect_solutions") or ())
            tests += len(row.get("tests") or ())
            for tag in row.get("tags") or ():
                tags[tag] += 1
            if row.get("rating"):
                ratings[row["rating"] // 100 * 100] += 1
    finally:
        db.close()
    return {
        "problems": total, "with_statement": statements,
        "correct_solutions": correct, "incorrect_solutions": incorrect,
        "tests": tests, "top_tags": tags.most_common(25),
        "ratings": sorted(ratings.items()),
    }


def rows(path=DB):
    db = connect(path)
    try:
        for (raw,) in db.execute("SELECT payload FROM problems ORDER BY id"):
            yield json.loads(raw)
    finally:
        db.close()


def tokens(text):
    """Lower-case ASCII/Cyrillic word tokens without the most frequent stop words."""
    found = re.findall(r"[a-zа-яё]{3,}", text.casefold())
    return [word for word in found if word not in STOP]


def document(row):
    """Fields of a problem that the retrieval index looks at."""
    tags = " ".join(row.get("tags") or ())
    return " ".join(
        part for part in (row.get("name"), tags, row.get("statement")) if part
    )


class BM25:
    """Inverted index over every payload, built in memory once and fully incremental.

    Paragraph order is the corpus order, so a paragraph number indexes straight
    into ``paragraphs``; only the inverted index carries the payload separately.
    """

    def __init__(self, path=DB, prune=200):
        start = time.monotonic()
        self.paragraphs = []
        lengths = []
        postings = {}
        for row in rows(path):
            words = tokens(document(row))
            if len(words) < 3:
                continue
            number = len(self.paragraphs)
            self.paragraphs.append(row)
            lengths.append(len(words))
            for word, count in Counter(words).items():
                postings.setdefault(word, {})[number] = count
        self.lengths = lengths
        self.average = (sum(lengths) / len(lengths)) if lengths else 0.0
        # Drop words that only ever appear in one paragraph: they cannot rank.
        self.postings = {w: p for w, p in postings.items() if len(p) >= 2}
        self.seconds = round(time.monotonic() - start, 2)
        self.k1 = 1.5
        self.b = 0.75

    def search(self, words, limit=3):
        query = tokens(words)
        if not query or not self.postings:
            return []
        scores = {}
        for word in dict.fromkeys(query):
            posting = self.postings.get(word)
            if not posting:
                continue
            weight = math.log(
                1 + (len(self.paragraphs) - len(posting) + 0.5) / (len(posting) + 0.5)
            )
            for number, count in posting.items():
                density = count / (
                    count + self.k1 * (1 - self.b + self.b * self.lengths[number] / self.average)
                )
                scores[number] = scores.get(number, 0.0) + weight * density
        ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
        return [(self.paragraphs[n], score) for n, score in ranked[:limit]]
