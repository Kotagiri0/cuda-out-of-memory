import collections
import io
import itertools
import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from urllib.error import HTTPError

import agent
from agent import TaskRun, call_model, sources
from candidates import extreme, generated
from checks import checker, navigation_edges
from contest_runner import Runner, audit, prompt_candidates


class ContestChecks(unittest.TestCase):
    def test_fibonacci_full_decimal_width(self):
        number = "1" + "0" * 4999
        verify = checker(9, f"2\n{number}\n1\n")
        self.assertIsNone(verify("No\nYes\n"))
        with self.assertRaises(ValueError):
            checker(9, f"1\n{number}0\n")

    def test_published_examples(self):
        statements = sorted((ROOT / "data/online").glob("*/statement.md"))
        if not statements:
            self.skipTest("официальный набор не распакован")
        self.assertEqual(len(statements), 10)
        for path in statements:
            pairs = re.findall(
                r"\*\*Ввод\*\*\s*`{3}\n(.*?)\n`{3}\s*\*\*Вывод\*\*\s*`{3}\n(.*?)\n`{3}",
                path.read_text(),
                re.S,
            )
            self.assertTrue(pairs, path)
            for data, answer in pairs:
                with self.subTest(path=path, data=data):
                    self.assertIsNone(checker(int(path.parent.name), data)(answer))

    def test_two_valid_routes_and_incorrect_endpoint(self):
        # Both routes use two keys. A different two-key route goes to the wrong file.
        check = checker(3, "5\na\nb\nc\nd\ne\n1\n3\n")
        for keys in ("2\ndown\ndown", "2\nAlt\nc"):
            self.assertIsNone(check(keys))
        self.assertIsNotNone(check("2\nAlt\nd"))
        self.assertIsNotNone(check("3\nup\nup\nup"))

    def test_navigation_with_independent_explicit_prefixes(self):
        for raw in itertools.islice(generated(3, 51, 10), 3, 13):
            rows = raw.splitlines()
            n = int(rows[0])
            names = rows[1 : n + 1]
            prefixes = {name[:k] for name in names for k in range(1, len(name) + 1)}
            computed = navigation_edges(names)
            for start in range(n):
                by_actions = [min((j - start) % n, (start - j) % n) for j in range(n)]
                for prefix in prefixes:
                    target = next(
                        (start + k) % n
                        for k in range(n)
                        if names[(start + k) % n].startswith(prefix)
                    )
                    by_actions[target] = min(by_actions[target], 1 + len(prefix))
                self.assertEqual(list(computed[start]), by_actions)

    def test_more_than_one_valid_tournament(self):
        verify = checker(7, "3\n2 2 2")
        for mat in ("0 1 1\n1 0 1\n1 1 0", "0 2 0\n0 0 2\n2 0 0"):
            self.assertIsNone(verify(mat))
        self.assertIsNotNone(verify("0 2 0\n2 0 0\n2 0 0"))
        with self.assertRaises(ValueError):
            checker(7, "4\n6 6 0 0")

    def test_invalid_graph_and_parallel_edges(self):
        with self.assertRaises(ValueError):
            checker(8, "3 2\n1 2\n1 2\n1 2")
        self.assertIsNone(checker(8, "2 2\n1 2\n2 1\n1 2")("0"))

    def test_polygon_assumptions(self):
        boundary = "3 0 0\n0 0\n5 1\n1 4"
        with self.assertRaises(ValueError):
            checker(10, boundary)
        self.assertIsNone(checker(10, boundary, True)("YES"))
        with self.assertRaises(ValueError):
            checker(10, "4 0 0\n1 1\n5 5\n1 5\n5 1")

    def test_cards_against_duration_dp(self):
        for raw in generated(6, 29, 60):
            need, cards = raw.splitlines()
            cards = list(map(int, cards.split()))
            dp = [0]
            for t in range(1, int(need) + 1):
                dp.append(
                    min((1 << i) + dp[max(0, t - time)] for i, time in enumerate(cards))
                )
            self.assertIsNone(checker(6, raw)(str(dp[-1])))

    def test_model_multiline(self):
        response = {
            "choices": [
                {"message": {"content": '```json\n{"inputs":["12\\n18\\n"]}\n```'}}
            ],
            "usage": {"prompt_tokens": 12},
        }
        with patch(
            "contest_runner.urlopen",
            return_value=io.BytesIO(json.dumps(response).encode()),
        ) as post:
            cases, usage = prompt_candidates(
                "условие", "эталон", "программа", "demo", {}
            )
        self.assertEqual(cases, ["12\n18\n"])
        self.assertEqual(usage["prompt_tokens"], 12)
        payload = json.loads(post.call_args.args[0].data)
        self.assertEqual(
            json.loads(payload["messages"][1]["content"])["solution"], "программа"
        )

    def test_variant_discovery(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "2"
            path.mkdir()
            for filename in ("statement.md", "2-correct.cpp", "2-4.py", "2-17.cpp"):
                (path / filename).touch()
            self.assertEqual(
                [x.stem for x in sources(path.parent, 2)[2]], ["2-4", "2-17"]
            )
            (path / "2-17.py").touch()
            with self.assertRaises(ValueError):
                sources(path.parent, 2)


GCD_REFERENCE = (
    "import math\na, b = int(input()), int(input())\nprint(math.gcd(a, b))\n"
)


@unittest.skipUnless(
    sys.platform.startswith("linux"), "лимит адресного пространства есть в Linux"
)
class Verdicts(unittest.TestCase):
    """Wrong answers, crashes, time and memory on small synthetic programs."""

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        root = Path(cls.temp.name)
        cls.runner = Runner(root / "build", str(root), limits={2: 0.5})
        cls.ref = root / "ref.py"
        cls.ref.write_text(GCD_REFERENCE)
        cls.task = TaskRun(2, cls.ref, cls.runner)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def judge(self, body):
        program = Path(self.temp.name) / f"p{abs(hash(body))}.py"
        program.write_text(body)
        return self.task.evaluate(program, "12\n18\n")

    def test_correct_program_stays_open(self):
        self.assertEqual(self.judge(GCD_REFERENCE), (None, "корректный ответ"))

    def test_wrong_answer(self):
        found, _ = self.judge("print(7)\n")
        self.assertEqual((found["kind"], found["risky"]), ("wrong_answer", False))

    def test_crash(self):
        found, _ = self.judge("raise SystemExit(3)\n")
        self.assertEqual((found["kind"], found["risky"]), ("runtime_error", False))

    def test_recursion_error_is_not_a_judge_assumption(self):
        found, _ = self.judge("def f(k):\n    return f(k + 1)\nf(0)\n")
        self.assertEqual((found["kind"], found["risky"]), ("runtime_error", False))

    def test_time_limit_with_margin(self):
        # Threshold 2 x 0.5 s; the repeat runs to 1.5 times the threshold.
        found, _ = self.judge("while True:\n    pass\n")
        self.assertEqual((found["kind"], found["risky"]), ("tle", False))
        self.assertIn("не меньше", found["assumption"])

    def test_allocation_failure_depends_on_memory_accounting(self):
        body = "import math\nx = bytearray(300 << 20)\nprint(math.gcd(12, 18))\n"
        found, _ = self.judge(body)
        self.assertEqual((found["kind"], found["risky"]), ("runtime_error", True))
        self.assertIn("2 ГиБ", found["assumption"])

    def test_slow_reference_rejects_time_findings(self):
        slow = Path(self.temp.name) / "slow.py"
        slow.write_text(
            "import time\nt = time.process_time()\nwhile time.process_time() - t < 0.3:\n    pass\n"
            + GCD_REFERENCE
        )
        program = Path(self.temp.name) / "loop.py"
        program.write_text("while True:\n    pass\n")
        found, reason = TaskRun(2, slow, self.runner).evaluate(program, "12\n18\n")
        self.assertIsNone(found)
        self.assertIn("эталон", reason)


class ModelCode(unittest.TestCase):
    def test_audit(self):
        allowed = "import random, sys\nrandom.seed(int(sys.argv[1]))\nprint(2)\nprint(*random.sample(range(9), 2))\n"
        self.assertIsNone(audit(allowed))
        for code in (
            "import os\n",
            "from subprocess import run\n",
            "open('/etc/passwd')\n",
            "import sys\nsys.modules['os']\n",
            "import re\nre.enum.sys\n",
            "print(().__class__)\n",
            "getattr(1, 'real')\n",
            "from sys import modules\n",
            "def f(:\n",
        ):
            with self.subTest(code=code):
                self.assertIsNotNone(audit(code))

    def test_rejected_code_does_not_run(self):
        with tempfile.TemporaryDirectory() as temp:
            runner = Runner(Path(temp) / "build", temp)
            self.assertEqual(runner.script("print(3)\n"), ("3\n", None))
            output, error = runner.script("import os\nprint(os.getcwd())\n")
            self.assertIsNone(output)
            self.assertIn("импорт os", error)

    def test_model_errors(self):
        def model():
            return {
                "available": True,
                "retry_at": 0.0,
                "failures": 0,
                "requests": 0,
                "responses": 0,
                "errors": [],
                "usage": collections.Counter(),
                "token": "demo",
                "materials": ("условие", "эталон", "программа"),
                "feedback": [],
            }

        args = types.SimpleNamespace(model_wait=0, model_code=False)
        program = Path("8-3.cpp")
        for code, available, cooled in (
            (429, True, True),
            (503, True, True),
            (400, True, False),
            (401, False, False),
        ):
            with self.subTest(code=code):
                state = model()
                error = HTTPError("https://example.invalid", code, "x", {}, None)
                with patch.object(agent, "ask_model", side_effect=error):
                    call_model(program, args, state)
                self.assertEqual(state["available"], available)
                self.assertEqual(state["retry_at"] > 0, cooled)
        state = model()
        with patch.object(agent, "ask_model", side_effect=OSError("сеть")):
            for _ in range(3):
                call_model(program, args, state)
        self.assertFalse(state["available"])


class LargeInputs(unittest.TestCase):
    def test_every_large_input_is_valid(self):
        sys.set_int_max_str_digits(max(5010, sys.get_int_max_str_digits()))
        for task in range(1, 11):
            for k, raw in enumerate(extreme(task, 27)):
                with self.subTest(task=task, case=k):
                    checker(task, raw)

    def test_fan_graph_answer(self):
        # The fan that broke the open task 8 programs: only the leaves are extra.
        raw = next(extreme(8, 27))
        n, m = map(int, raw.split("\n", 1)[0].split())
        self.assertEqual((n, m), (96003, 100000))
        self.assertIsNone(checker(8, raw)("96000"))


class WorkedExamples(unittest.TestCase):
    def test_library_is_valid_and_excludes_same_task(self):
        import examples as worked

        library, issues = worked.load(ROOT / "examples")
        self.assertEqual(issues, [])
        self.assertGreaterEqual(len(library), 20)
        statement = "Лимиты\n\n# Лишние рёбра\n\nДан граф"
        chosen = worked.select(library, statement, 8)
        self.assertEqual(len(chosen), 8)
        self.assertEqual(len({c["bug_class"] for c in chosen}), 8)
        snippets = {
            e["buggy_snippet"] for e in library if e["task_title"] == "Лишние рёбра"
        }
        self.assertFalse(snippets & {c["buggy_snippet"] for c in chosen})

    def test_examples_reach_the_prompt(self):
        import contest_runner

        sent = []

        def fake_chat(messages, token, max_tokens):
            sent.append(messages)
            return '{"bug": "x", "inputs": ["1"]}', {}

        with patch.object(contest_runner, "chat", fake_chat):
            contest_runner.ask_model("s", "r", "p", "t", [], examples=[{"bug": "b"}])
            contest_runner.ask_model("s", "r", "p", "t", [])
        self.assertIn("solved_examples", sent[0][1]["content"])
        self.assertIn("solved_examples", sent[0][0]["content"])
        self.assertIn("Перед ответом пройди по списку", sent[1][0]["content"])
        self.assertNotIn("solved_examples", sent[1][1]["content"])


if __name__ == "__main__":
    unittest.main()
