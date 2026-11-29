"""Input validation and independent answer checkers for the ten online problems."""

import heapq
import math
import re
from array import array
from collections import deque
from decimal import Decimal
from itertools import zip_longest

import task1


def require(condition, reason="нарушен формат или ограничения входа"):
    if not condition:
        raise ValueError(reason)


def numbers(line, count, low, high):
    tokens = line.split()
    require(len(tokens) == count)
    require(all(re.fullmatch(r"[+-]?[0-9]+", word) for word in tokens))
    values = list(map(int, tokens))
    require(all(low <= x <= high for x in values))
    return values


def scalar(*values):
    numeric = all(isinstance(value, int) for value in values)

    def verify(output):
        got = tuple(output.split())
        if (
            numeric
            and len(got) == len(values)
            and all(re.fullmatch(r"[+-]?[0-9]+", w) for w in got)
        ):
            try:
                got = tuple(map(int, got))
            except ValueError:
                return "целое число в ответе слишком длинное"
        if got != values:
            expected = " ".join(map(str, values))
            return f"ожидалось {expected[:160]}, получено {output.strip()[:160]!r}"
        return None

    return verify


def ambulance(lines):
    require(len(lines) == 1)
    return scalar(*task1.expected(task1.parse_case(lines[0])))


def euclid(lines):
    require(len(lines) == 2)
    a, b = [numbers(s, 1, 1, 10**9)[0] for s in lines]
    return scalar(math.gcd(a, b))


def knapsack(lines):
    require(len(lines) == 3)
    count, capacity = numbers(lines[0], 2, 1, 10000)
    require(count <= 100)
    weights, prices = [numbers(s, count, 1, 100) for s in lines[1:]]
    best = [0] * (capacity + 1)
    for weight, price in zip(weights, prices):
        for limit in range(capacity, weight - 1, -1):
            best[limit] = max(best[limit], best[limit - weight] + price)
    return scalar(best[-1])


def counters(lines):
    (n,) = numbers(lines[0], 1, 1, 1000)
    require(len(lines) == n + 1)
    shared = (1 << 1440) - 1
    for line in lines[1:]:
        h, m, end_h, end_m = numbers(line, 4, 0, 59)
        require(h < 24 and end_h < 24)
        start, end = 60 * h + m, 60 * end_h + end_m
        if start != end:
            between = (1 << max(start, end)) - (1 << min(start, end))
            shared &= between if start < end else ~between
    return scalar(bin(shared).count("1"))


def cards(lines):
    require(len(lines) == 2)
    (need,) = numbers(lines[0], 1, 1, 10**9)
    duration = numbers(lines[1], 31, 1, 10**9)
    # Any pair of equal-price purchases can be represented at the next price.
    for i in range(1, len(duration)):
        duration[i] = max(duration[i], 2 * duration[i - 1])

    def enough(budget):
        return sum(d for i, d in enumerate(duration) if budget & (1 << i)) >= need

    left, right = 0, need
    while right - left > 1:
        middle = (right + left) // 2
        if enough(middle):
            right = middle
        else:
            left = middle
    return scalar(right)


def tournament(lines):
    require(len(lines) == 2)
    (n,) = numbers(lines[0], 1, 1, 100)
    scores = numbers(lines[1], n, 0, 2 * (n - 1))
    require(scores == sorted(scores, reverse=True))
    require(sum(scores) == n * (n - 1))
    subtotal = 0
    for k, s in enumerate(reversed(scores), 1):
        subtotal += s
        require(subtotal >= k * (k - 1), "очки не соответствуют возможному турниру")

    def verify(output):
        words = output.split()
        if len(words) != n * n or any(w not in ("0", "1", "2") for w in words):
            return "неверный размер или значения таблицы"
        table = [list(map(int, words[i * n : (i + 1) * n])) for i in range(n)]
        for i, row in enumerate(table):
            if row[i] or sum(row) != scores[i]:
                return f"команда {i + 1}: неверная диагональ или сумма очков"
            for j in range(i):
                if row[j] + table[j][i] != 2:
                    return f"матч {i + 1} и {j + 1}: распределено не два очка"
        return None

    return verify


def graph(lines):
    n, m = numbers(lines[0], 2, 1, 100000)
    require(n >= 2 and len(lines) == m + 2)
    edges = [numbers(s, 2, 1, n) for s in lines[1:-1]]
    s, t = numbers(lines[-1], 2, 1, n)
    require(s != t)
    adj = [[] for _ in range(n + 1)]
    for a, b in edges:
        require(a != b)
        adj[a].append(b)
        adj[b].append(a)

    def bfs(start):
        dist = [-1] * (n + 1)
        dist[start] = 0
        q = deque([start])
        while q:
            a = q.popleft()
            for b in adj[a]:
                if dist[b] < 0:
                    dist[b] = dist[a] + 1
                    q.append(b)
        return dist

    ds, dt = bfs(s), bfs(t)
    require(-1 not in ds[1:], "граф несвязен")
    return scalar(sum(min(ds[a] + dt[b], ds[b] + dt[a]) + 1 != ds[t] for a, b in edges))


