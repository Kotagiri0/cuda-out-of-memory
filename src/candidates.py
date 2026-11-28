"""Reproducible, bounded families of mathematical examples for the online round."""

import random
import re
from itertools import permutations

import task1


def table(rows):
    return "".join(" ".join(map(str, row)) + "\n" for row in rows)


def samples(statement):
    return re.findall(r"\*\*Ввод\*\*\s*`{3}[^\n]*\n(.*?)\n`{3}", statement, re.S)


def generated(task, seed, count):
    rng = random.Random(seed)
    if task == 1:
        for case in task1.local_cases():
            yield table([case])
    elif task == 2:
        for a, b in [
            (2, 3),
            (3, 8),
            (12, 18),
            (9, 9),
            (42, 28),
            (50000, 50001),
            (99991, 99989),
        ]:
            yield table([[a], [b]])
    elif task == 3:
        for names in [
            ["a"],
            ["a", "aa", "aaa", "aaaa", "aaaaa", "aaaaaa", "aaaaaaa"],
            ["ab", "b", "ba", "aba", "a", "aa", "aaa", "abac", "bab", "baba"],
        ]:
            n = len(names)
            targets = [1, 1, n, n, max(1, n // 2), 1, n]
            yield table([[n], *[[s] for s in names], [len(targets)], targets])
        # Two successive moves in a directory of distinct, equally long names.
        names = ["krqoj", "rbilr", "yonrn", "qsatv", "rbwwu", "gtemg", "tbway", "laxaf"]
        yield table([[len(names)], *[[name] for name in names], [2], [8, 4]])
    elif task == 4:
        for capacity, weights, values in [
            (1, [2], [5]),
            (1, [1], [1]),
            (2, [2, 2], [1, 8]),
            (3, [2, 2, 1], [1, 3, 7]),
            (2, [1, 1, 1, 1], [1, 2, 8, 7]),
        ]:
            yield table([[len(weights), capacity], weights, values])
    elif task == 5:
        for windows in [
            [(0, 0)],
            [(1, 0)],
            [(0, 1)],
            [(1439, 0)],
            [(10, 20), (18, 4), (22, 12)],
        ]:
            yield schedule(windows)
    elif task == 6:
        for need, prefix in [
            (11, [1, 1, 10]),
            (17, [2, 7, 6]),
            (29, [2, 8, 18]),
            (37, [3, 10, 19]),
            (70, [1, 5, 13, 28]),
            (6, [3, 4, 8]),
            (13, [1, 6, 9, 13]),
            (93, [93]),
        ]:
            yield table([[need], prefix + [1] * (31 - len(prefix))])
    elif task == 7:
        for n in (3, 4, 5):
            yield table([[n], [n] * (n - 1) + [0]])
        # Two groups tie internally; every cross-group result favours the leaders
        # except a matching of draws. This gives balanced but sharply split scores.
        for size in (2, 3, 4, 5):
            high = 3 * size - 2
            yield table([[2 * size], [high] * size + [size] * size])
        for n in (1, 2, 3, 4, 5, 8, 12, 24):
            for points in ([n - 1] * n, list(range(2 * n - 2, -1, -2))):
                yield table([[n], points])
    elif task == 8:
        edges = [(1, 2), (2, 3), (2, 4), (3, 5), (4, 5)]
        for s, t in permutations(range(1, 6), 2):
            yield table([[5, len(edges)], *edges, [s, t]])
    elif task == 9:
        # Positive Fibonacci numbers, their neighbours, and decimal place boundaries.
        a, b = 1, 1
        for _ in range(90):
            a, b = b, a + b
        for vals in [
            [1, 2, 3, 4],
            [a - 1, a, a + 1],
            [10**9 + i for i in range(7, 12)],
            [10**18 + i for i in range(1, 8)],
            [0],
            [-1, 1, 2],
        ]:
            yield table([[len(vals)], *[[x] for x in vals]])
        yield table([[1], ["1" + "0" * 4999]])
    elif task == 10:
        for poly in [
            [(0, 0), (8, 0), (8, 8), (6, 8), (6, 2), (2, 2), (2, 8), (0, 8)],
            [(0, 0), (6, 0), (3, 5)],
            [(0, 0), (5, 0), (5, 2), (2, 2), (2, 5), (0, 5)],
            [(0, 2), (2, 0), (4, 2), (2, 4)],
        ]:
            for q in [(-1, 1), (4, 4), (1, 1), (4, 3), (1, 3), (-1, 2), (2, 3), *poly]:
                yield table([[len(poly), *q], *poly])

    for _ in range(count):
        if task == 1:
            yield table(
                [
                    [
                        rng.randint(1, 50),
                        rng.randint(1, 6),
                        rng.randint(1, 50),
                        rng.randint(1, 5),
                        rng.randint(1, 7),
                    ]
                ]
            )
        elif task == 2:
            yield table([[rng.randint(1, 100000)], [rng.randint(1, 100000)]])
        elif task == 3:
            n = rng.randint(7, 26)
            names = set()
            while len(names) < n:
                names.add("".join(rng.choices("abc", k=rng.randint(1, 7))))
            names = sorted(names)
            rng.shuffle(names)
            targets = rng.choices(range(1, n + 1), k=10)
            yield table([[n], *[[s] for s in names], [len(targets)], targets])
        elif task == 4:
            n, m = rng.randint(1, 10), rng.randint(1, 18)
            yield table(
                [[n, m], rng.choices(range(1, 13), k=n), rng.choices(range(1, 20), k=n)]
            )
        elif task == 5:
            times = [0, 1, 2, 59, 60, 61, 1438, 1439]
            yield schedule([rng.choices(times, k=2) for _ in range(rng.randint(1, 5))])
        elif task == 6:
            # Exercise mixtures of small denominations and rounding up to cover the last seconds.
            size = rng.randint(3, 8)
            rates = [rng.randint(1, max(3, 5 << i)) for i in range(size)]
            yield table([[rng.randrange(2, 700)], rates + [1] * (31 - size)])
        elif task == 7:
            n = rng.randint(2, 32)
            scores = [0] * n
            for i in range(n):
                for j in range(i):
                    points = rng.randrange(3)
                    scores[i] += points
                    scores[j] += 2 - points
            yield table([[n], sorted(scores, reverse=True)])
        elif task == 8:
            n = rng.randint(3, 16)
            edges = [(i, rng.randrange(1, i)) for i in range(2, n + 1)]
            for _ in range(rng.randrange(n + 1)):
                edges.append(rng.sample(range(1, n + 1), 2))
            rng.shuffle(edges)
            yield table([[n, len(edges)], *edges, rng.sample(range(1, n + 1), 2)])
        elif task == 9:
            a, b = 1, 2
            for _ in range(rng.randint(1, 500)):
                a, b = b, a + b
            vals = [a - 1, a, a + 1, rng.randint(1, 10**18)]
            yield table([[len(vals)], *[[x] for x in vals]])
        elif task == 10:
            w, h = rng.randint(4, 35), rng.randint(4, 35)
            x, y = rng.randint(1, w - 1), rng.randint(1, h - 1)
            poly = [(0, 0), (w, 0), (w, y), (x, y), (x, h), (0, h)]
            if rng.randrange(2):
                poly.reverse()
            query = [rng.randint(-2, w + 2), rng.randint(-2, h + 2)]
            yield table([[len(poly), *query], *poly])


def schedule(windows):
    return table(
        [
            [len(windows)],
            *[(*divmod(start, 60), *divmod(end, 60)) for start, end in windows],
        ]
    )
