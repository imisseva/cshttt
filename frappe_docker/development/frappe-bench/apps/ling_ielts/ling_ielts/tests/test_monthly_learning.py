from unittest.mock import patch

import frappe
from frappe.utils import getdate

from ling_ielts.tests import test_resource_sharing as fixtures
from ling_ielts.ai import monthly, reports


class TestMonthlyLearning(fixtures.TestResourceSharing):
    def period(self):
        return [str(d) for d in monthly.period()]

    def test_previous_month_year_boundary(self):
        start, end = monthly.period('2027-01-01')
        self.assertEqual(str(start),'2026-12-01');self.assertEqual(str(end),'2026-12-31')
        self.assertEqual(str(monthly.period('2024-03-01')[1]),'2024-02-29')

    def test_incomplete_or_future_period_is_rejected(self):
        for start, end in [('2026-11-02', '2026-11-30'), ('2026-11-01', '2026-11-29'), ('2099-01-01', '2099-01-31')]:
            with self.assertRaises(frappe.ValidationError):
                monthly.deliver(self.student.name, self.learner, start, end)

    def test_suggestions_use_compatible_visible_courses_and_track_sources(self):
        # Supplied facts exercise recommendation rules, not fabricated live ERP data.
        facts = {'data': {'metrics': {'submitted_attendance_records': 0}, 'sections': {
            'assessments': {'data': {'records': [
                {'course': self.course.name, 'maximum_score': 9, 'total_score': 5.5},
                {'course': 'not-compatible', 'maximum_score': 100, 'total_score': 1}]}}}},
            'metadata': {'sources': [], 'truncated': False, 'missing_data': []}}
        frappe.set_user('Administrator')
        text = monthly.report_text(facts, *self.period())
        self.assertIn(self.course.course_name, text)
        self.assertEqual(facts['metadata']['sources'], [{'doctype': 'Course', 'name': self.course.name, 'fields': ['course_name']}])
        self.assertNotIn('not-compatible', text)
        facts['metadata']['truncated'] = True
        self.assertIn('chưa đủ dữ liệu', monthly.report_text(facts, *self.period()))

    def test_recipients_are_student_and_linked_parent_only(self):
        self.assertEqual(set(monthly.recipients(self.student.name)),{self.learner,self.parent})
        self.assertNotIn(self.unlinked_parent, monthly.recipients(self.student.name))

    def test_delivery_is_scoped_and_idempotent_without_ai(self):
        start,end = self.period()
        with patch.object(frappe,'sendmail') as email:
            first=monthly.deliver(self.student.name,self.learner,start,end)
            duplicate=monthly.deliver(self.student.name,self.learner,start,end)
            email.assert_not_called()
        self.assertTrue(duplicate['duplicate'])
        self.assertEqual(first['report'],duplicate['report'])
        frappe.set_user(self.learner)
        doc=reports.get_report(first['report'])
        self.assertIn('GỢI Ý KẾ HOẠCH',doc['content'])
        self.assertIn('Chưa có đủ',doc['content'])
        self.assertEqual(len(monthly.list_monthly()['reports']),1)
        frappe.set_user(self.outsider)
        with self.assertRaises(frappe.PermissionError):reports.get_report(first['report'])

    def test_parent_delivery_rechecks_relationship(self):
        start,end=self.period()
        result=monthly.deliver(self.student.name,self.parent,start,end)
        frappe.set_user(self.parent);self.assertTrue(reports.get_report(result['report'])['content'])
        frappe.set_user('Administrator');student=frappe.get_doc('Student',self.student.name)
        student.set('guardians',[]);student.save()
        self.assertTrue(monthly.deliver(self.student.name,self.parent,start,end)['skipped'])
        frappe.set_user(self.parent)
        with self.assertRaises(frappe.PermissionError):reports.get_report(result['report'])
        self.assertEqual(monthly.list_monthly()['reports'],[])

    def test_disabled_recipient_and_feature_are_skipped(self):
        start,end=self.period();frappe.set_user('Administrator')
        user=frappe.get_doc('User',self.learner);user.enabled=0;user.save()
        self.assertTrue(monthly.deliver(self.student.name,self.learner,start,end)['skipped'])
        settings=frappe.get_single('Ling AI Settings');settings.monthly_reports_enabled=0;settings.save()
        with patch.object(frappe,'enqueue') as enqueue:
            monthly.schedule_due();enqueue.assert_not_called()

    def test_schedule_enqueues_after_commit(self):
        with patch.object(frappe,'enqueue') as enqueue:
            monthly.schedule_due()
            self.assertTrue(enqueue.called)
            self.assertTrue(all(c.kwargs['enqueue_after_commit'] for c in enqueue.call_args_list))

    def test_email_optional_is_notice_only(self):
        frappe.set_user('Administrator');settings=frappe.get_single('Ling AI Settings')
        settings.monthly_reports_email=1;settings.save()
        original=frappe.db.exists
        def exists(dt,*args,**kwargs):
            return True if dt=='Email Account' else original(dt,*args,**kwargs)
        with patch.object(frappe.db,'exists',side_effect=exists),patch.object(frappe,'sendmail') as email:
            result=monthly.deliver(self.student.name,self.learner,*self.period())
            self.assertEqual(email.call_count,1)
            message=email.call_args.kwargs['message']
            self.assertIn('/monthly-progress?report=',message)
            self.assertNotIn('Điểm trung bình',message)
            self.assertEqual(email.call_args.kwargs['recipients'],[self.learner])
        self.assertTrue(frappe.get_doc('Ling AI Progress Report',result['report']).monthly_email_queued)
