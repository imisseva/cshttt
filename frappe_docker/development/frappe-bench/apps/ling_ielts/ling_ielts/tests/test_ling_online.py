"""Kiểm thử tự động luồng Google Meet & thông báo cho buổi học online."""
from __future__ import annotations

import os
import sys
import types
import unittest
from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

APP_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if APP_ROOT not in sys.path:
	sys.path.insert(0, APP_ROOT)


def _install_frappe_stub_if_missing():
	if "frappe" in sys.modules:
		return

	frappe_mod = types.ModuleType("frappe")
	frappe_mod._ = lambda s: s
	frappe_mod.flags = SimpleNamespace(in_test=True)
	frappe_mod.ValidationError = type("ValidationError", (Exception,), {})
	frappe_mod.PermissionError = type("PermissionError", (Exception,), {})
	frappe_mod.db = SimpleNamespace(
		get_value=Mock(return_value=None),
		exists=Mock(return_value=False),
		set_value=Mock(),
		sql=Mock(),
	)
	frappe_mod.get_all = Mock(return_value=[])
	frappe_mod.get_doc = Mock()
	frappe_mod.enqueue = Mock()
	frappe_mod.sendmail = Mock()
	frappe_mod.log_error = Mock()
	frappe_mod.get_traceback = Mock(return_value="traceback")
	frappe_mod.throw = Mock(side_effect=lambda msg, exc=None: (_ for _ in ()).throw((exc or frappe_mod.ValidationError)(msg)))
	frappe_mod.whitelist = lambda *a, **kw: (lambda fn: fn)

	utils_mod = types.ModuleType("frappe.utils")
	utils_mod.cint = lambda v: int(v or 0)
	utils_mod.get_datetime = lambda v: v
	utils_mod.format_date = lambda v: str(v)
	utils_mod.escape_html = lambda v: str(v)
	utils_mod.getdate = lambda v: v if isinstance(v, date) else datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
	utils_mod.today = lambda: "2026-12-10"

	integrations_mod = types.ModuleType("frappe.integrations")
	doctype_mod = types.ModuleType("frappe.integrations.doctype")
	gc_pkg = types.ModuleType("frappe.integrations.doctype.google_calendar")
	gc_mod = types.ModuleType("frappe.integrations.doctype.google_calendar.google_calendar")
	gc_mod.get_google_calendar_object = Mock()
	gc_mod.format_date_according_to_google_calendar = lambda all_day, start, end: {
		"start": {"dateTime": str(start)},
		"end": {"dateTime": str(end)},
	}

	sys.modules["frappe"] = frappe_mod
	sys.modules["frappe.utils"] = utils_mod
	sys.modules["frappe.integrations"] = integrations_mod
	sys.modules["frappe.integrations.doctype"] = doctype_mod
	sys.modules["frappe.integrations.doctype.google_calendar"] = gc_pkg
	sys.modules["frappe.integrations.doctype.google_calendar.google_calendar"] = gc_mod


_install_frappe_stub_if_missing()

import frappe  # noqa: E402
from ling_ielts import ling_online  # noqa: E402


def _make_schedule(**overrides):
	data = {
		"doctype": "Course Schedule",
		"name": "CS-ONLINE-001",
		"student_group": "IELTS-5.0-A",
		"course": "IELTS Writing",
		"program": "IELTS 5.0-5.5",
		"instructor": "INS-001",
		"instructor_name": "Ms. Lan",
		"schedule_date": "2026-12-15",
		"from_time": "18:00:00",
		"to_time": "20:00:00",
		"custom_is_online": 1,
		"custom_online_meeting_link": "",
		"custom_google_calendar": "",
		"custom_google_event_id": "",
		"custom_online_notified_hash": "",
		"custom_session_status": "Đã xếp",
	}
	data.update(overrides)
	doc = SimpleNamespace(**data)
	doc.get = lambda k, default=None: getattr(doc, k, default)

	def _db_set(arg1, val=None, update_modified=True):
		if isinstance(arg1, dict):
			for k, v in arg1.items():
				setattr(doc, k, v)
		else:
			setattr(doc, arg1, val)

	doc.db_set = _db_set
	doc.check_permission = Mock()
	return doc


