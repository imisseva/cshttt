"""Isolated regression checks: no real invoices, attendance or notifications.

Run using bench's Python from sites; this suite never commits business data.
"""
import json
import unittest
from contextlib import ExitStack
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock, patch

import frappe
from ling_ielts import tasks, reschedule_audit as audit
from ling_ielts import transfer_checks as checks
from ling_ielts import transfer_credit as credit
from ling_ielts.student_leave import LingStudentLeaveApplication, guard_attendance
from ling_ielts.ling_ielts.doctype.level_transfer_request.level_transfer_request import (
    LevelTransferRequest,
    _student_placement,
)


class FeeGuardTests(unittest.TestCase):
    def test_credit(self):
        for old, left, new, attend, expected in [(20, 10, 15, 12, 3000000), (20, 18, 15, 10, -400000),
                                                (20, 10, 15, 6, 0), (24, 12, 24, 12, 750000),
                                                (20, 18, 15, 15, 2100000)]:
            values = credit.calculate_credit(6000000, old, left, 7500000, new, attend)
            self.assertEqual(values["transfer_delta"], expected)
            self.assertEqual(values["additional_fee"], max(0, expected))
            self.assertEqual(values["surplus_credit"], max(0, -expected))

    @patch("ling_ielts.class_notices.transfer")
    def test_payment_conditions(self, notify):
        cases = [({}, True), ({"docstatus": 0}, False), ({"docstatus": 2}, False),
                 ({"student": "other"}, False), ({"program": "other"}, False),
                 ({"grand_total": 99}, False), ({"outstanding_amount": 1}, False),
                 ({"custom_ling_transfer_request": "OTHER"}, False)]
        for change, allowed in cases:
            with self.subTest(change=change):
                fee = SimpleNamespace(**dict(dict(docstatus=1, student="S", program="P", company="DEMO",grand_total=100, outstanding_amount=0,custom_ling_transfer_request="REQ"), **change))
                doc = SimpleNamespace(name="REQ",additional_fee=100, fees_doc="F", student="S", new_program="P", _get_company=lambda:"DEMO",_transfer_student_groups=Mock(), db_set=Mock())
                with patch.object(frappe, "get_doc", return_value=fee), patch.object(frappe, "throw", side_effect=ValueError):
                    if allowed:
                        LevelTransferRequest.on_submit(doc)
                    else:
                        with self.assertRaises(ValueError): LevelTransferRequest.on_submit(doc)
                self.assertEqual(doc._transfer_student_groups.call_count, int(allowed))
                self.assertEqual(notify.call_count, int(allowed))
                notify.reset_mock()

    @patch("ling_ielts.class_notices.transfer")
    def test_missing_invoice_and_zero_surcharge(self, notify):
        for amount in (0, 100):
            doc = SimpleNamespace(additional_fee=amount, fees_doc=None, _transfer_student_groups=Mock(), db_set=Mock())
            with patch.object(frappe, "throw", side_effect=ValueError):
                if amount:
                    with self.assertRaises(ValueError): LevelTransferRequest.on_submit(doc)
                else:
                    LevelTransferRequest.on_submit(doc)
            self.assertEqual(doc._transfer_student_groups.call_count, int(amount == 0))
            self.assertEqual(notify.call_count, int(amount == 0))
            notify.reset_mock()


