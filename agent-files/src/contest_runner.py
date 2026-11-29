"""Compilation, isolated working directories and the contest model client."""

import ast
import hashlib
import json
import math
import os
import random
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections import namedtuple
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from task1 import API, MODEL

# status is "ok", "runtime_error" or "tle". note names a dependence on the judge's
# environment, so that such a finding is reported as less certain.
Outcome = namedtuple("Outcome", "output status detail cpu note")

DEFAULT_CPU = 2.0
ONLINE_CPU = {3: 0.5}
MEMORY = 256 << 20
SIGN_ERROR = "не обработан знак целого числа"
LONG_ERROR = "не обработано допустимое длинное целое число"
TLE = "превышен лимит времени"


# Model-written generators and validators may only compute and use stdin/stdout.
# The program text comes from the contest materials, so a prompt injection there
# must not reach the team key, local files or the network.
SAFE_MODULES = {
    "bisect",
    "collections",
    "decimal",
    "fractions",
    "functools",
    "heapq",
    "itertools",
    "json",
    "math",
    "random",
    "re",
    "string",
    "sys",
}
SAFE_SYS = {
    "argv",
    "exit",
    "maxsize",
    "set_int_max_str_digits",
    "setrecursionlimit",
    "stdin",
    "stdout",
}
UNSAFE_NAMES = {
    "__builtins__",
    "__import__",
    "breakpoint",
    "compile",
    "delattr",
    "eval",
    "exec",
    "getattr",
    "globals",
    "help",
    "locals",
    "open",
    "setattr",
    "vars",
}
UNSAFE_ATTRIBUTES = {"builtins", "modules", "os", "sys", "system"}


