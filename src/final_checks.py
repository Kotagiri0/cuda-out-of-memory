"""Input and output validators for the five public final problems."""

import heapq
import itertools
import math
import re

LIMITS = re.compile(r"(\d+)\s*секунд\w*\s*CPU.*?(\d+)\s*МиБ", re.I)
INTEGER = re.compile(r"-?[0-9]+")
MAX_INPUT = 15 << 20


def require(ok, message="формат входа или ограничения задачи"):
    if not ok:
        raise ValueError(message)


def ints(tokens):
    require(all(INTEGER.fullmatch(token) for token in tokens), "ожидались целые числа")
    return list(map(int, tokens))


def exact(expected):
    def accepts(output):
        return output.split() == expected
    return accepts


def exact_numbers(expected):
    def accepts(output):
        try:
            return ints(output.split()) == expected
        except ValueError:
            return False
    return accepts


def merge_sort(raw):
    lines = raw.splitlines()
    require(len(lines) == 2 and len(lines[0].split()) == 1, "нужны две строки, в том числе пустая строка массива при N=0")
    n, = ints(lines[0].split())
    values = ints(lines[1].split())
    require(0 <= n <= 10**6 and len(values) == n and all(abs(x) <= 10**9 for x in values))
    values.sort()
    return lambda _: exact_numbers(values)


def radio(raw):
    lines = raw.splitlines()
    require(lines and len(lines[0].split()) == 1)
    n, = ints(lines[0].split())
    require(3 <= n <= 1200 and len(lines) == n + 1)
    points = [tuple(ints(line.split())) for line in lines[1:]]
    require(len(set(points)) == n and all(len(p) == 2 and max(map(abs, p)) <= 10000 for p in points))
    distances = [
        [(x - X)**2 + (y - Y)**2 for X, Y in points[:i]]
        for i, (x, y) in enumerate(points)
    ]

    def bipartite(threshold):
        edges = [[] for _ in points]
        for i, row in enumerate(distances):
            for j, d2 in enumerate(row):
                if d2 < threshold:
                    edges[i].append(j)
                    edges[j].append(i)
        colors = [0] * n
        for i in range(n):
            if colors[i]:
                continue
            colors[i] = 1
            queue = [i]
            for u in queue:
                for v in edges[u]:
                    if colors[v] == colors[u]:
                        return False
                    if not colors[v]:
                        colors[v] = 3 - colors[u]
                        queue.append(v)
        return True

    def checker(reference):
        r = float(reference.split()[0])
        require(math.isfinite(r) and 0 < r <= 15000, "некорректный радиус эталона")
        squared = round(4 * r * r)
        require(bipartite(squared) and not bipartite(squared + 1), "эталон не подтвердил оптимальный радиус")
        optimum = math.sqrt(squared) / 2

        def accepts(out):
            values = out.split()
            if len(values) != n + 1 or any(c not in ("1", "2") for c in values[1:]):
                return False
            try:
                radius = float(values[0])
            except ValueError:
                return False
            if not math.isfinite(radius) or abs(radius - optimum) > 1e-6:
                return False
            threshold = max(0, 2 * radius - 2e-6)**2
            colors = values[1:]
            return all(
                colors[i] != colors[j] or d2 + 1e-7 >= threshold
                for i, row in enumerate(distances) for j, d2 in enumerate(row)
            )

        return accepts

    return checker


def rb_tree(raw):
    tokens = raw.split()
    require(tokens)
    n, = ints(tokens[:1])
    require(0 <= n <= 100000 and len(tokens) == (5 * n + 2 if n else 1))
    if not n:
        return lambda _: exact(["YES"])
    root, = ints(tokens[1:2])
    require(1 <= root <= n)
    nodes = [None] * (n + 1)
    for i in range(2, len(tokens), 5):
        index, key = ints(tokens[i:i+2])
        l, r, color = tokens[i+2:i+5]
        left, right = (0 if ch == "null" else ints([ch])[0] for ch in (l, r))
        require(
            1 <= index <= n and nodes[index] is None and color in ("B", "R")
            and all(ch == "null" or 1 <= val <= n for ch, val in ((l, left), (r, right)))
        )
        nodes[index] = key, left, right, color
    seen = set()
    valid = nodes[root][3] == "B"
    black_depth = None
    stack = [(root, None, None, "B", 0)]
    while stack:
        node, lo, hi, parent, depth = stack.pop()
        if not node:
            if black_depth is None:
                black_depth = depth
            valid &= depth == black_depth
            continue
        require(node not in seen, "заданный граф должен быть деревом")
        seen.add(node)
        key, left, right, color = nodes[node]
        valid &= (lo is None or key > lo) and (hi is None or key < hi)
        valid &= not (color == parent == "R")
        depth += color == "B"
        stack.extend(((left, lo, key, color, depth), (right, key, hi, color, depth)))
    require(len(seen) == n, "заданный граф должен быть связным")
    return lambda _: exact(["YES" if valid else "NO"])