class TransferEvidenceTests(unittest.TestCase):
    def test_single_midterm_final_or_periodic_assessment_allows_transfer(self):
        for kind in ("Giữa kỳ", "Cuối kỳ", "Định kỳ", "Tuần", "Cuối tháng"):
            with self.subTest(kind=kind):
                plans = [SimpleNamespace(name="P1", schedule_date="2026-11-15", custom_ling_assessment_kind=kind)]
                result = SimpleNamespace(name="RESULT", maximum_score=9, total_score=6)
                doc = SimpleNamespace(
                    student="S",
                    current_student_group="G",
                    review_period_start=None,
                    transfer_reason="Đạt điểm vượt cấp (Giữa kỳ / Cuối kỳ / Định kỳ)",
                    proposed_by=None,
                    transfer_justification=None,
                )
                def records(dt, **kwargs):
                    return plans if dt == "Assessment Plan" else [result]
                with patch.object(frappe, "get_list", side_effect=records), patch.object(frappe, "throw", side_effect=ValueError):
                    self.assertEqual(checks.assessment_evidence(doc, 5.5), ["RESULT"])

    def test_submitted_future_dated_plan_is_accepted_when_filtered_from_start_date(self):
        doc = SimpleNamespace(
            student="S",
            current_student_group="G",
            review_period_start="2026-11-01",
            transfer_reason="Đạt điểm vượt cấp (Giữa kỳ / Cuối kỳ / Định kỳ)",
            proposed_by=None,
            transfer_justification=None,
        )
        plans = [SimpleNamespace(name="P-FUT", schedule_date="2026-12-26", custom_ling_assessment_kind="Tuần")]
        result = SimpleNamespace(name="R-FUT", maximum_score=9, total_score=7.0)
        captured = {}

        def records(dt, **kwargs):
            if dt == "Assessment Plan":
                captured.update(kwargs["filters"])
                return plans
            return [result]

        with patch.object(frappe, "get_list", side_effect=records), patch.object(frappe, "throw", side_effect=ValueError):
            self.assertEqual(checks.assessment_evidence(doc, 6.5), ["R-FUT"])
        self.assertEqual(captured["schedule_date"][0], ">=")

    def test_passing_test_succeeds_even_with_prior_low_score_and_blocks_if_none_pass(self):
        plans = [
            SimpleNamespace(name="P-LOW", schedule_date="2026-11-01", custom_ling_assessment_kind="Tuần"),
            SimpleNamespace(name="P-HIGH", schedule_date="2026-11-28", custom_ling_assessment_kind="Giữa kỳ"),
        ]
        doc = SimpleNamespace(
            student="S",
            current_student_group="G",
            review_period_start="2026-11-01",
            transfer_reason="BR-TR-01a",
            proposed_by=None,
            transfer_justification=None,
        )
        results_by_plan = {
            "P-LOW": [SimpleNamespace(name="R-LOW", maximum_score=9, total_score=5.0)],
            "P-HIGH": [SimpleNamespace(name="R-HIGH", maximum_score=9, total_score=6.0)],
        }
        def records(dt, **kwargs):
            if dt == "Assessment Plan":
                return plans
            return results_by_plan[kwargs["filters"]["assessment_plan"]]

        with patch.object(frappe, "get_list", side_effect=records), patch.object(frappe, "throw", side_effect=ValueError):
            self.assertEqual(checks.assessment_evidence(doc, 5.5), ["R-HIGH"])

            results_by_plan["P-HIGH"] = [SimpleNamespace(name="R-HIGH", maximum_score=9, total_score=5.5)]
            with self.assertRaises(ValueError):
                checks.assessment_evidence(doc, 5.5)

            results_by_plan["P-LOW"] = []
            results_by_plan["P-HIGH"] = [SimpleNamespace(name="R-BAD-SCALE", maximum_score=100, total_score=80)]
            with self.assertRaises(ValueError):
                checks.assessment_evidence(doc, 5.5)

    def test_teacher_midterm_proposal_requires_teacher_justification_and_any_eligible_pass(self):
        plans = [SimpleNamespace(name="P1", schedule_date="2026-11-28", custom_ling_assessment_kind="Giữa kỳ")]
        result = SimpleNamespace(name="RESULT", maximum_score=9, total_score=6.5)
        def records(dt, **kwargs):
            return plans if dt == "Assessment Plan" else [result]

        bad_doc = SimpleNamespace(
            student="S",
            current_student_group="G",
            review_period_start=None,
            transfer_reason="Giáo viên chủ động đề xuất giữa kỳ (BR-TR-01b)",
            proposed_by=None,
            transfer_justification=None,
        )
        good_doc = SimpleNamespace(**{**bad_doc.__dict__, "proposed_by": "INST-1", "transfer_justification": "Vượt chuẩn giữa kỳ"})
        with patch.object(frappe, "get_list", side_effect=records), patch.object(frappe, "throw", side_effect=ValueError):
            with self.assertRaises(ValueError):
                checks.assessment_evidence(bad_doc, 5.5)
            self.assertEqual(checks.assessment_evidence(good_doc, 5.5), ["RESULT"])

    def test_remaining_ignores_replaced_session_and_requires_complete_schedule(self):
        group=SimpleNamespace(name="G",program="P",custom_total_sessions=2,students=[SimpleNamespace(student="S",active=1)],check_permission=Mock())
        doc=SimpleNamespace(current_student_group="G",current_program="P",student="S",
            new_student_group="H",new_program="Q",current_fee=6000000,new_fee=7500000)
        group.disabled=0
        target=SimpleNamespace(name="H",program="Q",custom_total_sessions=2,students=[],disabled=0,check_permission=Mock())
        rows=[SimpleNamespace(name="old",schedule_date="2099-01-01",from_time="18:00:00",custom_session_status="Nghỉ - chờ bù"),
              SimpleNamespace(name="past",schedule_date="2026-01-01",from_time="18:00:00",custom_session_status="Đã dạy"),
              SimpleNamespace(name="makeup",schedule_date="2099-01-02",from_time="18:00:00",custom_session_status="Dạy bù")]
        with patch.object(frappe,"get_doc",side_effect=lambda dt, name: group if name=="G" else target),patch.object(frappe,"get_list",return_value=rows),patch.object(frappe,"throw",side_effect=ValueError):
            self.assertEqual(credit.quote(doc,strict=True)["remaining_sessions"],1)
            group.custom_total_sessions=24
            with self.assertRaises(ValueError): credit.quote(doc,strict=True)
            self.assertTrue(credit.quote(doc)["quote_note"])

    def test_autofill_fee_structure_for_new_program_and_group(self):
        doc = SimpleNamespace(
            company="tri", student=None,
            current_student_group="", current_program="", current_fee=0,
            new_student_group="", new_program="IELTS 6.0-6.5", new_fee=0,
        )
        fs_row = [SimpleNamespace(name="EDU-FST-2026-00002", company="tri", total_amount=4000000)]
        with patch.object(frappe, "get_all", return_value=fs_row):
            values = credit.quote(doc, autofill=True)
        self.assertEqual(values["new_fee_structure"], "EDU-FST-2026-00002")
        self.assertEqual(values["new_fee"], 4000000)

        target = SimpleNamespace(
            name="IETLS 6.0 toi", program="IELTS 6.0-6.5", academic_year="Ki 1", academic_term=None,
            custom_total_sessions=2, students=[], disabled=0, check_permission=Mock(),
        )
        doc.new_student_group = "IETLS 6.0 toi"
        rows = [
            SimpleNamespace(schedule_date="2099-01-01", from_time="18:00:00", custom_session_status="Đã xếp"),
            SimpleNamespace(schedule_date="2099-01-02", from_time="18:00:00", custom_session_status="Đã xếp"),
        ]
        with patch.object(frappe, "get_doc", return_value=target), patch.object(frappe, "get_list", return_value=rows), patch.object(frappe, "get_all", return_value=fs_row):
            values = credit.quote(doc, autofill=True)
        self.assertEqual(values["new_fee_structure"], "EDU-FST-2026-00002")
        self.assertEqual(values["new_fee"], 4000000)
        self.assertEqual(values["new_attend_sessions"], 2)

    def test_student_placement_returns_active_groups_and_band(self):
        with patch.object(frappe, "get_all", side_effect=[
            ["G1", "G2"],
            [SimpleNamespace(name="G1", program="P1"), SimpleNamespace(name="G2", program="P2")],
        ]), patch.object(frappe.db, "get_value", return_value=5.5):
            placed = _student_placement("S1")
        self.assertEqual(placed["current_student_group"], "G1")
        self.assertEqual(placed["current_program"], "P1")
        self.assertEqual(placed["current_upper_band"], 5.5)
        self.assertEqual(placed["active_groups"], ["G1", "G2"])


