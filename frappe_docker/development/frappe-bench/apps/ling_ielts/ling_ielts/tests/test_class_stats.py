from unittest import TestCase
from unittest.mock import patch

import frappe

from ling_ielts.ai import class_stats as stats


class ClassStatsTests(TestCase):
    def test_separate_scales_and_skip_invalid_scores(self):
        rows = [dict(course="Reading", maximum_score=scale, total_score=score)
                for scale, score in [(9, 0), (9, 7), (10, 8), (9, None), (9, 10)]]
        values = stats.score_metrics(rows)
        self.assertEqual(values["excluded"], 2)
        self.assertEqual({r["scale"]: r["average"] for r in values["per_scale"]}, {9: 3.5, 10: 8})
        self.assertEqual(stats.score_metrics([])["per_scale"], [])

    def test_attendance_denominator(self):
        self.assertIsNone(stats.attendance_metrics([])["present_rate"])
        rows = [{"status": s} for s in ["Present"] * 6 + ["Leave", "Absent"]]
        self.assertEqual(stats.attendance_metrics(rows)["present_rate"], 75)

    def test_role_guards_before_query(self):
        with patch.object(stats, "actor", return_value="test"):
            for role in ("teacher", "student", "guardian", "staff"):
                with patch.object(stats, "persona", return_value=role):
                    with self.assertRaises(frappe.PermissionError):
                        stats.center_count()
                    if role != "teacher":
                        with self.assertRaises(frappe.PermissionError):
                            stats.scores("other")
