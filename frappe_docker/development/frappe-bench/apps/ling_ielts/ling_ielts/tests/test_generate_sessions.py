from datetime import date, datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from ling_ielts import ling_class, ling_scheduling, transfer_credit


class ScheduleTests(TestCase):
    def test_summary_counts_distinct_study_days_and_per_course_sessions(self):
        rows = [
            (date(2026, 12, 1), "Listening", "Đã dạy"),
            (date(2026, 12, 1), "Reading", "Đã xếp"),
            (date(2026, 12, 3), "Listening", "Dạy bù"),
            (date(2026, 12, 5), "Listening", "Nghỉ - chờ bù"),
            (date(2026, 12, 7), "Reading", "Đã hủy"),
            (date(2026, 12, 9), "Reading", "Hủy"),
        ]
        with patch.object(frappe.db, "sql", return_value=rows), patch.object(frappe.db, "get_value", return_value=2):
            summary = ling_scheduling._count_group_sessions("G")
        self.assertTrue(summary["is_complete"])
        self.assertEqual(summary["pending_makeup"], 1)
        self.assertEqual(summary["total_valid"], 2)
        self.assertEqual(summary["by_course"], {"Listening": 2, "Reading": 1})
        self.assertEqual(summary["valid_dates"], ["2026-12-01", "2026-12-03"])

    def test_weekly_schedule_allows_non_overlapping_same_day_slots_and_blocks_overlap(self):
        instructors = [frappe._dict(instructor="T1"), frappe._dict(instructor="T2")]
        base = dict(program="P", custom_total_sessions=24, instructors=instructors)
        ok_doc = frappe._dict(
            **base,
            custom_weekly_schedule=[
                frappe._dict(day_of_week="Thứ 2", course="Listening", from_time="18:00:00", to_time="19:30:00", instructor="T1"),
                frappe._dict(day_of_week="Thứ 2", course="Reading", from_time="19:30:00", to_time="21:00:00", instructor="T2"),
            ],
        )
        overlap_doc = frappe._dict(
            **base,
            custom_weekly_schedule=[
                frappe._dict(day_of_week="Thứ 2", course="Listening", from_time="18:00:00", to_time="19:30:00", instructor="T1"),
                frappe._dict(day_of_week="Thứ 2", course="Reading", from_time="19:00:00", to_time="20:30:00", instructor="T2"),
            ],
        )
        with patch.object(ling_class, "_courses", return_value=["Listening", "Reading"]):
            ling_class.validate_weekly_schedule(ok_doc)
            with self.assertRaises(frappe.ValidationError):
                ling_class.validate_weekly_schedule(overlap_doc)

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
        prior_dates = [f"2026-11-{d:02d}" for d in range(1, 13)]
        with patch.object(frappe, "get_doc", side_effect=load), \
             patch.object(ling_class, "_check_group"), patch.object(ling_class, "_courses", return_value=["Reading"]), \
             patch.object(ling_class, "now_datetime", return_value=datetime(2026, 12, 13)), \
             patch.object(ling_class, "_count_group_sessions", return_value={
                 "total_valid": 12, "by_course": {"Reading": 12}, "valid_dates": prior_dates,
             }), \
             patch.object(frappe.db, "get_value", return_value=(date(2026, 12, 1), date(2026, 12, 31))), \
             patch.object(frappe.db, "exists", side_effect=[True, False, False]), \
             patch.object(frappe.db, "savepoint"), patch.object(ling_class, "is_available", side_effect=[False, True]):
            result = ling_class.generate_sessions("G", course="Reading")
        self.assertEqual([r["schedule_date"] for r in created], [date(2026, 12, 28)])
        self.assertEqual(result["remaining"], 2)
        self.assertEqual(result["skipped_existing"], 1)
        self.assertEqual(result["skipped_busy"], 1)

    def test_second_course_generates_on_existing_study_days_without_exceeding_day_cap(self):
        slots = [
            frappe._dict(day_of_week="Thứ 2", course="Listening", from_time="18:00:00", to_time="19:30:00",
                         instructor="T1", room="R1"),
            frappe._dict(day_of_week="Thứ 2", course="Reading", from_time="19:30:00", to_time="21:00:00",
                         instructor="T2", room="R2"),
            frappe._dict(day_of_week="Thứ 3", course="Reading", from_time="19:30:00", to_time="21:00:00",
                         instructor="T2", room="R2"),
        ]
        group = frappe._dict(name="G", group_based_on="Batch", program="P", academic_term="T",
            custom_total_sessions=2, custom_start_date=date(2026, 12, 14), custom_weekly_schedule=slots)
        created = []
        def load(dt, *args, **kwargs):
            if dt == "Student Group":
                return group
            return Mock(insert=lambda: created.append(dt))
        with patch.object(frappe, "get_doc", side_effect=load), \
             patch.object(ling_class, "_check_group"), patch.object(ling_class, "_courses", return_value=["Listening", "Reading"]), \
             patch.object(ling_class, "now_datetime", return_value=datetime(2026, 12, 13)), \
             patch.object(ling_class, "_count_group_sessions", return_value={
                 "total_valid": 2, "by_course": {"Listening": 2}, "valid_dates": ["2026-12-14", "2026-12-21"],
             }), \
             patch.object(frappe.db, "get_value", return_value=(date(2026, 12, 1), date(2026, 12, 31))), \
             patch.object(frappe.db, "exists", return_value=False), \
             patch.object(frappe.db, "savepoint"), patch.object(ling_class, "is_available", return_value=True):
            result = ling_class.generate_sessions("G", course="Reading")
        self.assertEqual([(r["course"], r["schedule_date"], r["from_time"]) for r in created], [
            ("Reading", date(2026, 12, 14), "19:30:00"),
            ("Reading", date(2026, 12, 21), "19:30:00"),
        ])
        self.assertEqual(result["created"], 2)
        self.assertEqual(result["remaining"], 0)
        self.assertEqual(result["class_days"], 2)
        self.assertEqual(result["skipped_day_limit"], 1)

    def test_transfer_credit_counts_distinct_study_days(self):
        group = frappe._dict(name="G", custom_total_sessions=2)
        rows = [
            frappe._dict(schedule_date="2026-12-01", from_time="18:00:00", custom_session_status="Đã dạy"),
            frappe._dict(schedule_date="2026-12-01", from_time="19:30:00", custom_session_status="Đã dạy"),
            frappe._dict(schedule_date="2099-01-01", from_time="18:00:00", custom_session_status="Đã xếp"),
            frappe._dict(schedule_date="2099-01-01", from_time="19:30:00", custom_session_status="Đã xếp"),
        ]
        with patch.object(frappe, "get_list", return_value=rows):
            total, remaining, error = transfer_credit._sessions(group, datetime(2026, 12, 18))
        self.assertEqual((total, remaining, error), (2, 1, ""))