class ReminderTests(unittest.TestCase):
    def run_job(self, status="Chờ duyệt", future=False, recipients=None, stamp=None):
        doc = SimpleNamespace(name="LEAVE-TEST", doctype="Student Leave Application", docstatus=0,
                              custom_leave_status=status, custom_overdue_notified_at=stamp)
        doc.db_set = lambda key, value, **kwargs: setattr(doc, key, value)
        notification = Mock()
        now = datetime(2026, 12, 5, 18)
        with ExitStack() as stack:
            stack.enter_context(patch.object(frappe, "get_all", return_value=[doc.name]))
            stack.enter_context(patch.object(frappe, "get_doc", side_effect=lambda *args: doc if isinstance(args[0], str) else notification))
            stack.enter_context(patch.object(frappe.db, "sql"))
            stack.enter_context(patch.object(frappe.db, "savepoint"))
            stack.enter_context(patch.object(frappe.db, "rollback"))
            log = stack.enter_context(patch.object(frappe, "log_error"))
            stack.enter_context(patch.object(tasks, "now_datetime", return_value=now))
            stack.enter_context(patch.object(tasks, "_get_target_session_start", return_value=now+timedelta(minutes=1) if future else now))
            stack.enter_context(patch.object(tasks, "leave_recipients", return_value=["teacher@example.test"] if recipients is None else recipients))
            first = tasks.notify_overdue_leave_requests()
            second = tasks.notify_overdue_leave_requests()
        log.assert_not_called()
        self.assertEqual(doc.custom_leave_status, status)
        self.assertEqual(doc.docstatus, 0)
        return first, second, notification.insert.call_count

    def test_overdue_sends_once_and_keeps_pending(self):
        self.assertEqual(self.run_job(), (1, 0, 1))

    def test_future_processed_and_no_recipient(self):
        for kwargs in ({"future": True}, {"status": "Chấp thuận"}, {"status": "Từ chối"}, {"recipients": []}, {"stamp": datetime(2026, 12, 5)}):
            with self.subTest(kwargs=kwargs): self.assertEqual(self.run_job(**kwargs), (0, 0, 0))


