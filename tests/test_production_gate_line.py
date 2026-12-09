# -*- coding: utf-8 -*-
"""The gate line that says NOT_RUN must keep saying why."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "check_all.py"


class ProductionGateLineTests(unittest.TestCase):
    """V2-26: the line is a static statement, and the script must keep it honest."""

    def setUp(self):
        self.text = SCRIPT.read_text(encoding="utf-8")

    def test_line_states_it_is_static(self):
        line = [ln for ln in self.text.splitlines() if "PRODUCTION RUNTIME GATES" in ln]
        self.assertEqual(len(line), 1, line)
        # It must not read like a gate that ran and passed, nor like a runtime reading.
        self.assertIn("NOT_RUN", line[0])
        self.assertIn("static", line[0].lower())

    def test_line_names_what_is_missing(self):
        # The statement is split over continuation lines; read it as one string.
        start = self.text.index("PRODUCTION RUNTIME GATES")
        statement = self.text[start:self.text.index(")", start) + 1].lower()
        # The three things this script does not do; drop one and the line stops being true.
        for phrase in ("production store", "power-loss", "multi-host"):
            self.assertIn(phrase, statement)

    def test_script_never_prints_pass_for_production(self):
        # A green spec run must never be reported as production acceptance.
        for match in re.finditer(r"PRODUCTION RUNTIME GATES[^\n]*", self.text):
            self.assertNotIn("PASS", match.group(0))

    def test_exit_code_ignores_the_production_line(self):
        # The return value tracks the gates that ran, not the line that did not.
        self.assertIn("return bool(failures)", self.text)


if __name__ == "__main__":
    unittest.main()
