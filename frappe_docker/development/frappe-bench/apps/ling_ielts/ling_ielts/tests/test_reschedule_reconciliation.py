"""Integration regression on DEMO fixtures; all changes rolled back, never committed.

Run from bench/sites with the bench Python. Requires prepare_demo.py fixtures.
"""
import json
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.utils import get_datetime
from ling_ielts import reschedule_audit as audit
from ling_ielts import reschedule_reconciliation as review


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        frappe.db.savepoint("review_test")
        self.m = json.loads(Path(frappe.get_site_path("private", "code_backups", "workflow_demo_manifest.json")).read_text())
        self.cs = frappe.get_doc("Course Schedule", self.m["schedules"][12])
        self.original = audit.values(self.cs)
        # Keep the fixture in the future even when the demo semester has ended.
        before = get_datetime(self.cs.schedule_date) - timedelta(days=1)
        from ling_ielts.ling_ielts.doctype.instructor_reschedule_request import instructor_reschedule_request
        for module in (audit, review, instructor_reschedule_request):
            self.enterContext(patch.object(module, "now_datetime", return_value=before))

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="review_test")
        frappe.clear_messages()
        self.assertIsNone(review.review_context.get())

    def request(self, kind="Lùi lịch"):
        doc = frappe.get_doc({"doctype": "Instructor Reschedule Request", "instructor": self.m["instructors"][0],
            "course_schedule": self.cs.name, "reason": "DEMO rollback-only reconciliation test", "status": "Chấp thuận",
            "resolution_type": kind, "new_schedule_date": self.cs.schedule_date,
            "new_from_time": "10:00:00", "new_to_time": "12:00:00", "new_room": self.m["room"]})
        doc.insert(); doc.submit(); doc.reload()
        return doc

    def cancel(self, doc, decision=review.KEEP, **kwargs):
        report = review.inspect_cancellation(doc.name)
        args = dict(name=doc.name, fingerprint=report["fingerprint"], decision=decision,
                    reason="Đã đối chiếu hồ sơ DEMO với giáo viên; giữ lịch sử buổi học.", confirmed=1)
        args.update(kwargs)
        return review.reconcile_and_cancel(**args)

    def test_shift_blockers(self):
        from ling_ielts.ling_ielts.doctype.instructor_reschedule_request import instructor_reschedule_request as controller
        request = frappe.get_doc(dict(doctype="Instructor Reschedule Request", status="Chấp thuận",
            resolution_type="Lùi lịch", course_schedule=self.cs.name, new_room=self.cs.room,
            new_schedule_date=self.cs.schedule_date, new_from_time="16:00:00", new_to_time="18:00:00"))
        with patch.object(frappe.db, "exists", return_value=True), self.assertRaisesRegex(frappe.ValidationError, "đã có điểm danh"):
            request._validate_shift()
        with patch.object(controller, "_has_student_group_conflict", return_value=True), self.assertRaisesRegex(frappe.ValidationError, "Lớp đã có"):
            request._validate_shift()
        with patch.object(controller, "_has_student_group_conflict", return_value=False), patch.object(controller, "_find_free_rooms", return_value=[]), self.assertRaisesRegex(frappe.ValidationError, "Phòng đã"):
            request._validate_shift()

    def test_invalid_shift(self):
        from frappe.utils import add_days
        for day, end, message in [(0, "21:00:00", "Thời lượng"), (7, "18:00:00", "cùng tuần")]:
            with self.subTest(day=day), self.assertRaisesRegex(frappe.ValidationError, message):
                frappe.get_doc(dict(doctype="Instructor Reschedule Request", status="Chấp thuận",
                    resolution_type="Lùi lịch", course_schedule=self.cs.name, new_room=self.cs.room,
                    new_schedule_date=add_days(self.cs.schedule_date, day),
                    new_from_time="16:00:00", new_to_time=end)).before_submit()

    def test_legacy_future_restores_verified_original(self):
        doc = self.request()
        doc.db_set({"original_schedule_data": None, "applied_schedule_data": None})
        self.cancel(doc, review.RESTORE, original=frappe.as_json(self.original))
        doc.reload(); self.cs.reload()
        self.assertEqual(doc.docstatus, 2)
        self.assertEqual(audit.values(self.cs), self.original)
        trail = frappe.parse_json(doc.cancellation_review_data)
        self.assertEqual(trail["reviewed_original"], self.original)
        self.assertEqual(trail["reviewed_by"], "Administrator")

    def test_legacy_keep_does_not_invent_original(self):
        doc = self.request()
        doc.db_set({"original_schedule_data": None, "applied_schedule_data": None})
        self.cs.reload(); before = self.cs.as_dict()
        self.cancel(doc)
        self.cs.reload(); doc.reload()
        self.assertEqual(self.cs.as_dict(), before)
        self.assertIsNone(doc.original_schedule_data)
        self.assertEqual(doc.cancellation_decision, review.KEEP)

    def test_started_lesson_can_only_keep_history(self):
        doc = self.request()
        self.cs.reload(); before = self.cs.as_dict()
        started = get_datetime(f"{self.cs.schedule_date} {self.cs.from_time}") + timedelta(minutes=1)
        with patch.object(audit, "now_datetime", return_value=started), patch.object(review, "now_datetime", return_value=started):
            with self.assertRaises(frappe.ValidationError): self.cancel(doc, review.RESTORE)
            self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "docstatus"), 1)
            self.cancel(doc)
        self.cs.reload()
        self.assertEqual(self.cs.as_dict(), before)

    def test_attendance_and_makeup_preserved(self):
        group = frappe.get_doc("Student Group", self.cs.student_group)
        if self.m["student"] not in {row.student for row in group.students}:
            group.append("students", {"student": self.m["student"], "active": 1})
            group.save()
        doc = self.request("Dạy bù")
        makeup = frappe.get_doc("Course Schedule", doc.makeup_course_schedule)
        frappe.set_user("demo.giaoviena@ling-ielts.test")  # This user's default company is DEMO.
        att = frappe.get_doc({"doctype": "Student Attendance", "student": self.m["student"],
            "date": makeup.schedule_date, "student_group": makeup.student_group,
            "course_schedule": makeup.name, "status": "Present"}).insert()
        att.submit()
        frappe.set_user("Administrator")
        before = frappe.as_json(att.as_dict()); makeup_before = frappe.as_json(makeup.as_dict())
        with self.assertRaises(frappe.ValidationError): self.cancel(doc, review.RESTORE)
        self.cancel(doc)
        att.reload(); makeup.reload(); doc.reload()
        self.assertEqual(frappe.as_json(att.as_dict()), before)
        self.assertEqual(frappe.as_json(makeup.as_dict()), makeup_before)
        self.assertEqual(doc.makeup_course_schedule, makeup.name)
        trail = frappe.parse_json(doc.cancellation_review_data)
        self.assertEqual(trail["before"]["attendance"][0]["name"], att.name)

    def test_changed_evidence_requires_reinspection(self):
        doc = self.request()
        report = review.inspect_cancellation(doc.name)
        self.cs.db_set("custom_session_status", "Đã dạy")
        with self.assertRaises(frappe.ValidationError):
            self.cancel(doc, fingerprint=report["fingerprint"])
        self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "docstatus"), 1)
        with self.assertRaises(frappe.ValidationError): self.cancel(doc, review.RESTORE)
        self.cancel(doc)

    def test_required_confirmation_reason_and_original(self):
        doc = self.request()
        for args in ({"confirmed": 0}, {"reason": " "}, {"decision": "invalid"}):
            with self.subTest(args=args), self.assertRaises(frappe.ValidationError): self.cancel(doc, **args)
        doc.db_set({"original_schedule_data": None, "applied_schedule_data": None})
        for original in (None, "{}", frappe.as_json(dict(self.original, to_time="01:00:00"))):
            with self.subTest(original=original), self.assertRaises(frappe.ValidationError):
                self.cancel(doc, review.RESTORE, original=original)
        self.assertEqual(frappe.db.get_value(doc.doctype, doc.name, "docstatus"), 1)
        self.assertIsNone(frappe.db.get_value(doc.doctype, doc.name, "cancellation_decision"))

    def test_instructor_cannot_review_and_manager_can(self):
        doc = self.request()
        frappe.set_user("demo.giaoviena@ling-ielts.test")
        with self.assertRaises(frappe.PermissionError): review.inspect_cancellation(doc.name)
        with self.assertRaises(frappe.PermissionError):
            review.reconcile_and_cancel(doc.name, "invalid", review.KEEP, "unauthorized", 1)
        frappe.set_user("demo.quanly@ling-ielts.test")
        self.cancel(doc)
        doc.reload()
        self.assertEqual(doc.cancellation_reviewed_by, frappe.session.user)

    def test_failure_after_makeup_delete_rolls_back_everything(self):
        doc = self.request("Dạy bù")
        makeup = doc.makeup_course_schedule
        from education.education.doctype.course_schedule.course_schedule import CourseSchedule
        with patch.object(CourseSchedule, "save", side_effect=RuntimeError("Simulated validation failure")):
            with self.assertRaises(RuntimeError): self.cancel(doc, review.RESTORE)
        doc.reload()
        self.assertEqual(doc.docstatus, 1)
        self.assertEqual(doc.makeup_course_schedule, makeup)
        self.assertTrue(frappe.db.exists("Course Schedule", makeup))
        self.assertFalse(doc.cancellation_review_data)

    def test_cancelled_request_cannot_be_reviewed_twice(self):
        doc = self.request()
        self.cancel(doc)
        with self.assertRaises(frappe.ValidationError): self.cancel(doc)

    def test_caller_cannot_forge_audit_or_snapshot_on_cancel(self):
        doc = self.request()
        for field in ("original_schedule_data", "cancellation_decision"):
            doc.reload()
            setattr(doc, field, "forged")
            frappe.db.savepoint("forgery_attempt")
            with self.assertRaises(frappe.ValidationError): doc.cancel()
            frappe.db.rollback(save_point="forgery_attempt")
        doc.reload()
        self.cancel(doc)


if __name__ == "__main__":
    frappe.init(site="school.localhost"); frappe.connect()
    try:
        unittest.main(verbosity=2)
    finally:
        frappe.db.rollback(); frappe.destroy()
