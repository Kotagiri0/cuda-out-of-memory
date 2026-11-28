import io
import itertools
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent import sources
from candidates import generated
from checks import checker, navigation_edges
from contest_runner import prompt_candidates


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


if __name__ == "__main__":
    unittest.main()