class LingOnlineTests(unittest.TestCase):
	def setUp(self):
		frappe.sendmail.reset_mock()
		frappe.enqueue.reset_mock()
		frappe.log_error.reset_mock()

	def test_creates_meet_link_and_dedups_second_run(self):
		doc = _make_schedule()
		sg = SimpleNamespace(students=[SimpleNamespace(student="STU-1", active=1)])
		stu = SimpleNamespace(name="STU-1", student_email_id="stu1@ling.test", user=None, enabled=1, date_of_birth="2010-01-01")
		gua_links = [SimpleNamespace(parent="STU-1", guardian="GUA-1")]
		gua = [SimpleNamespace(name="GUA-1", email_address="mom@ling.test", user=None)]

		service = MagicMock()
		service.events.return_value.insert.return_value.execute.return_value = {
			"id": "g-evt-1",
			"hangoutLink": "https://meet.google.com/abc-defg-hij",
		}
		account = SimpleNamespace(name="Ling Ielts Online", google_calendar_id="primary", push_to_google_calendar=1)

		def _get_doc(arg1, arg2=None):
			if isinstance(arg1, dict):
				return SimpleNamespace(**arg1, insert=Mock())
			if (arg1, arg2) == ("Course Schedule", doc.name):
				return doc
			if (arg1, arg2) == ("Student Group", "IELTS-5.0-A"):
				return sg
			raise KeyError((arg1, arg2))

		def _get_all(dt, **kwargs):
			if dt == "Student":
				return [stu]
			if dt == "Student Guardian":
				return gua_links
			if dt == "Guardian":
				return gua
			return []

		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe.db, "get_value", return_value={"custom_email": "lan@ling.test", "employee": None}),
			patch.object(frappe, "get_doc", side_effect=_get_doc),
			patch.object(frappe, "get_all", side_effect=_get_all),
			patch.object(ling_online, "get_active_google_calendar", return_value="Ling Ielts Online"),
			patch.object(ling_online, "_get_google_calendar_client", return_value=(service, account)),
		):
			res1 = ling_online.process_online_course_schedule(doc.name)
			res2 = ling_online.process_online_course_schedule(doc.name)

		self.assertEqual(res1["status"], "ok")
		self.assertEqual(res1["meet_link"], "https://meet.google.com/abc-defg-hij")
		self.assertEqual(doc.custom_google_event_id, "g-evt-1")
		self.assertEqual(res2["status"], "unchanged")
		self.assertEqual(frappe.sendmail.call_count, 2)

	def test_preserves_manual_link_without_google_event(self):
		doc = _make_schedule(custom_online_meeting_link="https://meet.google.com/manual-room")
		sg = SimpleNamespace(students=[])
		with (
			patch.object(frappe.db, "exists", return_value=True),
			patch.object(frappe.db, "get_value", return_value=None),
			patch.object(frappe, "get_doc", side_effect=lambda dt, nm=None: doc if dt == "Course Schedule" else sg),
			patch.object(frappe, "get_all", return_value=[]),
		):
			res = ling_online.process_online_course_schedule(doc.name)
		self.assertEqual(res["meet_link"], "https://meet.google.com/manual-room")
		self.assertEqual(doc.custom_google_event_id, "")

	def test_hook_enqueues_create_or_cancel(self):
		online_doc = _make_schedule()
		ling_online.on_course_schedule_update(online_doc)
		self.assertEqual(frappe.enqueue.call_args.args[0], "ling_ielts.ling_online.process_online_course_schedule")

		frappe.enqueue.reset_mock()
		cancelled_doc = _make_schedule(custom_is_online=0, custom_google_event_id="evt-1")
		ling_online.on_course_schedule_update(cancelled_doc)
		self.assertEqual(frappe.enqueue.call_args.args[0], "ling_ielts.ling_online.cancel_online_course_schedule_event")

	def test_missing_email_account_still_saves_meet_link(self):
		doc = _make_schedule()
		sg = SimpleNamespace(students=[])
		service = MagicMock()
		service.events.return_value.insert.return_value.execute.return_value = {
			"id": "g-evt-2",
			"hangoutLink": "https://meet.google.com/xyz-1234-abc",
		}
		account = SimpleNamespace(name="Ling Ielts Online", google_calendar_id="primary", push_to_google_calendar=1)

		with (
			patch.object(frappe.db, "exists", side_effect=lambda dt, filt=None: dt == "Course Schedule"),
			patch.object(frappe.db, "get_value", return_value=None),
			patch.object(frappe, "get_doc", side_effect=lambda dt, nm=None: doc if dt == "Course Schedule" else sg),
			patch.object(frappe, "get_all", return_value=[]),
			patch.object(ling_online, "get_active_google_calendar", return_value="Ling Ielts Online"),
			patch.object(ling_online, "_get_google_calendar_client", return_value=(service, account)),
		):
			res = ling_online.process_online_course_schedule(doc.name)

		self.assertEqual(res["meet_link"], "https://meet.google.com/xyz-1234-abc")
		self.assertTrue(res["skipped_no_email_account"])
		self.assertEqual(frappe.sendmail.call_count, 0)


if __name__ == "__main__":
	unittest.main(verbosity=2)
