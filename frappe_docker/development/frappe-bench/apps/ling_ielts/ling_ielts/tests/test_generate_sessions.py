from datetime import date, datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from ling_ielts import ling_class, ling_scheduling, transfer_credit


class ScheduleTests(TestCase):
    def test_summary_counts_per_course_sessions_and_excludes_replaced_lessons(self):
        rows = [
            (date(2026, 12, 1), "Listening", "Đã dạy"),
            (date(2026, 12, 1), "Speaking", "Đã xếp"),
            (date(2026, 12, 3), "Listening", "Dạy bù"),
            (date(2026, 12, 5), "Speaking", "Nghỉ - chờ bù"),
            (date(2026, 12, 7), "Speaking", "Đã hủy"),
            (date(2026, 12, 9), "Speaking", "Hủy"),
        ]
        with patch.object(frappe.db, "sql", return_value=rows), patch.object(frappe.db, "get_value", return_value=2):
            summary = ling_scheduling._count_group_sessions("G")
        self.assertFalse(summary["is_complete"])
        self.assertEqual(summary["pending_makeup"], 1)
        self.assertEqual(summary["total_valid"], 3)
        self.assertEqual(summary["expected_total"], 4)
        self.assertEqual(summary["by_course"], {"Listening": 2, "Speaking": 1})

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
        with patch.object(frappe, "get_doc", side_effect=load), \
             patch.object(ling_class, "_check_group"), patch.object(ling_class, "_courses", return_value=["Reading"]), \
             patch.object(ling_class, "validate_room_capacity"), \
             patch.object(ling_class, "now_datetime", return_value=datetime(2026, 12, 13)), \
             patch.object(ling_class, "_count_group_sessions", return_value={"total_valid": 12, "by_course": {"Reading": 12}}), \
             patch.object(frappe.db, "get_value", return_value=(date(2026, 12, 1), date(2026, 12, 31))), \
             patch.object(frappe.db, "exists", side_effect=[True, False, False]), \
             patch.object(frappe.db, "savepoint"), patch.object(ling_class, "is_available", side_effect=[False, True]):
            result = ling_class.generate_sessions("G", course="Reading")
        self.assertEqual([r["schedule_date"] for r in created], [date(2026, 12, 28)])
        self.assertEqual(result["remaining"], 2)
        self.assertEqual(result["skipped_existing"], 1)
        self.assertEqual(result["skipped_busy"], 1)

    def test_second_course_supports_both_same_day_and_different_day(self):
        for slot_day, expected_dates in [
            ("Thứ 2", [date(2026, 12, 14), date(2026, 12, 21)]),
            ("Thứ 3", [date(2026, 12, 15), date(2026, 12, 22)]),
        ]:
            with self.subTest(slot_day=slot_day):
                slots = [
                    frappe._dict(day_of_week="Thứ 2", course="Listening", from_time="16:00:00", to_time="18:00:00",
                                 instructor="T1", room="R1"),
                    frappe._dict(day_of_week=slot_day, course="Speaking", from_time="18:00:00", to_time="20:00:00",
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
                     patch.object(ling_class, "_check_group"), patch.object(ling_class, "_courses", return_value=["Listening", "Speaking"]), \
                     patch.object(ling_class, "validate_room_capacity"), \
                     patch.object(ling_class, "now_datetime", return_value=datetime(2026, 12, 13)), \
                     patch.object(ling_class, "_count_group_sessions", return_value={"total_valid": 2, "by_course": {"Listening": 2}}), \
                     patch.object(frappe.db, "get_value", return_value=(date(2026, 12, 1), date(2026, 12, 31))), \
                     patch.object(frappe.db, "exists", return_value=False), \
                     patch.object(frappe.db, "savepoint"), patch.object(ling_class, "is_available", return_value=True):
                    result = ling_class.generate_sessions("G", course="Speaking")
                self.assertEqual([r["schedule_date"] for r in created], expected_dates)
                self.assertEqual(result["created"], 2)
                self.assertEqual(result["remaining"], 0)

    def test_transfer_credit_validates_per_course_totals(self):
        group = frappe._dict(name="G", custom_total_sessions=2)
        rows = [
            frappe._dict(course="Listening", schedule_date="2026-12-01", from_time="16:00:00", custom_session_status="Đã dạy"),
            frappe._dict(course="Speaking", schedule_date="2026-12-02", from_time="18:00:00", custom_session_status="Đã dạy"),
            frappe._dict(course="Listening", schedule_date="2099-01-01", from_time="16:00:00", custom_session_status="Đã xếp"),
            frappe._dict(course="Speaking", schedule_date="2099-01-02", from_time="18:00:00", custom_session_status="Đã xếp"),
        ]
        with patch.object(frappe, "get_list", return_value=rows):
            total, remaining, error = transfer_credit._sessions(group, datetime(2026, 12, 18))
        self.assertEqual((total, remaining, error), (4, 2, ""))


class RoomCapacityTests(TestCase):
    def test_course_schedule_rejects_room_smaller_than_active_students(self):
        from ling_ielts import ling_room

        doc = frappe._dict(student_group="G", course="Listening", room="R1", custom_is_online=0)
        with patch.object(frappe.db, "get_value", side_effect=[5, None]), \
             patch.object(frappe.db, "sql", return_value=[(5,)]):
            ling_room.validate_course_schedule_room(doc)

        with patch.object(frappe.db, "get_value", return_value=5), \
             patch.object(frappe.db, "sql", return_value=[(6,)]):
            with self.assertRaises(frappe.ValidationError):
                ling_room.validate_course_schedule_room(doc)

        online = frappe._dict(student_group="G", course="Listening", room="R1", custom_is_online=1)
        with patch.object(frappe.db, "get_value", return_value=5), \
             patch.object(frappe.db, "sql", return_value=[(6,)]):
            ling_room.validate_course_schedule_room(online)

    def test_student_group_rejects_adding_student_above_room_capacity(self):
        from ling_ielts import ling_room

        five_active_plus_one_inactive = [
            frappe._dict(student=f"S{i}", active=1) for i in range(5)
        ] + [frappe._dict(student="S5", active=0)]
        ok_group = frappe._dict(
            name="G",
            is_new=lambda: True,
            custom_default_room="R1",
            custom_weekly_schedule=[],
            students=five_active_plus_one_inactive,
        )
        with patch.object(frappe.db, "get_value", return_value=5):
            ling_room.validate_student_group_room_capacity(ok_group)

        six_active = [frappe._dict(student=f"S{i}", active=1) for i in range(6)]
        bad_group = frappe._dict(
            name="G",
            is_new=lambda: False,
            custom_default_room=None,
            custom_weekly_schedule=[],
            students=six_active,
        )
        with patch.object(frappe, "get_all", return_value=["R1"]), \
             patch.object(frappe.db, "get_value", return_value=5):
            with self.assertRaises(frappe.ValidationError):
                ling_room.validate_student_group_room_capacity(bad_group)
