"""Idempotent DEMO fixtures; accounting entries belong only to a DEMO Company."""
import json
from pathlib import Path
from datetime import timedelta

import frappe
from frappe.utils import getdate, today, now_datetime
from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry

SITE = "school.localhost"
PREFIX = "[DEMO] "
REPORT = {}


def ensure(dt, filters, data, submit=False):
    name = frappe.db.get_value(dt, filters, "name")
    if name:
        return frappe.get_doc(dt, name)
    doc = frappe.get_doc({"doctype": dt, **data})
    doc.insert(ignore_permissions=True)
    if submit:
        doc.submit()
    print("Created", dt, doc.name, flush=True)
    return doc


def pay(fee, amount=None):
    fee.reload()
    if fee.outstanding_amount <= 0:
        return None
    payment = get_payment_entry("Fees", fee.name, party_type="Student", payment_type="Receive",
        party_amount=fee.outstanding_amount,
        bank_account=frappe.db.get_value("Company", fee.company, "default_cash_account"))
    if amount is not None:
        payment.paid_amount = amount
        payment.received_amount = amount
        payment.references[0].allocated_amount = amount
    payment.remarks = "DEMO ONLY - simulated receipt for workflow acceptance testing"
    payment.insert(ignore_permissions=True)
    payment.submit()
    fee.reload()
    print("DEMO payment", payment.name, "outstanding", fee.outstanding_amount, flush=True)
    return payment.name