def audit(code):
    """Return why model-written code may not run, or None."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError) as exc:
        return f"синтаксис: {exc}"
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""] if not node.level else ["."]
        else:
            names = []
        for name in names:
            if name.split(".")[0] not in SAFE_MODULES:
                return f"импорт {name}"
        if isinstance(node, ast.ImportFrom) and node.module == "sys":
            for alias in node.names:
                if alias.name not in SAFE_SYS:
                    return f"sys.{alias.name}"
        if isinstance(node, ast.Name) and node.id in UNSAFE_NAMES:
            return node.id
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("_") or node.attr in UNSAFE_ATTRIBUTES:
                return "атрибут " + node.attr
            if (
                isinstance(node.value, ast.Name)
                and node.value.id == "sys"
                and node.attr not in SAFE_SYS
            ):
                return "sys." + node.attr
    return None


SHIM_HEADERS = """
algorithm array bitset cassert cctype cfloat climits cmath complex cstdint cstdio
cstdlib cstring ctime deque functional iomanip iostream istream iterator limits
list map memory numeric optional ostream queue random set sstream stack string
tuple type_traits unordered_map unordered_set utility vector chrono cstddef
initializer_list valarray
""".split()
PROBE = (
    "#include <bits/stdc++.h>\n#include <iostream>\n"
    "int main() { std::vector<int> v{1}; std::cout << v[0]; }\n"
)


def shim(build):
    """A bits/stdc++.h for compilers without it (clang on macOS)."""
    folder = build / "shim"
    header = folder / "bits" / "stdc++.h"
    if not header.exists():
        header.parent.mkdir(parents=True, exist_ok=True)
        header.write_text("".join(f"#include <{h}>\n" for h in SHIM_HEADERS))
    return ["-I", str(folder)]


def works(cxx, flags, build):
    with tempfile.TemporaryDirectory(dir=build) as tmp:
        source = Path(tmp) / "probe.cpp"
        source.write_text(PROBE)
        try:
            result = subprocess.run(
                [
                    cxx,
                    "-std=gnu++20",
                    *flags,
                    str(source),
                    "-o",
                    str(Path(tmp) / "probe"),
                ],
                capture_output=True,
                timeout=60,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0


def compiler(build):
    """First C++ compiler that builds a probe; returns (path, extra flags).

    Homebrew GCC can fail against a mismatched macOS SDK, so every candidate
    is tried; clang gets a bits/stdc++.h shim."""
    names = [os.environ["CXX"]] if os.environ.get("CXX") else []
    names += [*(f"g++-{v}" for v in range(16, 10, -1)), "g++", "clang++"]
    for name in names:
        path = shutil.which(name)
        if not path:
            continue
        try:
            banner = subprocess.check_output([path, "--version"], text=True, timeout=30)
        except (OSError, subprocess.SubprocessError):
            continue
        # GCC only warns on narrowing in braces; clang stops, unlike the judge.
        base = ["-Wno-c++11-narrowing"] if "clang" in banner.lower() else []
        for flags in (base, base + shim(build)):
            if works(path, flags, build):
                return path, flags
    raise RuntimeError("Не найден рабочий компилятор C++ (можно задать CXX)")


class Runner:
    def __init__(self, build, working, limits=None, tle_factor=2.0):
        self.build = build
        self.build.mkdir(parents=True, exist_ok=True)
        self.working = working
        self.commands = {}
        self.cxx = None
        self.cxx_flags = []
        self.version = None
        self.limits = dict(limits or {})
        self.tle_factor = tle_factor

    def limit(self, task):
        return self.limits.get(task, DEFAULT_CPU)

    def hard_limit(self, task, stretch=1.0):
        return math.ceil(self.limit(task) * self.tle_factor * stretch)

    def command(self, source):
        if source in self.commands:
            return self.commands[source]
        if source.suffix == ".py":
            cmd = [sys.executable, "-I", str(source)]
        else:
            if self.cxx is None:
                self.cxx, self.cxx_flags = compiler(self.build)
                self.version = subprocess.check_output(
                    [self.cxx, "--version"], text=True
                ).splitlines()[0]
            flags = [
                "-std=gnu++20",
                "-O2",
                "-pipe",
                "-include",
                "limits",
                *self.cxx_flags,
            ]
            key = hashlib.sha256(
                source.read_bytes() + repr((self.cxx, self.version, flags)).encode()
            ).hexdigest()[:20]
            binary = self.build / (source.stem + "-" + key)
            if not binary.exists():
                with tempfile.TemporaryDirectory(dir=self.build) as tmp:
                    output = Path(tmp) / "program"
                    result = subprocess.run(
                        [self.cxx, *flags, str(source), "-o", str(output)],
                        capture_output=True,
                        text=True,
                        timeout=90,
                    )
                    if result.returncode:
                        raise ValueError(
                            f"{source.name}: ошибка компиляции: {result.stderr[:400]}"
                        )
                    output.replace(binary)
            cmd = [str(binary)]
        self.commands[source] = cmd
        return cmd

    def execute(self, source, data, task, big_stack=False, stretch=1.0, memory=MEMORY):
        """Run once. stretch extends the CPU cap past the TL threshold to measure a
        margin; memory replaces the 256 MiB address-space limit."""
        limit = self.limit(task)
        hard = self.hard_limit(task, stretch)

        def limits():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_CPU, (hard, hard + 1))
            resource.setrlimit(resource.RLIMIT_FSIZE, (6_000_000, 6_000_000))
            if sys.platform.startswith("linux"):
                resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
            if big_stack:
                top = resource.getrlimit(resource.RLIMIT_STACK)[1]
                size = MEMORY if top == resource.RLIM_INFINITY else min(top, MEMORY)
                resource.setrlimit(resource.RLIMIT_STACK, (size, top))

        cmd = self.command(source)
        with (
            tempfile.TemporaryFile(dir=self.working) as output,
            tempfile.TemporaryFile(dir=self.working) as errors,
        ):
            before = resource.getrusage(resource.RUSAGE_CHILDREN)
            try:
                code = subprocess.run(
                    cmd,
                    input=data.encode("ascii"),
                    stdout=output,
                    stderr=errors,
                    env={"LC_ALL": "C"},
                    cwd=self.working,
                    timeout=hard + 3,
                    preexec_fn=limits,
                ).returncode
            except subprocess.TimeoutExpired:
                code = None
            except OSError as exc:
                # E.g. a binary whose static arrays exceed the address-space limit.
                return Outcome(
                    None,
                    "runtime_error",
                    f"не запускается: {exc.strerror or exc}",
                    0.0,
                    "падение зависит от лимитов стека и памяти на судье",
                )
            after = resource.getrusage(resource.RUSAGE_CHILDREN)
            cpu = after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime
            out_of_time = cpu >= limit * self.tle_factor
            if code is None or code == -signal.SIGXCPU or (code and out_of_time):
                return Outcome(None, "tle", TLE, cpu, "время измерено локально")
            if code == 0:
                output.seek(0)
                text = output.read().decode("utf-8", errors="replace")
                if out_of_time:
                    return Outcome(None, "tle", TLE, cpu, "время измерено локально")
                return Outcome(text, "ok", None, cpu, None)
            errors.seek(0)
            log = errors.read()[-4000:].decode(errors="replace")
            tail = (log.rstrip().splitlines() or [""])[-1].strip()
            if code < 0:
                try:
                    name = signal.Signals(-code).name
                except ValueError:
                    name = str(-code)
                if name == "SIGXFSZ":
                    return Outcome(
                        None, "runtime_error", "вывод больше 6 МБ", cpu, None
                    )
                note = None
                if name in ("SIGSEGV", "SIGBUS", "SIGKILL") or "bad_alloc" in log:
                    note = "падение зависит от лимитов стека и памяти на судье"
                return Outcome(
                    None, "runtime_error", f"аварийное завершение, {name}", cpu, note
                )
            if source.suffix == ".py" and code == 1:
                # Decimal conversion failures on an independently validated input.
                if tail in (
                    "ValueError: invalid literal for int() with base 10: '-'",
                    "ValueError: invalid literal for int() with base 10: '+'",
                ):
                    return Outcome(None, "runtime_error", SIGN_ERROR, cpu, None)
                if re.fullmatch(
                    r"ValueError: Exceeds the limit \(\d+ digits\) for integer string "
                    r"conversion: value has \d+ digits; use sys\.set_int_max_str_digits\(\) "
                    r"to increase the limit",
                    tail,
                ):
                    return Outcome(None, "runtime_error", LONG_ERROR, cpu, None)
            note = None
            # RecursionError follows Python's own depth limit, not the judge's stack.
            if tail.startswith("MemoryError") or "bad_alloc" in log:
                note = "падение зависит от лимитов стека и памяти на судье"
            detail = f"код завершения {code}" + (f": {tail[:160]}" if tail else "")
            return Outcome(None, "runtime_error", detail, cpu, note)

    def script(self, code, stdin="", args=(), seconds=10):
        """Run model-written Python in an empty directory without the team key."""
        problem = audit(code)
        if problem:
            return None, "код отклонён: " + problem

        def limits():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds + 1))
            resource.setrlimit(resource.RLIMIT_FSIZE, (4_000_000, 4_000_000))
            if sys.platform.startswith("linux"):
                resource.setrlimit(resource.RLIMIT_AS, (1 << 30, 1 << 30))

        with tempfile.TemporaryDirectory(dir=self.working) as box:
            path = Path(box) / "script.py"
            path.write_text(code)
            with (
                tempfile.TemporaryFile(dir=box) as output,
                tempfile.TemporaryFile(dir=box) as errors,
            ):
                try:
                    result = subprocess.run(
                        [sys.executable, "-I", str(path), *map(str, args)],
                        input=stdin.encode("utf-8", errors="replace"),
                        stdout=output,
                        stderr=errors,
                        env={"LC_ALL": "C"},
                        cwd=box,
                        timeout=seconds + 3,
                        preexec_fn=limits,
                    )
                except subprocess.TimeoutExpired:
                    return None, "тайм-аут"
                if result.returncode:
                    errors.seek(0)
                    log = errors.read()[-2000:].decode(errors="replace").rstrip()
                    tail = (log.splitlines() or [""])[-1].strip()
                    return None, f"код завершения {result.returncode}: {tail[:200]}"
                output.seek(0)
                return output.read().decode("utf-8", errors="replace"), None


MODULES_NOTE = (
    "Разрешены только модули "
    + ", ".join(sorted(SAFE_MODULES))
    + "; из sys — только argv, stdin, stdout, exit, setrecursionlimit. Нельзя open, "
    "eval, exec, getattr и атрибуты, начинающиеся с подчёркивания."
)


INSTRUCTION = (
    "Ты ищешь контртест для решения олимпиадной задачи. Даны условие (statement), "
    "верное авторское решение (reference) и проверяемое решение (solution) с ошибкой. "
    "Сначала найди в solution конкретный дефект: неверную формулу или пропущенный "
    "крайний случай, переполнение целого типа, выход за границы массива, слишком "
    "глубокую рекурсию, лишнюю асимптотику на максимальных ограничениях, ошибку "
    "чтения ввода. Затем предложи до 8 разных допустимых входов, на которых reference "
    "отвечает верно, а solution печатает неверный ответ, падает или не укладывается "
    "в лимит времени. Каждый вход строго соблюдает формат и ограничения условия. "
    "В previous_attempt перечислены уже проверенные входы и причина, по которой они "
    "не подошли: не повторяй их. Верни один JSON-объект без текста вокруг с полями "
    "bug (кратко о дефекте) и inputs (массив строк, каждая строка — один полный "
    "многострочный stdin)."
)
CHECKLIST = (
    "Перед ответом пройди по списку. 1) Сверь размеры массивов, пределы перебора "
    "и индексы с максимумами из условия; если буфер, константа или предел меньше, "
    "подай вход за этим порогом. 2) Проверь тип промежуточных произведений, сумм "
    "и условий циклов; если они переполняются в рамках ограничений, построй вход "
    "чуть выше порога. 3) Оцени число операций через параметры условия: величину "
    "чисел, вложенные проходы, повторную обработку одного состояния. Если решение "
    "медленнее эталона, дай генератор максимального входа худшей структуры: "
    "цепочка, звезда, плотный граф, кратные элементы. 4) Для жадного выбора и "
    "эвристик перебери малые варианты и сравни полную стоимость с учётом уже "
    "потраченного и цены завершения; построй минимальный вход, где локально "
    "выгодный шаг ухудшает итог. 5) Если равенство проверяется по остатку, хешу "
    "или округлению, подбери допустимые значения, которые такая проверка "
    "отождествляет, а эталон различает. 6) Проверь крайние случаи: минимальный "
    "размер, ноль, пустой выбор, равенство на границе ветвей, противоречивые "
    "данные; убедись, что ранние ветки не обходят проверки. Сохраняй все связи "
    "между данными из условия. 7) Проследи одно обновление состояния вручную и "
    "сверь с эталоном базу, формулы, условия выхода и порядок присваиваний; "
    "построй минимальный вход в ветку, где они расходятся. 8) Проверь, как "
    "решение читает разрешённые формы записи: знак, длину чисел; соблюдай формат "
    "и общий размер входа. 9) Если допустимо несколько ответов, оценивай "
    "результат по требованиям условия: отдельно допустимость и оптимальность."
)
CODE_INSTRUCTION = (
    " Если дефект проявляется только на большом входе (время, память, переполнение, "
    "размер массива, глубина рекурсии), обязательно добавь поле generators: "
    "массив из не более чем 3 программ на Python 3. Каждая печатает в stdout ровно "
    "один полный вход и может взять seed из sys.argv[1]. " + MODULES_NOTE
)
RETRY_NOTE = (
    " Если есть previous_attempt, там прошлый код и причина, по которой он не "
    "подошёл: исправь именно её. Строки в JSON экранируй, ответ не обрывай."
)
VALIDATOR_INSTRUCTION = (
    "По условию олимпиадной задачи напиши валидатор входных данных на Python 3. "
    + MODULES_NOTE
    + " Программа читает весь stdin и завершается с кодом 0, "
    "если вход строго соответствует формату и всем ограничениям условия, иначе "
    "с кодом 1. Верни один JSON-объект без текста вокруг с полями validator (код "
    "программы строкой) и unique_answer (true, если для каждого входа существует "
    "единственный правильный вывод, иначе false)." + RETRY_NOTE
)
CHECKER_INSTRUCTION = (
    "По условию олимпиадной задачи, у которой может быть несколько верных ответов, "
    "напиши чекер на Python 3. "
    + MODULES_NOTE
    + " Чекер читает из stdin один JSON-объект с полями input (вход), expected "
    "(ответ авторского решения, он верный) и output (проверяемый ответ). Он печатает "
    "OK, если output — верный ответ на input по условию, и WA в любом другом случае, "
    "включая пустой или неполный ответ. Лишние пробелы и переводы строк допустимы. "
    "Оптимальность оценивай по expected, допустимую погрешность бери из условия, "
    "а предъявленный объект (раскраску, набор, порядок) проверяй по входу. Чекер "
    "сам никогда не падает и завершается с кодом 0. Верни один JSON-объект без "
    "текста вокруг с полем checker (код программы строкой)."
)
STRESS_INSTRUCTION = (
    "По условию олимпиадной задачи напиши генератор случайных тестов на Python 3. "
    + MODULES_NOTE
    + " Программа берёт целое seed из sys.argv[1], вызывает random.seed(seed) и "
    "печатает в stdout ровно один полный вход, который строго соблюдает формат и все "
    "ограничения условия. Входы маленькие (размеры обычно до 10), но разнообразные: "
    "в зависимости от seed меняй размеры, бери минимальные размеры, повторяющиеся и "
    "равные значения, значения у нижней и верхней границы, вырожденные структуры. "
    "Верни один JSON-объект без текста вокруг с полем generator (код программы строкой)."
)


def ask_code(instruction, field, statement, token, feedback=None):
    """A task-level helper program written by the model."""
    body = {"statement": statement}
    if feedback:
        body["previous_attempt"] = feedback
    message, usage = chat(
        [
            {"role": "system", "content": instruction + RETRY_NOTE},
            {"role": "user", "content": json.dumps(body, ensure_ascii=False)},
        ],
        token,
        6000,
    )
    code = parse_object(message).get(field)
    if not isinstance(code, str) or not code.strip():
        raise ValueError(f"ответ модели не содержит поля {field}")
    return code, usage


def chat(messages, token, max_tokens):
    payload = {"model": MODEL, "max_tokens": max_tokens, "messages": messages}
    req = Request(
        API,
        json.dumps(payload).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    for attempt in range(6):
        try:
            with urlopen(req, timeout=180) as response:
                result = json.load(response)
            break
        except HTTPError as exc:
            if attempt == 5 or exc.code not in (429, 502, 503, 504):
                raise
            # Rate limits clear within a minute; parallel runs back off at random.
            delay = exc.headers.get("Retry-After", "") if exc.headers else ""
            if delay.isdigit() and int(delay) > 90:
                raise
            pause = int(delay) if delay.isdigit() else min(60, 5 * 2**attempt)
            time.sleep(pause + random.uniform(0, 3))
    message = result["choices"][0]["message"]["content"]
    if not isinstance(message, str):
        raise ValueError("пустой ответ модели")
    return message, result.get("usage") or {}


def parse_object(message):
    text = re.sub(r"^\s*`{3}(?:json)?\s*|\s*`{3}\s*$", "", message.strip(), flags=re.I)
    try:
        value = json.loads(text)
    except ValueError:
        # The model sometimes surrounds the object with a sentence.
        first, last = text.find("{"), text.rfind("}")
        if first < 0 or last < first:
            raise
        value = json.loads(text[first : last + 1])
    if not isinstance(value, dict):
        raise ValueError("ответ модели не является JSON-объектом")
    return value


def strings(value, limit):
    if not isinstance(value, list):
        return []
    return [s for s in value if isinstance(s, str) and s.strip()][:limit]


EXAMPLES_NOTE = (
    " В solved_examples — разборы ошибок из других задач и тесты, которые их "
    "поймали. Проверь, нет ли в solution дефектов тех же классов, и строй вход так "
    "же целенаправленно, но по условию и ограничениям текущей задачи."
)


def ask_model(
    statement, reference, program, token, feedback, code=False, examples=None
):
    body = {
        "statement": statement,
        "reference": reference,
        "solution": program,
        "previous_attempt": feedback,
    }
    if examples:
        body["solved_examples"] = examples
    message, usage = chat(
        [
            {
                "role": "system",
                "content": INSTRUCTION
                + CHECKLIST
                + (CODE_INSTRUCTION if code else "")
                + (EXAMPLES_NOTE if examples else ""),
            },
            {"role": "user", "content": json.dumps(body, ensure_ascii=False)},
        ],
        token,
        6000 if code else 3000,
    )
    value = parse_object(message)
    if not isinstance(value.get("inputs", []), list):
        raise ValueError("ответ модели не содержит массива inputs")
    bug = value.get("bug")
    return {
        "inputs": strings(value.get("inputs"), 8),
        "generators": strings(value.get("generators"), 3) if code else [],
        "bug": bug[:400] if isinstance(bug, str) else None,
        "usage": usage,
    }


def prompt_candidates(statement, reference, program, token, feedback):
    reply = ask_model(statement, reference, program, token, feedback)
    return reply["inputs"], reply["usage"]


def ask_validator(statement, token, feedback=None):
    body = {"statement": statement}
    if feedback:
        body["previous_attempt"] = feedback
    message, usage = chat(
        [
            {"role": "system", "content": VALIDATOR_INSTRUCTION},
            {"role": "user", "content": json.dumps(body, ensure_ascii=False)},
        ],
        token,
        6000,
    )
    value = parse_object(message)
    code = value.get("validator")
    if not isinstance(code, str) or not code.strip():
        raise ValueError("ответ модели не содержит валидатора")
    return code, value.get("unique_answer") is not False, usage
