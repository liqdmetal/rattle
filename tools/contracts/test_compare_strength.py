# Copyright 2027 Open Rattle contributors
# SPDX-License-Identifier: Apache-2.0
"""python3 -B -m unittest discover -s tools/contracts -p test_compare_strength.py"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import compare_strength


FIXED = dict(crate="prices", function="quote", place="src/lib.rt:7", verdict="fixed",
             total=True, witness=None, why=None, on_purpose=None, seconds=None)
WITNESS = dict(inputs="", first="result = 0", second="result = 1")
LOOSE = dict(FIXED, function="discount", place="src/lib.rt:21", verdict="loose", witness=WITNESS)
OPEN = dict(FIXED, function="fee", place="src/lib.rt:42", verdict="open", why="no checked counterexample")


class Compare(unittest.TestCase):
    def check(self, before, after, status):
        def write(path, rows):
            path.write_text(rows if isinstance(rows, str) else "".join(json.dumps(r) + "\n" for r in rows),
                            encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write(folder / "before", before)
            write(folder / "after", after)
            result = subprocess.run([sys.executable, "-B", compare_strength.__file__, "before", "after"],
                                    cwd=folder, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, status, result)
        if status == 2:
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(result.stdout, "")
            return result.stderr
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_the_same_counts_can_hide_two_changes(self):
        after = [dict(FIXED, verdict="loose", witness=WITNESS), dict(LOOSE, verdict="fixed", witness=None)]
        report = self.check([FIXED, LOOSE], after, 1)
        self.assertIn("fixed -> loose", report)
        self.assertIn("loose -> fixed", report)
        self.assertIn("quote", report)
        self.assertIn("discount", report)

    def test_a_function_cannot_cover_for_another(self):
        for change in (dict(crate="other"), dict(place="src/tax.rt:7"), dict(place="src/lib.rt:8"),
                       dict(function="other")):
            with self.subTest(change=change):
                other = dict(FIXED, **change)
                self.assertIn("missing", self.check([FIXED, other], [other], 1))

    def test_a_lost_witness_matters_even_when_loose_on_purpose(self):
        row = dict(LOOSE, on_purpose="any discount will do")
        report = self.check([row], [dict(row, verdict="open", why="private input")], 1)
        self.assertIn("loose -> open", report)
        self.assertIn("private input", report)

    def test_totality_and_the_reason_for_an_exception(self):
        report = self.check([FIXED, LOOSE], [dict(FIXED, total=False), dict(LOOSE, on_purpose="by design")], 1)
        self.assertIn("total", report)
        self.assertIn("on_purpose", report)

    def test_new_answers_and_a_different_witness_are_fine(self):
        changed = dict(LOOSE, seconds=1.5, witness=dict(WITNESS, second="result = 2"))
        for verdict in ("loose", "fixed"):
            solved = dict(OPEN, verdict=verdict, why=None, witness=WITNESS if verdict == "loose" else None)
            report = self.check([OPEN, LOOSE], [changed, FIXED, solved], 0)
            self.assertIn("1 newly answered", report)
            self.assertIn("1 added", report)

    def test_answers_cannot_hide_other_losses(self):
        report = self.check([OPEN, FIXED], [dict(OPEN, verdict="fixed", why=None, total=False),
                                           dict(FIXED, verdict="open", why="unsupported type")], 1)
        self.assertIn("fixed -> open (unsupported type)", report)
        self.assertIn("lost #[total]", report)
        self.assertIn("2 to review", report)
        self.assertLess(report.index("quote"), report.index("fee"))

    def test_one_witness_lost_and_another_gained(self):
        gained = dict(OPEN, verdict="loose", witness=WITNESS, why=None)
        lost = dict(LOOSE, verdict="open", witness=None, why="no checked input")
        report = self.check([LOOSE, OPEN], [gained, lost], 1)
        self.assertIn("discount: loose -> open", report)
        self.assertIn("1 newly answered, 1 to review", report)

    def test_either_file_can_be_invalid(self):
        duplicate = json.dumps(FIXED).replace('"total": true', '"total": false, "total": true')
        for bad in ("", "{", "null", duplicate, [dict(FIXED, seconds=float("nan"))],
                    [dict(FIXED, on_purpose=" ")], [dict(FIXED, place="src/lib.rt:0")], [FIXED, FIXED], [dict(OPEN, verdict="unknown")],
                    [dict(FIXED, place="src/lib.rt")], [dict(FIXED, total="false")], [dict(FIXED, witness=WITNESS)],
                    [dict(LOOSE, witness=None)], [dict(LOOSE, witness=dict(WITNESS, first=" result = 1 "))],
                    [dict(LOOSE, witness=dict(WITNESS, inputs=1))], [dict(OPEN, why=None)]):
            with self.subTest(bad=bad):
                self.assertIn("before", self.check(bad, [OPEN], 2))
                self.assertIn("after", self.check([OPEN], bad, 2))

    def test_a_truncated_last_line_has_a_location(self):
        self.assertIn("after:2", self.check([FIXED], json.dumps(FIXED) + "\n{", 2))


if __name__ == "__main__":
    unittest.main()