def setup():
    frappe.set_user("Administrator")
    manifest=Path(frappe.get_site_path('private','code_backups','workflow_demo_manifest.json'))
    manifest.parent.mkdir(parents=True, exist_ok=True)
    if manifest.exists():
        previous=json.loads(manifest.read_text(encoding='utf-8'))
        if frappe.db.get_value('Level Transfer Request',previous.get('transfer_request'),'docstatus') == 1:
            print('DEMO already completed. Existing manifest retained.',flush=True)
            return
    now = getdate(today())
    old_term=frappe.db.get_value('Academic Term',{'academic_year':PREFIX+'2026-2027','term_name':'Luồng 5-7'},'term_end_date')
    if old_term:
        now=getdate(old_term)-timedelta(days=120)
    review_start = now - timedelta(days=now.weekday() + 28)
    year = ensure("Academic Year", {"academic_year_name": PREFIX+"2026-2027"}, {
        "academic_year_name": PREFIX+"2026-2027", "year_start_date": review_start-timedelta(days=30), "year_end_date": now+timedelta(days=180)})
    term = ensure("Academic Term", {"academic_year": year.name, "term_name": "Luồng 5-7"}, {
        "academic_year": year.name, "term_name": "Luồng 5-7", "term_start_date": review_start, "term_end_date": now+timedelta(days=120)})
    holiday = ensure("Holiday List", {"holiday_list_name": PREFIX+"Lịch demo"}, {
        "holiday_list_name": PREFIX+"Lịch demo", "from_date": review_start-timedelta(days=30), "to_date": now+timedelta(days=180)})
    company = ensure("Company", {"company_name": "Ling IELTS Demo"}, {
        "company_name": "Ling IELTS Demo", "abbr": "LID", "default_currency": "VND", "country": "Vietnam", "chart_of_accounts": "Standard", "default_holiday_list": holiday.name})
    if company.default_holiday_list != holiday.name:
        company.default_holiday_list=holiday.name;company.save(ignore_permissions=True)
    accounts = frappe.db.get_value("Company", company.name, ["default_receivable_account", "default_income_account", "default_cash_account", "cost_center"], as_dict=True)
    assert all(accounts.values()), accounts
    role_sets = {
        "demo.giaoviena@ling-ielts.test": ["Instructor", "Academics User"],
        "demo.giaovienb@ling-ielts.test": ["Instructor", "Academics User"],
        "demo.quanly@ling-ielts.test": ["Education Manager", "Academics User", "Accounts Manager", "Accounts User"],
        "demo.hocviena@ling-ielts.test": ["Student"],
    }
    for email, roles in role_sets.items():
        user = ensure("User", {"name": email}, {"email": email, "first_name": PREFIX+email.split('@')[0], "enabled": 1, "send_welcome_email": 0, "roles": [{"role":r} for r in roles]})
        frappe.defaults.set_user_default("company", company.name, user=user.name)
    course = ensure("Course", {"course_name": PREFIX+"IELTS Listening"}, {"course_name": PREFIX+"IELTS Listening", "custom_required_room_type": "Phòng Listening"})
    room = ensure("Room", {"room_name": PREFIX+"Listening"}, {"room_name": PREFIX+"Listening", "custom_room_type": "Phòng Listening", "seating_capacity": 24})
    programs = []
    for name, upper in [("IELTS 5.0-5.5",5.5),("IELTS 6.0-6.5",6.5)]:
        programs.append(ensure("Program", {"program_name":PREFIX+name}, {"program_name":PREFIX+name,"custom_ielts_upper_band":upper,"courses":[{"course":course.name}]}))
    instructors=[]
    for letter,email in [("A","demo.giaoviena@ling-ielts.test"),("B","demo.giaovienb@ling-ielts.test")]:
        instructors.append(ensure("Instructor", {"instructor_name":PREFIX+"Giáo viên "+letter}, {"instructor_name":PREFIX+"Giáo viên "+letter,"status":"Active","custom_email":email,"custom_teaching_levels":"; ".join(p.name for p in programs)}))
    student=ensure("Student", {"student_email_id":"demo.hocviena@ling-ielts.test"}, {"first_name":PREFIX+"Học viên A","student_email_id":"demo.hocviena@ling-ielts.test","user":"demo.hocviena@ling-ielts.test","date_of_birth":"2000-01-01","joining_date":review_start,"guardians":[]})
    category=ensure("Fee Category", {"category_name":PREFIX+"Học phí"}, {"category_name":PREFIX+"Học phí"})
    structures=[]
    for program,amount in zip(programs,[6000000,8400000]):
        structures.append(ensure("Fee Structure", {"program":program.name,"academic_year":year.name,"receivable_account":accounts.default_receivable_account,"docstatus":1}, {
            "program":program.name,"academic_year":year.name,"academic_term":term.name,"company":company.name,
            "receivable_account":accounts.default_receivable_account,"income_account":accounts.default_income_account,"cost_center":accounts.cost_center,
            "custom_ling_income_account":accounts.default_income_account,
            "components":[{"fees_category":category.name,"amount":amount}]},submit=True))
    enrollment=ensure("Program Enrollment", {"student":student.name,"program":programs[0].name,"docstatus":1}, {"student":student.name,"program":programs[0].name,"academic_year":year.name,"academic_term":term.name,"enrollment_date":review_start},submit=True)
    tuition=ensure("Fees", {"student":student.name,"program":programs[0].name,"company":company.name,"docstatus":1}, {
        "student":student.name,"program":programs[0].name,"company":company.name,"academic_year":year.name,"academic_term":term.name,
        "program_enrollment":enrollment.name,"fee_structure":structures[0].name,"posting_date":today(),"due_date":today(),
        "receivable_account":accounts.default_receivable_account,"income_account":accounts.default_income_account,"cost_center":accounts.cost_center,
        "send_payment_request":0,"components":[{"fees_category":category.name,"amount":6000000,"description":"DEMO tuition"}]},submit=True)
    base_payment=pay(tuition)
    groups=[]
    for i,program in enumerate(programs):
        groups.append(ensure("Student Group", {"student_group_name":PREFIX+program.program_name.removeprefix(PREFIX)}, {
            "student_group_name":program.program_name,"group_based_on":"Batch","program":program.name,"academic_year":year.name,"academic_term":term.name,
            "instructors":[{"instructor":teacher.name} for teacher in instructors],
            "students":[{"student":student.name,"active":1}] if i==0 else []}))
    dates=[review_start+timedelta(days=2*i) for i in range(12)]+[now+timedelta(days=2+2*i) for i in range(12)]
    schedules=[]
    for date in dates:
        for teacher in instructors:
            ensure("Instructor Availability", {"instructor":teacher.name,"available_date":date,"program":programs[0].name}, {
                "instructor":teacher.name,"available_date":date,"program":programs[0].name,"from_time":"08:00:00","to_time":"22:00:00"})
        schedules.append(ensure("Course Schedule", {"student_group":groups[0].name,"schedule_date":date,"from_time":"18:00:00"}, {
            "student_group":groups[0].name,"program":programs[0].name,"course":course.name,"instructor":instructors[0].name,
            "schedule_date":date,"from_time":"18:00:00","to_time":"20:00:00","room":room.name,
            "custom_session_status":"Đã dạy" if date<now else "Đã xếp"}))
    root=frappe.db.get_value("Assessment Group",{"is_group":1},"name")
    assert root,"Assessment Group root missing"
    frappe.db.commit()
    print('DEMO classes, tuition and 24 schedules committed.',flush=True)
    assessment_group=ensure("Assessment Group", {"assessment_group_name":PREFIX+"Đánh giá 4 tuần"}, {"assessment_group_name":PREFIX+"Đánh giá 4 tuần","parent_assessment_group":root,"is_group":1})
    criteria=ensure("Assessment Criteria", {"assessment_criteria":PREFIX+"Band tổng"}, {"assessment_criteria":PREFIX+"Band tổng"})
    scale=ensure("Grading Scale", {"grading_scale_name":PREFIX+"IELTS"}, {"grading_scale_name":PREFIX+"IELTS","intervals":[{"grade_code":"DEMO","threshold":0}]})
    plans=[];results=[]
    for i,date in enumerate([review_start+timedelta(days=7*k) for k in range(4)]+[review_start+timedelta(days=27)]):
        exam_group=ensure("Assessment Group",{"assessment_group_name":PREFIX+f"Bài đánh giá {i+1}"},{"assessment_group_name":PREFIX+f"Bài đánh giá {i+1}","parent_assessment_group":assessment_group.name})
        plan=ensure("Assessment Plan", {"assessment_name":PREFIX+f"Tuần {i+1}" if i<4 else PREFIX+"Cuối tháng","student_group":groups[0].name}, {
            "assessment_name":PREFIX+f"Tuần {i+1}" if i<4 else PREFIX+"Cuối tháng","student_group":groups[0].name,"program":programs[0].name,
            "academic_year":year.name,"academic_term":term.name,"course":course.name,"assessment_group":exam_group.name,"grading_scale":scale.name,
            "schedule_date":date,"from_time":"12:00:00","to_time":"13:00:00","room":room.name,"examiner":instructors[0].name,
            "maximum_assessment_score":9,"custom_ling_assessment_kind":"Tuần" if i<4 else "Cuối tháng",
            "assessment_criteria":[{"assessment_criteria":criteria.name,"maximum_score":9}]},submit=True)
        result=ensure("Assessment Result", {"assessment_plan":plan.name,"student":student.name,"docstatus":1}, {
            "assessment_plan":plan.name,"student":student.name,"details":[{"assessment_criteria":criteria.name,"maximum_score":9,"score":6}]},submit=True)
        plans.append(plan.name);results.append(result.name)
    transfer=ensure("Level Transfer Request", {"student":student.name,"company":company.name,"docstatus":0}, {
        "student":student.name,"company":company.name,"current_student_group":groups[0].name,"current_program":programs[0].name,
        "new_student_group":groups[1].name,"new_program":programs[1].name,"proposed_by":instructors[0].name,
        "transfer_reason":"Vượt cấp qua bài kiểm tra tuần/tháng (BR-TR-01a)","review_period_start":review_start,
        "total_sessions":24,"remaining_sessions":12,"current_fee":6000000,"new_fee":8400000,"status":"Học viên đồng ý"})
    check=transfer.refresh_checks();transfer.save(ignore_permissions=True)
    assert 0 <= check['remaining_sessions'] <= 24 and check['additional_fee']==round(2400000*check['remaining_sessions']/24),check
    REPORT.update(company=company.name,academic_year=year.name,academic_term=term.name,student=student.name,groups=[g.name for g in groups],
        instructors=[i.name for i in instructors],users=list(role_sets),course=course.name,room=room.name,programs=[p.name for p in programs],
        enrollment=enrollment.name,fee_structures=[s.name for s in structures],base_tuition=tuition.name,base_payment=base_payment,
        schedules=[s.name for s in schedules],assessment_plans=plans,assessment_results=results,transfer_request=transfer.name,review_start=str(review_start))
    frappe.db.commit()
    dest=Path(frappe.get_site_path('private','code_backups','workflow_demo_manifest.json'))
    dest.write_text(json.dumps(REPORT,ensure_ascii=False,indent=2),encoding='utf-8')
    print('DEMO READY',json.dumps(REPORT,ensure_ascii=False),flush=True)


if __name__=='__main__':
    frappe.init(site=SITE);frappe.connect()
    try:setup()
    except Exception:
        frappe.db.rollback();raise
    finally:frappe.destroy()