class AttendanceTests(unittest.TestCase):
    def test_present_is_preserved_and_absent_changes_to_leave(self):
        for status in ("Present", "Absent"):
            with self.subTest(status=status):
                leave=SimpleNamespace(name="LEAVE",student="S",attendance_based_on="Course Schedule",course_schedule="CS",mark_as_present=False,db_set=Mock())
                schedule=SimpleNamespace(name="CS",student_group="G",schedule_date="2099-01-01")
                group=SimpleNamespace(students=[SimpleNamespace(student="S")])
                attendance=SimpleNamespace(name="ATT",status=status,leave_application=None,db_set=Mock())
                def get_doc(dt,name):return {"Course Schedule":schedule,"Student Group":group,"Student Attendance":attendance}[dt]
                with patch.object(frappe,"get_doc",side_effect=get_doc),patch.object(frappe.db,"sql"),patch.object(frappe.db,"exists",return_value="ATT"):
                    LingStudentLeaveApplication.update_attendance(leave)
                self.assertEqual(attendance.db_set.call_count,int(status=="Absent"))
                if status=="Absent":attendance.db_set.assert_called_once_with({"status":"Leave","leave_application":"LEAVE"})
                else: self.assertEqual(json.loads(leave.db_set.call_args.args[1]),[])

    def test_cancel_restores_only_its_attendance(self):
        snapshot=[{"name":"ATT","created":False,"status":"Absent","leave_application":None,"applied_status":"Leave"}]
        leave=SimpleNamespace(name="LEAVE",student="S",custom_attendance_restore_data=json.dumps(snapshot))
        attendance=SimpleNamespace(docstatus=1,status="Leave",leave_application="LEAVE",db_set=Mock())
        with patch.object(frappe.db,"sql"),patch.object(frappe,"get_doc",return_value=attendance):
            LingStudentLeaveApplication.cancel_attendance(leave)
        attendance.db_set.assert_called_once_with({"status":"Absent","leave_application":None})

    def test_duplicate_session_attendance_is_blocked(self):
        doc=SimpleNamespace(name="NEW",student="S",course_schedule="CS",docstatus=0)
        with patch.object(frappe.db,"sql"),patch.object(frappe.db,"exists",return_value="EXISTING"),patch.object(frappe,"throw",side_effect=ValueError):
            with self.assertRaises(ValueError):guard_attendance(doc)


