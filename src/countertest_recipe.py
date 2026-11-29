"""Render bounded model recipes as plain contest input."""

import ast
import io
import operator
import re

from final_checks import MAX_INPUT

OPERATORS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.BitAnd: operator.and_, ast.BitOr: operator.or_, ast.BitXor: operator.xor,
    ast.LShift: operator.lshift, ast.RShift: operator.rshift,
}
ASCII_TEXT = re.compile(r"[\t\n\r -~]*")


def expression(raw):
    if type(raw) is int:
        if raw.bit_length() > 64:
            raise ValueError("слишком большая константа")
        return lambda _: raw
    if not isinstance(raw, str) or len(raw) > 160:
        raise ValueError("ожидалось короткое целочисленное выражение")

    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return expression(node.value)
        if isinstance(node, ast.Name) and node.id in ("i", "j", "k"):
            index = "ijk".index(node.id)
            return lambda scope: scope[index]
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            get = visit(node.operand)
            return get if isinstance(node.op, ast.UAdd) else lambda s: -get(s)
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATORS:
            left, right = visit(node.left), visit(node.right)
            op = OPERATORS[type(node.op)]

            def apply(scope):
                a, b = left(scope), right(scope)
                if isinstance(node.op, (ast.LShift, ast.RShift)) and not 0 <= b <= 32:
                    raise ValueError("сдвиг должен быть от 0 до 32")
                result = op(a, b)
                if result.bit_length() > 80:
                    raise ValueError("слишком большое промежуточное число")
                return result

            return apply
        raise ValueError("операция рецепта не поддерживается")

    return visit(ast.parse(raw.strip(), mode="eval").body)


def render(candidate):
    if not isinstance(candidate, dict):
        raise ValueError("ожидался объект кандидата")
    if set(candidate) == {"input"}:
        raw = candidate["input"]
        if not isinstance(raw, str) or not raw or len(raw) > MAX_INPUT or not ASCII_TEXT.fullmatch(raw):
            raise ValueError("пустой, слишком большой или не ASCII-вход")
        raw = raw.replace("\r\n", "\n").replace("\r", "\n")
        return raw if raw.endswith("\n") else raw + "\n"
    if set(candidate) != {"lines"}:
        raise ValueError("кандидат должен содержать input или lines")
    out = io.StringIO()
    length = operations = 0

    def step():
        nonlocal operations
        operations += 1
        if operations > 2500000:
            raise ValueError("рецепт превышает число операций")

    def emit(text):
        nonlocal length
        step()
        length += len(text)
        if length > MAX_INPUT:
            raise ValueError("рецепт превышает предельный размер")
        out.write(text)

    def repeats(count, scope):
        value = count(scope)
        if not 0 <= value <= 1000000:
            raise ValueError("число повторов должно быть от 0 до 1000000")
        return range(value)

    def compile_lines(block, depth=0):
        if not isinstance(block, list) or not 1 <= len(block) <= 128 or depth > 2:
            raise ValueError("слишком сложный блок lines")
        return [compile_line(line, depth) for line in block]

    def compile_line(line, depth):
        if isinstance(line, str) and "\n" not in line and "\r" not in line and ASCII_TEXT.fullmatch(line):
            return lambda _: emit(line + "\n")
        if not isinstance(line, dict):
            raise ValueError("неверная запись строки")
        if set(line) == {"repeat", "lines"}:
            count = expression(line["repeat"])
            children = compile_lines(line["lines"], depth + 1)

            def loop(scope):
                for i in repeats(count, scope):
                    step()
                    for child in children:
                        child((i, *scope[:2]))
            return loop
        if set(line) != {"row"} or not isinstance(line["row"], list) or len(line["row"]) > 128:
            raise ValueError("ожидалась строка row")
        pieces = []
        for item in line["row"]:
            if isinstance(item, dict) and set(item) == {"repeat", "expr"}:
                pieces.append((expression(item["repeat"]), expression(item["expr"])))
            else:
                pieces.append((None, expression(item)))

        def row(scope):
            separator = ""
            for count, value in pieces:
                if count is None:
                    emit(separator + str(value(scope)))
                    separator = " "
                else:
                    for i in repeats(count, scope):
                        emit(separator + str(value((i, *scope[:2]))))
                        separator = " "
            emit("\n")

        return row

    for line in compile_lines(candidate["lines"]):
        line((0, 0, 0))
    if length == 0:
        raise ValueError("рецепт сформировал пустой вход")
    return out.getvalue()
