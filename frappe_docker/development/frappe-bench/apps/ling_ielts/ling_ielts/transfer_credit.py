"""VND transfer quote: value each group's remaining instruction independently."""
from fractions import Fraction

import frappe
from ling_ielts.ling_scheduling import EXCLUDED_SESSIONS
from frappe.utils import cint, get_datetime, now_datetime

QUOTE_FIELDS = ("total_sessions", "remaining_sessions", "new_total_sessions", "new_attend_sessions",
                "old_credit", "new_cost", "transfer_delta", "additional_fee", "surplus_credit", "quote_note")


def _dong(value):
    # Round once, to the nearest dong, halves away from zero.
    n, d = abs(value.numerator), value.denominator
    return (1 if value >= 0 else -1) * ((2 * n + d) // (2 * d))


def calculate_credit(current_fee, old_total, old_remaining, new_fee, new_total, new_remaining):
    old_fee, next_fee = Fraction(str(current_fee or 0)), Fraction(str(new_fee or 0))
    if old_fee < 0 or next_fee < 0 or not (0 <= old_remaining <= old_total and old_total > 0
                                         and 0 < new_remaining <= new_total):
        frappe.throw("Học phí hoặc số buổi của hai lớp không hợp lệ.")
    credit = old_fee * old_remaining / old_total
    cost = next_fee * new_remaining / new_total
    delta = _dong(cost - credit)
    return dict(old_credit=_dong(credit), new_cost=_dong(cost), transfer_delta=delta,
                additional_fee=max(0, delta), surplus_credit=max(0, -delta))


def _sessions(group, now):
    rows = frappe.get_list("Course Schedule", filters={"student_group": group.name, "docstatus": ["<", 2]},
                           fields=["course", "schedule_date", "from_time", "custom_session_status"], limit_page_length=0)
    valid = [r for r in rows if r.custom_session_status not in EXCLUDED_SESSIONS]
    total = cint(group.custom_total_sessions)
    by_course = {}
    for row in valid:
        by_course.setdefault(getattr(row, "course", None) or "__single__", []).append(row)
    expected_total = total * max(1, len(by_course))
    if total < 1 or not by_course or any(len(c_rows) != total for c_rows in by_course.values()):
        return expected_total, 0, f"{group.name} có {len(valid)}/{expected_total} buổi hợp lệ. Hãy kiểm tra tổng buổi và lịch dạy bù."
    remaining = sum(
        r.custom_session_status != "Đã dạy" and get_datetime(f"{r.schedule_date} {r.from_time}") > now
        for r in valid
    )
    return expected_total, remaining, ""


def _resolve_fee_structure(program, company, group=None):
    """Return (fee_structure_name, total_amount) if a single submitted Fee Structure matches."""
    if not program:
        return None, None
    base = dict(docstatus=1, program=program)
    if company:
        base["company"] = company
    candidates = []
    if group and group.academic_year:
        for term in dict.fromkeys([group.academic_term, None]):
            candidates.append({**base, "academic_year": group.academic_year,
                               "academic_term": term or ["is", "not set"]})
    candidates.append({**base, "academic_year": ["is", "not set"], "academic_term": ["is", "not set"]})
    candidates.append(base)
    for filters in candidates:
        rows = frappe.get_all("Fee Structure", filters=filters,
                              fields=["name", "company", "total_amount"], distinct=True, limit_page_length=2)
        if rows:
            if len(rows) == 1 and rows[0].total_amount > 0:
                return rows[0].name, rows[0].total_amount
            return None, None
    return None, None


def _previous_fee(group, student, company):
    # The collector of the surcharge may differ from the original school.
    if not student or not group.academic_term or not any(s.student == student and s.active for s in group.students):
        return None, None
    bills = frappe.get_all("Fees", filters={
        "student": student, "program": group.program, "academic_term": group.academic_term,
        "docstatus": 1, "fee_structure": ["is", "set"],
    }, fields=["company", "fee_structure"], distinct=True, limit_page_length=2)
    if len(bills) != 1 or bills[0].company == company:
        return None, None
    bill = bills[0]
    if any(frappe.db.get_value("Company", c, "default_currency") != "VND"
           for c in (bill.company, company) if c):
        return None, None
    amount = frappe.db.get_value("Fee Structure", {
        "name": bill.fee_structure, "company": bill.company, "docstatus": 1,
        "program": group.program, "academic_year": group.academic_year,
        "academic_term": group.academic_term, "total_amount": [">", 0],
    }, "total_amount")
    return (bill.fee_structure, amount) if amount else (None, None)


def quote(doc, strict=False, autofill=False):
    values = dict.fromkeys(QUOTE_FIELDS, 0)
    errors = []
    now = now_datetime()
    company = getattr(doc, "company", None)
    student = getattr(doc, "student", None)
    for old, name, program, total_key, remaining_key in (
        (True, doc.current_student_group, doc.current_program, "total_sessions", "remaining_sessions"),
        (False, doc.new_student_group, doc.new_program, "new_total_sessions", "new_attend_sessions"),
    ):
        key = "current_fee" if old else "new_fee"
        fs_key = "current_fee_structure" if old else "new_fee_structure"
        if not name:
            errors.append("Hãy chọn lớp hiện tại." if old else "Hãy chọn lớp mới.")
            if autofill:
                fs_name, amount = _resolve_fee_structure(program, company)
                values[fs_key] = fs_name or ""
                if not getattr(doc, key, None) and amount:
                    values[key] = amount
            continue
        group = frappe.get_doc("Student Group", name)
        group.check_permission("read")
        if group.program != program or group.disabled:
            errors.append(f"{name} không khớp cấp độ hoặc đã ngừng hoạt động.")
        if old and student and not any(r.student == student and r.active for r in group.students):
            errors.append("Học viên không còn thuộc lớp hiện tại.")
        if not old and student and any(r.student == student for r in group.students):
            errors.append("Học viên đã có trong danh sách lớp mới.")
        if autofill and group.program == program and not group.disabled:
            fs_name, amount = _resolve_fee_structure(group.program, company, group=group)
            if old and not amount:
                fs_name, amount = _previous_fee(group, student, company)
            values[fs_key] = fs_name or ""
            if not getattr(doc, key, None):
                if amount:
                    values[key] = amount
                else:
                    errors.append(f"{name} chưa xác định được một biểu phí duy nhất. Hãy kiểm tra công ty và biểu phí đã duyệt.")
        elif autofill:
            values[fs_key] = ""
        total, remaining, error = _sessions(group, now)
        values[total_key], values[remaining_key] = total, remaining
        if error:
            errors.append(error)
        elif not old and not remaining:
            errors.append("Lớp mới không còn buổi nào để học.")
    current_fee = values.get("current_fee", getattr(doc, "current_fee", 0))
    new_fee = values.get("new_fee", getattr(doc, "new_fee", 0))
    if not current_fee or not new_fee:
        errors.append("Hãy nhập học phí của cả hai khóa.")
    if errors:
        values["quote_note"] = " ".join(errors)
        if strict:
            frappe.throw(values["quote_note"])
    else:
        values.update(calculate_credit(current_fee, values["total_sessions"], values["remaining_sessions"],
                                       new_fee, values["new_total_sessions"], values["new_attend_sessions"]))
        values["quote_note"] = ""
    return values
