"""Compilation, isolated working directories and the contest model client."""

import hashlib
import json
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from task1 import API, MODEL, ROOT


def sources(data, task):
    folder = data / str(task)

    def source(name):
        files = [
            p
            for p in (folder / (name + ".py"), folder / (name + ".cpp"))
            if p.is_file()
        ]
        if len(files) != 1:
            raise ValueError(f"{folder}/{name}: нужен один исходный файл")
        return files[0]

    ids = {
        int(m[1])
        for p in folder.iterdir()
        if (m := re.fullmatch(rf"{task}-([1-9][0-9]*)\.(?:cpp|py)", p.name))
    }
    if not ids:
        raise ValueError(f"{folder}: нет проверяемых программ")
    if data == (ROOT / "data/online").resolve() and not set(range(1, 6)) <= ids:
        raise ValueError(f"{folder}: отсутствует часть официального комплекта")
    return (
        folder.joinpath("statement.md").read_text(),
        source(f"{task}-correct"),
        [source(f"{task}-{i}") for i in sorted(ids)],
    )


def compiler():
    if os.environ.get("CXX"):
        name = os.environ["CXX"]
        if not shutil.which(name):
            raise RuntimeError(f"Компилятор {name} не найден")
        return shutil.which(name)
    for name in [*(f"g++-{v}" for v in range(16, 10, -1)), "g++"]:
        if shutil.which(name):
            return shutil.which(name)
    raise RuntimeError("Нужен GNU C++17 (можно задать CXX)")


class Runner:
    def __init__(self, build, working, standard="gnu++17"):
        self.build = build
        self.build.mkdir(parents=True, exist_ok=True)
        self.working = working
        self.commands = {}
        self.cxx = None
        self.version = None
        self.standard = standard

    def command(self, source):
        if source in self.commands:
            return self.commands[source]
        if source.suffix == ".py":
            cmd = [sys.executable, "-I", str(source)]
        else:
            if self.cxx is None:
                self.cxx = compiler()
                self.version = subprocess.check_output(
                    [self.cxx, "--version"], text=True
                ).splitlines()[0]
            flags = [f"-std={self.standard}", "-O2", "-pipe", "-include", "limits"]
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
                    if result.returncode and "__builtin_clzg" in result.stderr and "signed type" in result.stderr:
                        # Older libstdc++ accepted signed arguments to internal __bit_width.
                        result = subprocess.run(
                            [self.cxx, *flags, "-D_GLIBCXX_DO_NOT_USE_BUILTIN_TRAITS",
                             str(source), "-o", str(output)],
                            capture_output=True, text=True, timeout=90,
                        )
                    if result.returncode:
                        raise ValueError(
                            f"{source.name}: ошибка компиляции: {result.stderr[:400]}"
                        )
                    output.replace(binary)
            cmd = [str(binary)]
        self.commands[source] = cmd
        return cmd

    def execute_contest(self, source, data, cpu_seconds, memory_mib):
        """Run plain contest stdin with stage limits and separate wall-clock timeout."""
        def limits():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
            resource.setrlimit(resource.RLIMIT_FSIZE, (16 << 20, 16 << 20))
            if sys.platform.startswith("linux"):
                memory = memory_mib << 20
                resource.setrlimit(resource.RLIMIT_AS, (memory, memory))

        cmd = self.command(source)
        with tempfile.TemporaryFile(dir=self.working) as output:
            try:
                result = subprocess.run(
                    cmd, input=data.encode("ascii"), stdout=output,
                    stderr=subprocess.DEVNULL, env={"LC_ALL": "C"},
                    cwd=self.working, timeout=cpu_seconds * 2 + 1,
                    preexec_fn=limits,
                )
            except subprocess.TimeoutExpired:
                return None, "wall_timeout"
            if result.returncode in (-signal.SIGXCPU, -signal.SIGKILL):
                return None, "resource_limit"
            if result.returncode:
                return None, f"exit_{result.returncode}"
            output.seek(0)
            return output.read().decode("utf-8", errors="replace"), None

    def execute(self, source, data, task):
        cpu_seconds = 1 if task == 3 else 2

        def limits():
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds + 1, cpu_seconds + 1))
            resource.setrlimit(resource.RLIMIT_FSIZE, (6_000_000, 6_000_000))
            if sys.platform.startswith("linux"):
                resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))

        cmd = self.command(source)
        with (
            tempfile.TemporaryFile(dir=self.working) as output,
            tempfile.TemporaryFile(dir=self.working) as errors,
        ):
            try:
                result = subprocess.run(
                    cmd,
                    input=data.encode("ascii"),
                    stdout=output,
                    stderr=errors,
                    env={"LC_ALL": "C"},
                    cwd=self.working,
                    timeout=cpu_seconds + 2,
                    preexec_fn=limits,
                )
            except subprocess.TimeoutExpired:
                return None, "локальный тайм-аут"
            if result.returncode:
                # All queries of the Fibonacci problem are signed decimal integers.
                # Recognize decimal conversion failures on an independently validated input.
                if task == 9 and source.suffix == ".py" and result.returncode == 1:
                    errors.seek(0)
                    tail = (
                        errors.read()
                        .decode(errors="replace")
                        .rstrip()
                        .splitlines()[-1:]
                    )
                    if tail and tail[0] in (
                        "ValueError: invalid literal for int() with base 10: '-'",
                        "ValueError: invalid literal for int() with base 10: '+'",
                    ):
                        return None, "не обработан знак целого числа"
                    if tail and re.fullmatch(
                        r"ValueError: Exceeds the limit \(\d+ digits\) for integer string "
                        r"conversion: value has \d+ digits; use sys\.set_int_max_str_digits\(\) "
                        r"to increase the limit", tail[0]
                    ):
                        return None, "не обработано допустимое длинное целое число"
                return None, f"код завершения {result.returncode}"
            output.seek(0)
            return output.read().decode("utf-8", errors="replace"), None


