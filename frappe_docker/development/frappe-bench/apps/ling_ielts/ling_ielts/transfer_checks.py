"""Transfer evidence: explicit IELTS bands and a complete scheduled course."""
from datetime import timedelta

import frappe
from frappe import _
from frappe.utils import flt, getdate, now_datetime
from ling_ielts.transfer_credit import quote


def check_levels(doc):
    old = flt(frappe.db.get_value("Program", doc.current_program, "custom_ielts_upper_band"))
    new = flt(frappe.db.get_value("Program", doc.new_program, "custom_ielts_upper_band"))
    if not 0 < old < new <= 9:
        frappe.throw(_("Hãy cấu hình cận trên band IELTS cho hai Program. Cấp mới phải cao hơn cấp hiện tại (BR-TR-08)."))
    return old


def assessment_evidence(doc, upper_band):
    if not doc.review_period_start:
        frappe.throw(_("Hãy chọn ngày bắt đầu chu kỳ đánh giá 4 tuần."))
    start = getdate(doc.review_period_start)
    end = start + timedelta(days=27)
    if end > getdate(now_datetime()) and "BR-TR-01a" in (doc.transfer_reason or ""):
        frappe.throw(_("Chu kỳ 4 tuần chưa kết thúc."))
    plans = frappe.get_list("Assessment Plan", filters={"student_group": doc.current_student_group,
        "docstatus": 1, "schedule_date": ["between", [start, min(end, getdate(now_datetime()))]]},
        fields=["name", "schedule_date", "custom_ling_assessment_kind"], limit_page_length=0)
    weekly = set()
    monthly = False
    evidence = []
    for plan in plans:
        kind = plan.custom_ling_assessment_kind
        if kind not in ("Tuần", "Cuối tháng"):
            continue
        if "BR-TR-01b" in (doc.transfer_reason or "") and kind != "Tuần":
            continue
        results = frappe.get_list("Assessment Result", filters={"assessment_plan": plan.name,
            "student": doc.student, "docstatus": 1}, fields=["name", "maximum_score", "total_score"], limit_page_length=0)
        if not results:
            continue
        # No implicit conversion of percentages or arbitrary school grades.
        if any(flt(r.maximum_score) != 9 or not 0 <= flt(r.total_score) <= 9 for r in results):
            frappe.throw(_("Kết quả {0} phải dùng thang band 0–9 để xét chuyển cấp.").format(plan.name))
        if any(flt(r.total_score) <= upper_band for r in results):
            frappe.throw(_("Bài {0} chưa vượt cận trên band hiện tại.").format(plan.name))
        week = (getdate(plan.schedule_date) - start).days // 7
        if kind == "Tuần":
            weekly.add(week)
        elif week == 3:
            monthly = True
        evidence.extend(r.name for r in results)
    if "BR-TR-01a" in (doc.transfer_reason or ""):
        if weekly != {0, 1, 2, 3} or not monthly:
            frappe.throw(_("Cần kết quả vượt cấp ở đủ 4 tuần và bài cuối tháng trong tuần thứ tư (BR-TR-01/05)."))
    elif "BR-TR-01b" in (doc.transfer_reason or ""):
        if not doc.proposed_by or not doc.transfer_justification or not weekly:
            frappe.throw(_("Đề xuất giữa kỳ cần giáo viên, lý do và ít nhất một bài kiểm tra tuần vượt cấp."))
    else:
        frappe.throw(_("Hãy chọn nhánh đánh giá 4 tuần hoặc giáo viên đề xuất giữa kỳ."))
    return evidence


def refresh_transfer_checks(doc):
    upper = check_levels(doc)
    if not frappe.has_permission("Assessment Result", "read"):
        frappe.throw(_("Bạn cần quyền đọc kết quả đánh giá."), frappe.PermissionError)
    evidence = assessment_evidence(doc, upper)
    values = quote(doc, strict=True)
    doc.update(values)
    return {**values, "evidence": evidence}