def fibonacci(lines):
    (n,) = numbers(lines[0], 1, 1, 10**6)
    require(len(lines) == n + 1)
    require(sum(len(s) + 1 for s in lines) <= 1000000)
    require(all(re.fullmatch(r"[+-]?[0-9]{1,5000}", s) for s in lines[1:]))
    # These validated decimal strings can exceed Python's default int(string) limit.
    values = [int(Decimal(s)) for s in lines[1:]]
    wanted = set(values)
    a, b = 1, 2
    limit = max(values)
    present = set()
    while a <= limit:
        if a in wanted:
            present.add(a)
        a, b = b, a + b
    expected = ["Yes" if x in present else "No" for x in values]

    def verify(output):
        for i, (actual, right) in enumerate(zip_longest(output.split(), expected), 1):
            if actual != right:
                return f"ответ №{i}: ожидалось {right!r}, получено {actual!r}"
        return None

    return verify


def cross(a, b, p):
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])


def on_segment(a, b, p):
    return (
        cross(a, b, p) == 0
        and min(a[0], b[0]) <= p[0] <= max(a[0], b[0])
        and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])
    )


def intersects(a, b, c, d):
    return (
        cross(a, b, c) * cross(a, b, d) < 0
        and cross(c, d, a) * cross(c, d, b) < 0
        or on_segment(a, b, c)
        or on_segment(a, b, d)
        or on_segment(c, d, a)
        or on_segment(c, d, b)
    )


def simple_polygon(edges):
    # A bounding-box tree prunes edge pairs without relying on floating point.
    n = len(edges)
    boxes = [
        (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
        for a, b in edges
    ]

    def tree(ids):
        box = (
            min(boxes[i][0] for i in ids),
            min(boxes[i][1] for i in ids),
            max(boxes[i][2] for i in ids),
            max(boxes[i][3] for i in ids),
        )
        if len(ids) <= 8:
            return box, ids, ()
        axis = int(box[3] - box[1] > box[2] - box[0])
        ids.sort(key=lambda i: boxes[i][axis] + boxes[i][axis + 2])
        half = len(ids) // 2
        return box, (), (tree(ids[:half]), tree(ids[half:]))

    root = tree(list(range(n)))
    for i, (left, bottom, right, top) in enumerate(boxes):
        stack = [root]
        while stack:
            (x1, y1, x2, y2), ids, children = stack.pop()
            if x2 < left or right < x1 or top < y1 or y2 < bottom:
                continue
            stack.extend(children)
            for j in ids:
                if j <= i + 1 or (i == 0 and j == n - 1):
                    continue
                require(
                    not intersects(*edges[i], *edges[j]), "многоугольник не простой"
                )


SIMPLE = set()


def polygon(lines, boundary_inside=False):
    n, x, y = numbers(lines[0], 3, -90000, 90000)
    require(len(lines) == n + 1 and 3 <= n <= 90000 and max(abs(x), abs(y)) <= 10000)
    p = (x, y)
    vertices = [tuple(numbers(s, 2, -10000, 10000)) for s in lines[1:]]
    require(len(set(vertices)) == n)
    edges = list(zip(vertices, vertices[1:] + vertices[:1]))
    # Several query points usually share one polygon.
    key = hash(tuple(vertices))
    if key not in SIMPLE:
        simple_polygon(edges)
        SIMPLE.add(key)
    winding = 0
    boundary = False
    for i, (a, b) in enumerate(edges):
        previous = vertices[i - 1]
        require(not on_segment(a, b, previous) and not on_segment(previous, a, b))
        boundary |= on_segment(a, b, p)
        if a[1] <= y < b[1] and cross(a, b, p) > 0:
            winding += 1
        if b[1] <= y < a[1] and cross(a, b, p) < 0:
            winding -= 1
    require(
        not boundary or boundary_inside, "точка на границе: трактовка требует уточнения"
    )
    check = scalar("YES" if boundary or winding else "NO")
    if boundary:
        check.assumption = "граница считается внутренней по авторскому решению"
    return check


def navigation_edges(names):
    n = len(names)
    order = sorted(range(n), key=names.__getitem__)
    adjacent = [0]
    for i, j in zip(order, order[1:]):
        a, b = names[i], names[j]
        length = next(
            (k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b))
        )
        adjacent.append(length)
    rows = [array("H", [0]) * n for _ in names]
    for rank, target in enumerate(order):
        # LCP of two sorted strings is the minimum adjacent LCP between them.
        overlap = [0] * n
        best = len(names[target])
        for r in range(rank - 1, -1, -1):
            best = min(best, adjacent[r + 1])
            overlap[order[r]] = best
        best = len(names[target])
        for r in range(rank + 1, n):
            best = min(best, adjacent[r])
            overlap[order[r]] = best
        longest = 0
        for distance in range(1, n):
            start = (target - distance) % n
            longest = max(longest, overlap[start])
            arrows = min(distance, n - distance)
            rows[start][target] = (
                min(arrows, longest + 2) if longest < len(names[target]) else arrows
            )
    return rows


