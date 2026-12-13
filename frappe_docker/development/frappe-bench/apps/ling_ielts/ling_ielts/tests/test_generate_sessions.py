from datetime import date, datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from ling_ielts import ling_class, ling_scheduling


class ScheduleTests(TestCase):
    def test_summary_uses_class_total_and_excludes_replaced_lessons(self):
        rows = [("Đã dạy",), ("Dạy bù",), ("Nghỉ - chờ bù",), ("Đã hủy",), ("Hủy",)]
        with patch.object(frappe.db, "sql", return_value=rows), patch.object(frappe.db, "get_value", return_value=2):
            summary = ling_scheduling._count_group_sessions("G")
        self.assertTrue(summary["is_complete"])
        self.assertEqual(summary["pending_makeup"], 1)
        self.assertEqual(summary["total_valid"], 2)

    def test_batch_stops_at_term_end_and_skips_conflicts(self):
        slot = frappe._dict(day_of_week="Thứ 2", from_time="14:00:00", to_time="15:00:00",
                            instructor="Teacher", room="Room")
        group = frappe._dict(name="G", group_based_on="Batch", program="P", academic_term="T",
            custom_total_sessions=15, custom_start_date=date(2026, 12, 1), custom_weekly_schedule=[slot])
        created = []
        def load(dt, *args, **kwargs):
            if dt == "Student Group":
                return group
            return Mock(insert=lambda: created.append(dt))
        with patch.object(frappe, "get_doc", side_effect=load), \
             patch.object(ling_class, "_check_group"), patch.object(ling_class, "_courses", return_value=["Reading"]), \
             patch.object(ling_class, "now_datetime", return_value=datetime(2026, 12, 13)), \
             patch.object(ling_class, "_count_group_sessions", return_value={"total_valid": 12}), \
             patch.object(frappe.db, "get_value", return_value=(date(2026, 12, 1), date(2026, 12, 31))), \
             patch.object(frappe.db, "exists", side_effect=[True, False, False]), \
             patch.object(frappe.db, "savepoint"), patch.object(ling_class, "is_available", side_effect=[False, True]):
            result = ling_class.generate_sessions("G", course="Reading")
        self.assertEqual([r["schedule_date"] for r in created], [date(2026, 12, 28)])
        self.assertEqual(result["remaining"], 2)
        self.assertEqual(result["skipped_existing"], 1)
        self.assertEqual(result["skipped_busy"], 1)