def blocks_disjoint(blocks):
    # Use the axis with the fewest overlapping projections for the sweep when possible.
    def project(axis):
        intervals = sorted((p[axis], p[axis + 3], p) for p in blocks)
        ends = []
        visits = 0
        for start, end, _ in intervals:
            while ends and ends[0] <= start:
                heapq.heappop(ends)
            visits += len(ends)
            heapq.heappush(ends, end)
        return visits, intervals

    def intersects(a, b):
        return all(a[i] < b[i+3] and b[i] < a[i+3] for i in range(3))

    best_count, intervals = min((project(i) for i in (2, 0, 1)), key=lambda pair: pair[0])
    if best_count <= 750000:
        active = []
        for start, end, block in intervals:
            while active and active[0][0] <= start:
                heapq.heappop(active)
            if any(intersects(block, other) for _, other in active):
                return False
            heapq.heappush(active, (end, block))
        return True

    def tree(group):
        bounds = tuple(min(p[i] for p in group) for i in range(3)) + tuple(
            max(p[i] for p in group) for i in range(3, 6)
        )
        if len(group) == 1:
            return bounds, 1, None, None
        axis = max(range(3), key=lambda i: (
            max(p[i] + p[i+3] for p in group) - min(p[i] + p[i+3] for p in group)
        ) / (bounds[i+3] - bounds[i]))
        group.sort(key=lambda p: p[axis] + p[axis+3])
        mid = len(group) // 2
        return bounds, len(group), tree(group[:mid]), tree(group[mid:])

    def intersects_subtrees(a, b):
        if not intersects(a[0], b[0]):
            return False
        if a[1] == b[1] == 1:
            return True
        if a[1] < b[1]:
            a, b = b, a
        return intersects_subtrees(a[2], b) or intersects_subtrees(a[3], b)

    def disjoint(node):
        if node[1] == 1:
            return True
        left, right = node[2:]
        return not intersects_subtrees(left, right) and disjoint(left) and disjoint(right)

    return disjoint(tree(list(blocks)))


def construction(raw):
    fields = ints(raw.split())
    require(len(fields) >= 3)
    n, w, l = fields[:3]
    require(1 <= n <= 100000 and 1 <= w <= 10000 and 1 <= l <= 10000 and len(fields) == 3 + 6*n)
    blocks = [tuple(fields[i:i+6]) for i in range(3, len(fields), 6)]
    require(all(
        len(p) == 6 and 0 <= p[0] < p[3] <= w and 0 <= p[1] < p[4] <= l
        and 0 <= p[2] < p[5] <= 10**9 for p in blocks
    ))
    require(blocks_disjoint(blocks), "блоки пересекаются внутренними объёмами")
    events = []
    areas = []
    for x, y, z, X, Y, Z in blocks:
        area = (X-x) * (Y-y)
        areas.append(area)
        events.extend(((z, 1, area), (Z, -1, -area)))
    covered = count = 0
    minimum = n + 1
    for _, updates in itertools.groupby(sorted(events), key=lambda event: event[0]):
        for _, delta_count, delta_area in updates:
            count += delta_count
            covered += delta_area
        if covered == w*l:
            minimum = min(minimum, count)

    def checker(_):
        if minimum > n:
            return exact(["NO"])

        def accepts(output):
            fields = output.split()
            if not fields or fields[0] != "YES" or len(fields) != minimum + 2:
                return False
            try:
                length, *ids = ints(fields[1:])
            except ValueError:
                return False
            if length != minimum or len(set(ids)) != minimum or not all(1 <= i <= n for i in ids):
                return False
            return sum(areas[i-1] for i in ids) == w*l and (
                max(blocks[i-1][2] for i in ids) < min(blocks[i-1][5] for i in ids)
            )

        return accepts
    return checker


def segments(raw):
    values = iter(ints(raw.split()))
    t = next(values, 0)
    require(1 <= t <= 10000)
    total = 0
    maxima = []
    small = {}
    budget = 300000
    for idx in range(t):
        n = next(values, 0)
        total += n
        require(2 <= n and total <= 200000)
        a = [next(values, -1) for _ in range(n)]
        require(all(0 <= x < 2**18 for x in a))
        maxima.append(max(a))
        if n*n <= budget:
            budget -= n*n
            best = 0
            for i, value in enumerate(a):
                m = xor = value
                for j in range(i+1, n):
                    x = a[j]
                    m = max(m, x)
                    xor ^= x
                    best = max(best, xor & m)
            small[idx] = best
    require(next(values, None) is None)

    def checker(reference):
        expected = ints(reference.split())
        require(len(expected) == t and all(0 <= y <= x for x, y in zip(maxima, expected))
                and all(expected[i] == ans for i, ans in small.items()), "некорректный ответ эталона")
        return exact_numbers(expected)
    return checker


CHECKERS = {
    "сортировка слиянием": merge_sort,
    "радио байтик": radio,
    "проверка красно-черного дерева": rb_tree,
    "нгу-стройка": construction,
    "интересные отрезки": segments,
}


def task_checker(statement):
    for line in statement.splitlines():
        if line.startswith("# "):
            title = line[2:].strip().lower().replace("ё", "е")
            return CHECKERS.get(title)
    return None
