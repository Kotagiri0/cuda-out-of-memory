"""Cover the Qwen-only path from a returned candidate to a submission ZIP."""

import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import final_harness
from countertest_recipe import render
from final_checks import merge_sort


class FinalHarnessTests(unittest.TestCase):
    def test_qwen_candidate_feedback_archive_and_resume(self):
        calls = []
        candidates = iter((
            {"candidates": [{"input": "3\n2 1\n"}]},
            {"candidates": [{"lines": ["2", {"row": [{"repeat": 2, "expr": "2-i"}]}]}]},
        ))

        def model_reply(request, timeout):
            body = json.loads(request.data)
            self.assertEqual(body["model"], "Qwen/Qwen3-Coder-Next")
            self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
            calls.append(json.loads(body["messages"][1]["content"]))
            message = json.dumps(next(candidates))
            response = {"choices": [{"message": {"content": message}}]}
            return io.BytesIO(json.dumps(response).encode())

        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            bundle = directory / "problems.zip"
            with zipfile.ZipFile(bundle, "w") as z:
                z.writestr("1/statement.md", "# Сортировка слиянием\n")
                z.writestr("1/1-correct.py", "input()\nprint(*sorted(map(int, input().split())))\n")
                z.writestr("1/1-1.py", "input()\nprint(input())\n")
            output = directory / "out"
            cli = ["final_harness.py", str(bundle), "--output", str(output)]
            with (
                patch.dict(os.environ, {"TEAM_API_KEY": "test-key"}),
                patch("contest_runner.urlopen", side_effect=model_reply),
                patch("sys.argv", cli),
                redirect_stdout(io.StringIO()),
            ):
                final_harness.main()
                folder, = output.glob("qwen-final-*")
                with patch("sys.argv", cli + ["--resume", str(folder)]):
                    final_harness.main()
            self.assertEqual(len(calls), 2)
            self.assertIn("вход:", calls[1]["previous_attempts"][0]["result"])
            self.assertIn("reference_source", calls[0])
            self.assertIn("target_source", calls[0])
            report = json.loads((folder / "review.json").read_text())
            row, = report["pairs"]
            self.assertEqual((row["source"], row["reason"]), ("qwen", "wrong_answer"))
            self.assertEqual(report["model_stats"]["requests"], 2)
            with zipfile.ZipFile(folder / "countertests.zip") as z:
                self.assertEqual(z.namelist(), ["1-1.in"])
                self.assertEqual(z.read("1-1.in"), b"2\n2 1\n")

    def test_recipe_disallows_python_calls(self):
        with self.assertRaises(ValueError):
            render({"lines": [{"row": ["len(1)"]}]})

    def test_partial_model_response_keeps_only_complete_candidates(self):
        raw = '{"candidates":[{"input":"2\\n2 1\\n"},{"input":"unfinished'
        self.assertEqual(final_harness.recover_candidates(raw), [{"input": "2\n2 1\n"}])

    def test_merge_sort_requires_empty_second_line_for_zero_elements(self):
        with self.assertRaises(ValueError):
            merge_sort("0\n")
        self.assertTrue(merge_sort("0\n\n")("")(""))


if __name__ == "__main__":
    unittest.main()
