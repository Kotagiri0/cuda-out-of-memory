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


def fib_numbers(digits):
    values = [1, 2]
    while len(str(values[-1] + values[-2])) <= digits:
        values.append(values[-1] + values[-2])
    return values


def comb_polygon(teeth, body=9000, length=999):
    """A square with thin outward teeth on each side, counterclockwise."""
    points = []
    turn = [(1, 0, 0, -1), (0, 1, 1, 0), (-1, 0, 0, 1), (0, -1, -1, 0)]
    corners = [(-body, -body), (body, -body), (body, body), (-body, body)]
    for (x, y), (dx, dy, ox, oy) in zip(corners, turn):
        points.append((x, y))
        for k in range(teeth):
            for along, out in ((1, 0), (1, length), (3, length), (3, 0)):
                step = 3 * k + along
                points.append((x + dx * step + ox * out, y + dy * step + oy * out))
    return points


def extreme(task, seed):
    """Large and boundary inputs: overflow, deep recursion, slow algorithms."""
    rng = random.Random(seed * 7919 + task)
    top = 10**6
    if task == 1:
        cases = [
            (top, top, top, 1, 1),
            (top, 1, top, top, 1),
            (top, 1, 1, 1, 1),
            (1, top, top, 1, 1),
            (top, top, 1, 1, 1),
            (top, 1000, top - 1, 1, 1000),
            (top - 1, 2, top, 250000, 2),
            (top, 3, 2, 1, 1),
            (top, 10, 1, 2, 1),
            (top, 7, top, 3, 9),
            (top, 999, 500000, 2, 5),
        ]
        for _ in range(5):
            floors, capacity = rng.randint(1, 1000), rng.randint(1, 1000)
            known = rng.randint(top // 2, top)
            entrance, floor = task1.address(known, floors, capacity)
            cases.append((rng.randint(top // 2, top), floors, known, entrance, floor))
        for case in cases:
            yield table([case])
    elif task == 2:
        big = 10**9
        for a, b in [
            (big, 1),
            (1, big),
            (big, big),
            (big, big - 1),
            (big, 2),
            (999999937, 999999929),
            (701408733, 433494437),
            (433494437, 701408733),
            (536870912, 805306368),
            (big - 1, 3),
            (big, 500000000),
            (999999999, 111111111),
            (1, 1),
        ]:
            yield table([[a], [b]])
    elif task == 3:

        def listing(names, targets):
            return table([[len(names)], *[[s] for s in names], [len(targets)], targets])

        letters = "abcdefghijklmnopqrstuvwxyz"
        # Nested prefixes: every name is a prefix of the longer ones.
        names = ["a" * k for k in range(1, 1001)]
        rng.shuffle(names)
        yield listing(names, [1000, 1, 500, 500, 999, 2, 1000, 1, 750, 250])
        # The longest allowed names, different only in the last letters.
        names = [
            "a" * 1997 + letters[i // 676] + letters[i // 26 % 26] + letters[i % 26]
            for i in rng.sample(range(26**3), 1000)
        ]
        yield listing(names, rng.choices(range(1, 1001), k=10))
        # Short random names, so that many prefixes are shared.
        names = set()
        while len(names) < 1000:
            names.add("".join(rng.choices("ab", k=rng.randint(1, 12))))
        names = list(names)
        rng.shuffle(names)
        yield listing(names, [1, 1000, 1, 500, 501, 499, 1000, 2, 999, 1])
        names = list(letters)
        rng.shuffle(names)
        yield listing(names, [26, 1, 13, 14, 12, 26, 26, 1, 2, 25])
        names = [a + b for a in letters for b in letters][:400]
        rng.shuffle(names)
        yield listing(names, rng.choices(range(1, 401), k=10))
    elif task == 4:

        def bag(capacity, weights, values):
            return table([[len(weights), capacity], weights, values])

        yield bag(10000, [100] * 100, [100] * 100)
        yield bag(10000, [1] * 100, [100] * 100)
        yield bag(9999, [100] * 100, [100] * 100)
        yield bag(10000, [100], [100])
        yield bag(1, [1] + [100] * 99, [1] + [100] * 99)
        yield bag(5000, list(range(1, 101)), list(range(100, 0, -1)))
        yield bag(10000, [99] * 50 + [100] * 50, [100] * 50 + [99] * 50)
        for capacity in (10000, 9973, 5000, 2500, 100):
            yield bag(
                capacity,
                rng.choices(range(1, 101), k=100),
                rng.choices(range(1, 101), k=100),
            )
        yield bag(
            10000, rng.choices(range(50, 101), k=100), rng.choices(range(1, 101), k=100)
        )
    elif task == 5:
        yield schedule([(7, 7)] * 1000)
        yield schedule([(i, i) for i in range(1000)])
        yield schedule([(0, 1439)] * 1000)
        yield schedule([(1439, 0)] * 1000)
        yield schedule([(i, 1439 - i) for i in range(719)])
        yield schedule([(1439 - i, i + 1) for i in range(719)])
        yield schedule([(1000, 200)] * 500 + [(100, 1100)] * 500)
        yield schedule([(0, 720), (720, 0)] * 500)
        for _ in range(4):
            yield schedule([rng.sample(range(1440), 2) for _ in range(1000)])
        for _ in range(3):
            start, end = 300 + rng.randrange(100), 1100 + rng.randrange(100)
            windows = [
                (start - rng.randrange(250), end + rng.randrange(200))
                for _ in range(500)
            ] + [
                (end - rng.randrange(60), start + 1 + rng.randrange(60))
                for _ in range(500)
            ]
            yield schedule(windows)
    elif task == 6:
        big = 10**9
        for need, cards in [
            (big, [1] * 31),
            (big, [big] * 31),
            (big, [1] * 30 + [big]),
            (big, [1] * 30 + [big // 2]),
            (big, [1] * 30 + [big - 1]),
            (big, [big] + [1] * 30),
            (big, [1 << i for i in range(30)] + [1 << 29]),
            (big, [(1 << i) + 1 for i in range(30)] + [big]),
            (big, [3**i for i in range(19)] + [big] * 12),
            (big - 1, [1, 3] + [1] * 29),
            (1, [1] * 31),
            (1, [big] * 31),
            (536870913, [1 << i for i in range(30)] + [1 << 29]),
            (big, sorted(rng.randint(1, big) for _ in range(31))),
            (big, sorted((rng.randint(1, big) for _ in range(31)), reverse=True)),
            (big, [rng.randint(1, big) for _ in range(31)]),
            (big, [rng.randint(1, 1 << i) for i in range(31)]),
            (rng.randint(1, big), [rng.randint(1, 1 << i) for i in range(31)]),
        ]:
            yield table([[need], [min(big, c) for c in cards]])
    elif task == 7:
        n = 100
        yield table([[n], [n - 1] * n])
        yield table([[n], list(range(2 * n - 2, -1, -2))])
        yield table([[n], [n] + [n - 1] * (n - 2) + [n - 2]])
        yield table([[n], [148] * 50 + [50] * 50])
        yield table([[n], [2 * n - 2] + [n - 2] * (n - 1)])
        yield table([[n], [n] * (n - 1) + [0]])
        for draws in (0, 1, 3):
            scores = [0] * n
            for i in range(n):
                for j in range(i):
                    points = rng.choice([0, 2] + [1] * draws)
                    scores[i] += points
                    scores[j] += 2 - points
            yield table([[n], sorted(scores, reverse=True)])
        # A strong half usually beats a weak half.
        scores = [0] * n
        for i in range(n):
            for j in range(i):
                points = 2 if (j < 50 <= i and rng.random() < 0.9) else rng.randrange(3)
                scores[j] += points
                scores[i] += 2 - points
        yield table([[n], sorted(scores, reverse=True)])
    elif task == 8:
        n = 100000

        def net(count, edges, s, t):
            return table([[count, len(edges)], *edges, [s, t]])

        # A fan: parallel edges T-v and v-S, then leaves at S. A search from T
        # without a visited mark queues S a*b times and rescans its large
        # adjacency on each pop, while the queue itself stays small. All
        # 10^5 edges also overflow arrays sized for 10^4.
        for a, b in ((2000, 2000), (300, 3000)):
            leaves = 100000 - a - b
            fan = [(3, 2)] * a + [(2, 1)] * b + [(1, 4 + i) for i in range(leaves)]
            yield net(3 + leaves, fan, 1, 3)
            yield net(3 + leaves, fan[::-1], 1, 3)

        chain = [(i, i + 1) for i in range(1, n)]
        yield net(n, chain, 1, n)
        yield net(n, chain, n, 1)
        yield net(n, chain, 49999, 50001)
        yield net(n, [(i + 1, i) for i in range(n - 1, 0, -1)], 1, n)
        yield net(2, [(1, 2), (2, 1)] * 50000, 1, 2)
        yield net(n, [(1, i) for i in range(2, n + 1)], 2, n)
        yield net(n, [(1, i) for i in range(2, n + 1)], 1, n)
        yield net(n, chain + [(n, 1)], 1, 50001)
        yield net(n - 1, [(i, i + 1) for i in range(1, n - 1)] + [(n - 1, 1)], 1, 50000)
        # A ladder of pairs: the number of shortest paths is two to a large power.
        edges = [(1, 2), (1, 3)]
        last = 2
        while len(edges) + 6 <= 100000 and last + 3 <= n - 1:
            edges += [
                (last, last + 2),
                (last, last + 3),
                (last + 1, last + 2),
                (last + 1, last + 3),
            ]
            last += 2
        edges += [(last, last + 2), (last + 1, last + 2)]
        yield net(last + 2, edges, 1, last + 2)
        yield net(last + 2, edges, last + 2, 1)
        # Wide layers: the number of shortest paths overflows fixed-width counters.
        width, edges = 100, []
        for layer in range(9):
            base = 2 + layer * width
            edges += [
                (base + i, base + width + j) for i in range(width) for j in range(width)
            ]
        edges = edges[:99800]
        edges += [(1, 2 + i) for i in range(width)]
        final = 2 + 10 * width
        edges += [(2 + 9 * width + i, final) for i in range(width)]
        yield net(final, edges, 1, final)
        # A random tree with extra edges, and a dense multigraph.
        edges = [(i, rng.randrange(max(1, i - 3), i)) for i in range(2, n + 1)]
        edges.append((1, n))
        rng.shuffle(edges)
        yield net(n, edges, 1, n // 2)
        edges = [(i, i - 1) for i in range(2, 1001)]
        edges += [rng.sample(range(1, 1001), 2) for _ in range(99001)]
        yield net(1000, edges, 1, 1000)
    elif task == 9:

        def queries(values):
            return table([[len(values)], *[[x] for x in values]])

        fib = fib_numbers(5000)
        widest = [x for x in fib if len(str(x)) == 5000]
        yield queries(
            [x + d for x in widest for d in (-1, 0, 1)]
            + [10**4999, 10**5000 - 1]
            + [rng.randrange(10**4999, 10**5000) for _ in range(150)]
            + widest * 6
        )
        yield queries([x + d for x in fib[:300] for d in (0, 1, -1) if x + d > 0])
        yield queries(
            fib[80:100] + [x + 1 for x in fib[80:100]] + [2**63, 2**64, 2**63 - 1]
        )
        # Values that coincide with a Fibonacci number modulo a typical modulus.
        tricky = []
        for modulus in (
            2**64,
            2**63,
            2**32,
            2**31 - 1,
            2**61 - 1,
            10**9 + 7,
            10**9 + 9,
            998244353,
        ):
            for x in fib[100:112]:
                tricky += [x % modulus, x + modulus]
            for x in fib[2:10]:
                tricky.append(x + modulus)
        known = set(fib)
        yield queries([x for x in tricky if x > 0])
        yield queries([x for x in tricky if x > 0 and x not in known][:60])
        yield queries(fib[::197] + [x + 2 for x in fib[::197]])
        count = 499990
        yield queries([rng.choice((1, 2, 3, 4, 5, 6, 7, 8)) for _ in range(count)])
        yield queries([rng.choice(fib[:40]) + rng.randrange(2) for _ in range(90000)])
    elif task == 10:

        def figure(points, query):
            return table([[len(points), *query], *points])

        comb = comb_polygon(5624)
        for query in [(0, 0), (-9500, -9999), (9500, 9999), (-8998, -9500), (1, 9998)]:
            yield figure(comb, query)
        comb.reverse()
        for query in [(-9998, 1), (8999, 8999), (-10000, -10000)]:
            yield figure(comb, query)
        square = [(-10000, -10000), (10000, -10000), (10000, 10000), (-10000, 10000)]
        for query in [(9999, 9999), (-9999, 9999), (0, 0), (9999, -9999)]:
            yield figure(square, query)
        # Long sides with a lattice point as close to a side as possible.
        made = 0
        while made < 24:
            a = (rng.randint(-10000, -9000), rng.randint(-10000, -9000))
            b = (rng.randint(9000, 10000), rng.randint(9000, 10000))
            dx, dy = b[0] - a[0], b[1] - a[1]
            r0, r1, u0, u1, v0, v1 = dx, dy, 1, 0, 0, 1
            while r1:
                q = r0 // r1
                r0, r1, u0, u1, v0, v1 = (
                    r1,
                    r0 - q * r1,
                    u1,
                    u0 - q * u1,
                    v1,
                    v0 - q * v1,
                )
            if r0 != 1:
                continue
            # dx * u0 + dy * v0 == 1: the offset (-v0, u0) is one step off the side.
            px, py = a[0] - v0, a[1] + u0
            steps = round((dx * -px + dy * -py) / (dx * dx + dy * dy))
            px, py = px + steps * dx, py + steps * dy
            third = (rng.randint(-10000, -5000), rng.randint(5000, 10000))
            for point in ((px, py), (a[0] + b[0] - px, a[1] + b[1] - py)):
                if max(abs(point[0]), abs(point[1])) <= 10000:
                    yield figure([a, b, third], point)
                    yield figure([third, b, a], point)
            made += 1


def schedule(windows):
    return table(
        [
            [len(windows)],
            *[(*divmod(start, 60), *divmod(end, 60)) for start, end in windows],
        ]
    )
