"""Real-document acceptance tests on DEMO fixtures; no real-money transactions."""
import json
from pathlib import Path
from datetime import timedelta
from unittest.mock import patch

import frappe
from frappe.utils import getdate, get_datetime, now_datetime
from prepare_demo import pay
from ling_ielts import tasks, ling_leave
from frappe.desk.doctype.notification_log.notification_log import NotificationLog

CHECKS=[]


def check(label, condition):
    if not condition:
        raise AssertionError(label)
    CHECKS.append(label)
    print('PASS',label,flush=True)


def rejected(label, fn, exc=frappe.ValidationError):
    frappe.db.savepoint('expected_rejection')
    try:
        fn()
    except exc:
        frappe.db.rollback(save_point='expected_rejection')
        frappe.clear_messages()
        check(label, True)
    else:
        raise AssertionError('Expected rejection: '+label)


def run():
    m=json.loads(Path(frappe.get_site_path('private','code_backups','workflow_demo_manifest.json')).read_text())
    if frappe.db.get_value('Level Transfer Request',m['transfer_request'],'docstatus') == 1:
        print('DEMO already completed. Existing acceptance report retained.',flush=True)
        return
    teacher='demo.giaoviena@ling-ielts.test';manager='demo.quanly@ling-ielts.test';student_user='demo.hocviena@ling-ielts.test'
    cs=frappe.get_doc('Course Schedule',m['schedules'][12])
    frappe.set_user('Administrator')
    alt_date=getdate(cs.schedule_date)+timedelta(days=1)
    if not frappe.db.exists('Instructor Availability',{'instructor':m['instructors'][0],'program':m['programs'][0],'available_date':alt_date}):
        frappe.get_doc({'doctype':'Instructor Availability','instructor':m['instructors'][0],'program':m['programs'][0],
                       'available_date':alt_date,'from_time':'08:00:00','to_time':'22:00:00'}).insert()
    # Three reschedule paths, including actual creation/deletion of unused drafts.
    requests=[]
    for kind in ['Đổi giáo viên','Dạy bù','Dạy bù online']:
        frappe.set_user(manager)
        cs.reload();original={k:str(cs.get(k)) for k in ['schedule_date','from_time','to_time','instructor','room','custom_session_status']}
        req=frappe.get_doc({'doctype':'Instructor Reschedule Request','instructor':m['instructors'][0],
            'course_schedule':cs.name,'reason':'DEMO acceptance - '+kind,'status':'Chấp thuận','resolution_type':'Dạy bù' if kind.startswith('Dạy bù') else kind,
            'makeup_mode':'Online' if kind=='Dạy bù online' else 'Trực tiếp',
            'new_schedule_date':alt_date,
            'new_from_time':'10:00:00','new_to_time':'12:00:00','new_room':m['room'],
            'replacement_instructor':m['instructors'][1] if kind=='Đổi giáo viên' else None})
        req.insert();req.submit();req.reload()
        makeup=req.makeup_course_schedule
        if kind.startswith('Dạy bù'):
            check(kind+' creates linked makeup',bool(makeup) and frappe.db.exists('Course Schedule',makeup))
        req.cancel();cs.reload()
        check(kind+' cancellation restores original',original=={k:str(cs.get(k)) for k in original})
        if makeup:
            check(kind+' unused makeup removed and archived',not frappe.db.exists('Course Schedule',makeup) and bool(req.cancelled_makeup_data))
        requests.append(req.name)
    # Create a normal leave request as its student, without bypassing permissions.
    target=frappe.get_doc('Course Schedule',m['schedules'][13])
    def new_leave(reason):
        return frappe.get_doc({'doctype':'Student Leave Application','student':m['student'],
            'attendance_based_on':'Course Schedule','course_schedule':target.name,'student_group':m['groups'][0],
            'from_date':target.schedule_date,'to_date':target.schedule_date,'reason':reason,'custom_leave_status':'Chờ duyệt'})
    frappe.set_user(student_user)
    start=get_datetime(f'{target.schedule_date} {target.from_time}')
    with patch.object(ling_leave,'now_datetime',return_value=start-timedelta(minutes=15)):
        rejected('Student leave submitted 15 minutes before class is rejected',lambda:new_leave('DEMO late').insert())
    leave=new_leave('DEMO acceptance - valid request');leave.insert()
    check('Student can create own leave',leave.docstatus==0)
    frappe.set_user(manager)
    check('Manager can view leave',frappe.has_permission('Student Leave Application','read',doc=leave))
    rejected('Manager cannot approve student leave',lambda:leave.submit(),frappe.PermissionError)
    leave.reload()
    # Test scheduler records with time advanced; rollback these notifications and audit stamp.
    frappe.set_user('Administrator');frappe.db.savepoint('reminder_test')
    with patch.object(tasks,'now_datetime',return_value=start),patch.object(NotificationLog,'after_insert',lambda self:None,create=True):
        sent=tasks.notify_overdue_leave_requests();again=tasks.notify_overdue_leave_requests()
        leave.reload()
        check('Overdue leave stays pending; reminder sent once',sent==1 and again==0 and leave.custom_leave_status=='Chờ duyệt' and leave.docstatus==0)
        check('Reminder records reach both assigned demo instructors',frappe.db.count('Notification Log',{'document_type':'Student Leave Application','document_name':leave.name})==2)
    frappe.db.rollback(save_point='reminder_test');leave.reload()
    frappe.set_user(teacher);leave.submit();leave.reload()
    att=frappe.db.get_value('Student Attendance',{'student':m['student'],'course_schedule':target.name,'docstatus':1},['name','status','leave_application'],as_dict=True)
    check('Assigned teacher approval creates session-specific Leave',bool(att) and att.status=='Leave' and att.leave_application==leave.name)
    leave.cancel()
    check('Cancel only cancels attendance created by that leave',frappe.db.get_value('Student Attendance',att.name,'docstatus')==2)
    # Present must not be overwritten by approving or cancelling another leave.
    frappe.db.savepoint('present_test')
    present=frappe.get_doc({'doctype':'Student Attendance','student':m['student'],'date':target.schedule_date,
        'student_group':m['groups'][0],'course_schedule':target.name,'status':'Present'})
    present.insert();present.submit()
    frappe.set_user(student_user);present_leave=new_leave('DEMO preserve presence');present_leave.insert()
    frappe.set_user(teacher);present_leave.submit();present.reload()
    check('Approval preserves existing Present',present.status=='Present' and not present.leave_application)
    present_leave.cancel();present.reload()
    check('Cancel preserves existing Present',present.status=='Present' and present.docstatus==1)
    frappe.db.rollback(save_point='present_test')
    # Actual Fees -> partial Payment Entry -> remaining Payment Entry -> transfer.
    frappe.set_user(manager)
    transfer=frappe.get_doc('Level Transfer Request',m['transfer_request'])
    check('Eligibility evidence includes five submitted assessments',len(transfer.refresh_checks()['evidence'])==5)
    invoice=transfer.create_surcharge_invoice();transfer.reload()
    check('Repeated invoice action reuses the same invoice',transfer.create_surcharge_invoice()==invoice)
    fee=frappe.get_doc('Fees',invoice)
    check('Surcharge is 1,200,000 in DEMO Company',fee.company==m['company'] and fee.grand_total==1200000)
    rejected('Transfer rejected before surcharge payment',lambda:transfer.submit());transfer.reload()
    p1=pay(fee,600000)
    check('Partial receipt leaves 600,000 outstanding',fee.outstanding_amount==600000)
    rejected('Transfer rejected after partial payment',lambda:transfer.submit());transfer.reload()
    p2=pay(fee)
    check('Final receipt settles surcharge',fee.outstanding_amount==0)
    transfer.submit();transfer.reload()
    old=frappe.get_doc('Student Group',m['groups'][0]);new=frappe.get_doc('Student Group',m['groups'][1])
    check('Paid student moved from old group to new group',m['student'] not in [r.student for r in old.students] and m['student'] in [r.student for r in new.students])
    check('Transfer finalized once',transfer.docstatus==1 and transfer.status=='Hoàn tất chuyển lớp')
    frappe.set_user('Administrator');frappe.db.commit()
    result={'checks':CHECKS,'reschedule_requests':requests,'leave_request':leave.name,'surcharge':invoice,'payments':[p1,p2],
        'transfer':transfer.name,'company':m['company'],'student':m['student'],'groups':m['groups']}
    Path(frappe.get_site_path('private','code_backups','workflow_demo_acceptance.json')).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print('ACCEPTANCE COMPLETE',json.dumps(result,ensure_ascii=False),flush=True)


if __name__=='__main__':
    frappe.init(site='school.localhost');frappe.connect()
    try:
        with patch.object(frappe,'publish_realtime'):
            run()
    except Exception:
        frappe.db.rollback();raise
    finally:frappe.destroy()