class CancellationTests(unittest.TestCase):
    def test_unused_makeup_is_archived_before_delete(self):
        old = dict(schedule_date="2099-01-01", from_time="18:00:00", to_time="20:00:00", instructor="A", room="R", custom_is_online=0, custom_session_status="Đã xếp")
        applied = dict(old, custom_session_status="Nghỉ - chờ bù")
        original = SimpleNamespace(name="ORIGINAL", schedule_date="2099-01-01", from_time="18:00:00", update=Mock(), save=Mock())
        makeup = SimpleNamespace(name="MAKEUP", schedule_date="2099-01-02", from_time="18:00:00", as_dict=lambda:{"name":"MAKEUP","doctype":"Course Schedule"})
        changes=[]
        doc = SimpleNamespace(status="Chấp thuận", course_schedule="ORIGINAL", makeup_course_schedule="MAKEUP", original_schedule_data=json.dumps(old),applied_schedule_data=json.dumps(applied))
        def set_value(key,value): changes.append((key,value));setattr(doc,key,value)
        doc.db_set=set_value
        with patch.object(audit,"lock_schedule",side_effect=lambda name:original if name=="ORIGINAL" else makeup),patch.object(audit,"values",return_value=applied),patch.object(frappe.db,"exists",return_value=False),patch.object(frappe,"get_doc",return_value=makeup),patch.object(frappe,"delete_doc") as delete:
            audit.rollback_schedule(doc)
        self.assertEqual(json.loads(changes[0][1])["name"],"MAKEUP")
        self.assertEqual(changes[1],("makeup_course_schedule",None))
        delete.assert_called_once_with("Course Schedule","MAKEUP",ignore_permissions=True)
        original.update.assert_called_once_with(old)
        original.save.assert_called_once()

    def test_legacy_request_is_blocked(self):
        doc = SimpleNamespace(status="Chấp thuận", original_schedule_data=None, applied_schedule_data=None)
        with patch.object(frappe, "throw", side_effect=ValueError):
            with self.assertRaises(ValueError): audit.rollback_schedule(doc)

    def test_rejected_request_does_not_change_schedule(self):
        with patch.object(audit, "lock_schedule") as lock:
            audit.rollback_schedule(SimpleNamespace(status="Từ chối"))
            lock.assert_not_called()

    def test_restore_future_schedule_and_block_conflicts(self):
        old = dict(schedule_date="2099-01-01", from_time="18:00:00", to_time="20:00:00", instructor="A", room="R", custom_is_online=0, custom_session_status="Đã xếp")
        applied = dict(old, instructor="B")
        for changed, attendance, allowed in [(False, False, True), (True, False, False), (False, True, False)]:
            with self.subTest(changed=changed, attendance=attendance):
                schedule = Mock(name="schedule")
                schedule.name = "SCHEDULE"
                schedule.schedule_date = "2099-01-01"
                schedule.from_time = "18:00:00"
                actual = dict(applied, room="OTHER") if changed else applied
                doc = SimpleNamespace(status="Chấp thuận", course_schedule="SCHEDULE", makeup_course_schedule=None,
                    original_schedule_data=json.dumps(old), applied_schedule_data=json.dumps(applied))
                with patch.object(audit, "lock_schedule", return_value=schedule), patch.object(audit, "values", return_value=actual), patch.object(frappe.db, "exists", return_value=attendance), patch.object(frappe, "throw", side_effect=ValueError):
                    if allowed: audit.rollback_schedule(doc)
                    else:
                        with self.assertRaises(ValueError): audit.rollback_schedule(doc)
                self.assertEqual(schedule.save.call_count, int(allowed))
                if allowed: schedule.update.assert_called_once_with(old)


if __name__ == "__main__":
    frappe.init(site="school.localhost")
    frappe.connect()
    frappe.set_user("Administrator")
    try:
        unittest.main()
    finally:
        frappe.db.rollback()
        frappe.destroy()