def prompt_candidates(statement, reference, program, token, feedback):
    instruction = (
        "Для данной олимпиадной задачи предложи до 8 разных небольших допустимых "
        "примеров для проверки правильности алгоритма. Ищи обычные неверные "
        "математические ответы. Верни JSON-объект с полем inputs, массивом строк. "
        "Каждая строка — один полный многострочный stdin, без пояснений и кода."
    )
    body = {
        "statement": statement,
        "reference": reference,
        "solution": program,
        "previous_attempt": feedback,
    }
    result = ask_model(instruction, body, token, max_tokens=2200)
    message = result[0]
    values = json.loads(message)["inputs"]
    if not isinstance(values, list):
        raise ValueError("ответ модели не содержит массива inputs")
    return [s for s in values[:8] if isinstance(s, str)], result[1]


def ask_model(instruction, body, token, max_tokens=2600):
    payload = {
        "model": MODEL,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": json.dumps(body, ensure_ascii=False)},
        ],
    }
    req = Request(
        API,
        json.dumps(payload).encode(),
        {"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    for attempt in range(3):
        try:
            with urlopen(req, timeout=65) as response:
                result = json.load(response)
            break
        except HTTPError as exc:
            if attempt == 2 or exc.code not in (429, 502, 503, 504):
                raise
            delay = exc.headers.get("Retry-After", "")
            if delay.isdigit() and int(delay) > 30:
                raise
            time.sleep(int(delay) if delay.isdigit() else 2 ** (attempt + 1))
    message = result["choices"][0]["message"]["content"]
    if not isinstance(message, str):
        raise ValueError("пустой ответ модели")
    message = re.sub(
        r"^\s*`{3}(?:json)?\s*|\s*`{3}\s*$", "", message.strip(), flags=re.I
    )
    return message, result.get("usage") or {}