def file_manager(lines):
    (n,) = numbers(lines[0], 1, 1, 1000)
    require(len(lines) == n + 3)
    names = lines[1 : n + 1]
    require(
        len(set(names)) == n and all(re.fullmatch(r"[a-z]{1,2000}", s) for s in names)
    )
    (k,) = numbers(lines[-2], 1, 1, 10)
    targets = [i - 1 for i in numbers(lines[-1], k, 1, n)]
    rows = navigation_edges(names)
    distances = {}

    def optimal(start, end):
        if start not in distances:
            costs = list(rows[start])
            queue = [(v, i) for i, v in enumerate(costs)]
            heapq.heapify(queue)
            while queue:
                cost, i = heapq.heappop(queue)
                if cost != costs[i]:
                    continue
                for j, distance in enumerate(rows[i]):
                    if cost + distance < costs[j]:
                        costs[j] = cost + distance
                        heapq.heappush(queue, (costs[j], j))
            distances[start] = costs
        return distances[start][end]

    def verify(output):
        tokens = output.split()
        pos, cursor = 0, 0
        for target in targets:
            cost = optimal(cursor, target)
            if (
                pos >= len(tokens)
                or not re.fullmatch(r"[+]?[0-9]+", tokens[pos])
                or (tokens[pos].lstrip("+0") or "0") != str(cost)
            ):
                return f"переход {cursor + 1} → {target + 1}: минимум {cost} нажатий"
            pos += 1
            end = pos + cost
            if end > len(tokens):
                return "неполный блок нажатий"
            while pos < end:
                key = tokens[pos]
                pos += 1
                if key == "up":
                    cursor = (cursor - 1) % n
                elif key == "down":
                    cursor = (cursor + 1) % n
                elif key == "Alt":
                    first = pos
                    while pos < end and re.fullmatch("[a-z]", tokens[pos]):
                        pos += 1
                    if pos == first:
                        return "после Alt пропущен префикс"
                    prefix = "".join(tokens[first:pos])
                    for step in range(n):
                        dest = (cursor + step) % n
                        if names[dest].startswith(prefix):
                            cursor = dest
                            break
                else:
                    return "неизвестная клавиша"
            if cursor != target:
                return f"курсор в файле {cursor + 1}, требуется {target + 1}"
        if pos != len(tokens):
            return "лишние команды"
        return None

    return verify


CHECKS = {
    1: ambulance,
    2: euclid,
    3: file_manager,
    4: knapsack,
    5: counters,
    6: cards,
    7: tournament,
    8: graph,
    9: fibonacci,
    10: polygon,
}


def plain(raw):
    """Format-independent requirements for a task without its own validator."""
    require(raw.isascii() and len(raw) <= 2400000)
    require(bool(raw.strip()), "пустой вход")
    require(
        all(c == "\n" or " " <= c <= "~" for c in raw), "непечатаемые символы во входе"
    )


def same_output(expected):
    """Token comparison with the reference for a task with a single answer."""
    wanted = expected.split()

    def close(a, b):
        if a == b:
            return True
        if not all(
            re.fullmatch(r"[+-]?[0-9]*\.[0-9]+(?:[eE][+-]?[0-9]+)?", w) for w in (a, b)
        ):
            return False
        x, y = float(a), float(b)
        return abs(x - y) <= 1e-6 * max(1.0, abs(x))

    def verify(output):
        got = output.split()
        for i, (actual, right) in enumerate(zip_longest(got, wanted), 1):
            if actual is None or right is None or not close(actual, right):
                return (
                    f"элемент ответа №{i}: у эталона {str(right)[:80]!r}, "
                    f"получено {str(actual)[:80]!r}"
                )
        return None

    return verify


def checker(task, raw, boundary_inside=False):
    require(raw.isascii() and len(raw) <= 2400000)
    if task == 9:
        require(len(raw) <= 1000000, "файл больше 1 МБ")
    lines = raw.splitlines()
    require(bool(lines) and all(line.strip() for line in lines))
    cleaned = [line.strip() for line in lines]
    if task == 10:
        return polygon(cleaned, boundary_inside)
    return CHECKS[task](cleaned)
