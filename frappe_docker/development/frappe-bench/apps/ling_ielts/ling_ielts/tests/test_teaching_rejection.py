import uuid
from unittest import TestCase
from unittest.mock import patch

import frappe
from frappe.utils import today

from ling_ielts.setup_roles import LING_ROLE_PROFILES


class TeachingRejectionTests(TestCase):
    """Run in a dedicated Bench process on a QA site with a linked teacher and upcoming lesson."""

    def test_rejection_and_delivery(self):
        dt = "Instructor Reschedule Request"
        tag = "QA-" + uuid.uuid4().hex[:10]
        manager = tag.lower() + "@example.test"
        original = frappe.session.user
        frappe.db.savepoint("qa_rejection")
        self.addCleanup(frappe.db.rollback, save_point="qa_rejection")
        self.addCleanup(frappe.set_user, original)
        for method in ("sendmail", "publish_realtime", "enqueue"):
            self.enterContext(patch.object(frappe, method))
        frappe.set_user("Administrator")
        schedule = frappe.get_all("Course Schedule",
            filters={"schedule_date": [">", today()], "docstatus": ["<", 2]},
            fields=["name", "instructor", "modified"], limit=1)
        if not schedule:
            self.skipTest("No upcoming lesson")
        lesson = schedule[0]
        teacher = frappe.db.get_value("Instructor", lesson.instructor, "custom_email")
        if not teacher or not frappe.db.get_value("User", teacher, "enabled"):
            self.skipTest("No active teacher account")
        frappe.get_doc(dict(doctype="User", email=manager, first_name=tag, send_welcome_email=0,
            user_type="System User", roles=[{"role": role} for role in LING_ROLE_PROFILES["Ling IELTS - Quản lý"]])).insert()
        frappe.set_user(teacher)
        request = frappe.get_doc(dict(doctype=dt, course_schedule=lesson.name, instructor=lesson.instructor,
            reason=tag, status="Chờ duyệt")).insert(set_name=tag)
        request.status = "Từ chối"
        request.rejection_reason = "QA"
        with self.assertRaises(frappe.PermissionError):
            request.save()

        frappe.set_user(manager)
        request.reload()
        request.status = "Từ chối"
        request.rejection_reason = "   "
        with self.assertRaises(frappe.ValidationError):
            request.submit()

        request.reload()
        reason = "Không có giáo viên thay ca & lớp đang thi."
        request.status = "Từ chối"
        request.rejection_reason = "  " + reason + "  "
        request.save()
        filters = {"document_type": dt, "document_name": tag, "for_user": teacher}
        self.assertEqual(frappe.db.count("Notification Log", filters), 0)
        request.submit()
        frappe.set_user(teacher)
        request.reload()
        request.check_permission("read")
        self.assertEqual(request.docstatus, 1)
        self.assertEqual(request.rejection_reason, reason)
        self.assertEqual(request.reason, tag)
        self.assertEqual(request.approved_by.lower(), manager)
        notices = frappe.get_list("Notification Log", filters=filters, fields=["subject", "description"])
        self.assertEqual(len(notices), 1)
        self.assertIn("từ chối", notices[0].subject)
        self.assertIn("Không có giáo viên thay ca", notices[0].description)
        self.assertEqual(frappe.db.get_value("Course Schedule", lesson.name, "modified"), lesson.modified)
