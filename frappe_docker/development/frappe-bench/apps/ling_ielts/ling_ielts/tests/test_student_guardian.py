"""Age boundary and conditional mandatory checks; no Student is persisted."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import frappe
from ling_ielts import student_guardian as rules


class GuardianAgeTests(unittest.TestCase):
    def test_completed_years(self):
        for birth, day, expected in [
            ("2007-12-05", "2026-12-05", 19),
            ("2007-12-06", "2026-12-05", 18),
            ("2008-12-05", "2026-12-05", 18),
            ("2008-02-29", "2027-02-28", 18),
            ("2008-02-29", "2027-03-01", 19),
        ]:
            with self.subTest(birth=birth, day=day):
                self.assertEqual(rules.completed_age(birth, day), expected)

    def test_guardian_requirement(self):
        for birth, guardians, allowed in [
            (None, [], False), ("2027-01-01", [], False),
            ("2007-12-05", [], True), ("2007-12-06", [], False),
            ("2008-12-05", [], False),
            ("2008-12-05", [SimpleNamespace(guardian="G")], True),
            ("2008-12-05", [SimpleNamespace(guardian=None)], False),
        ]:
            with self.subTest(birth=birth, allowed=allowed):
                doc=SimpleNamespace(date_of_birth=birth, guardians=guardians)
                with patch.object(rules,"today",return_value="2026-12-05"),patch.object(frappe,"throw",side_effect=ValueError):
                    if allowed:rules.validate_guardian_by_age(doc)
                    else:
                        with self.assertRaises(ValueError):rules.validate_guardian_by_age(doc)


if __name__ == "__main__":
    frappe.init(site="school.localhost")
    try:
        unittest.main()
    finally:
        frappe.destroy()
