# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and contributors
# For license information, please see license.txt

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt


SKILL_FIELDS = ("listening", "reading", "writing", "speaking")

BAND_PROGRAM_TOKENS = (
    (3.0, 3.5, ("3.0", "3.5")),
    (4.0, 4.5, ("4.0", "4.5")),
    (5.0, 5.5, ("5.0", "5.5")),
    (6.0, 6.5, ("6.0", "6.5")),
    (7.0, 8.0, ("7.0", "8.0")),
)


def _find_matching_program(band, programs):
    """Match an IELTS band to a Program using exact tokens first, then band bounds."""
    target_bracket = None
    for low, high, tokens in BAND_PROGRAM_TOKENS:
        if low <= band <= high:
            target_bracket = (low, high, tokens)
            break
    if not target_bracket:
        return None

    target_low, target_high, target_tokens = target_bracket
    non_demo = [p for p in programs if "[demo]" not in (p.name or "").casefold()]
    preferred = [p for p in non_demo if "test program" not in (p.name or "").casefold()]
    pool = preferred or non_demo

    for p in pool:
        label = f"{p.name or ''} {p.program_name or ''}"
        if all(token in label for token in target_tokens):
            return p.name

    # Fallback for single-bound names (e.g. "IELTS 7.0") or wider ranges (e.g. "IELTS 3.0-4.0").
    range_candidates = []
    for p in pool:
        label = p.program_name or p.name or ""
        pair = re.search(r"(\d+(?:\.\d+)?)\s*[-–—]\s*(\d+(?:\.\d+)?)", label)
        upper = flt(p.custom_ielts_upper_band)
        if pair:
            low_p, high_p = map(float, pair.groups())
            eff_upper = upper or high_p
            if low_p == target_low or (low_p <= band <= eff_upper and eff_upper <= target_high + 0.5):
                range_candidates.append((0 if low_p == target_low else 1, eff_upper, p.name))
        elif target_tokens[0] in label and (not upper or band <= upper):
            range_candidates.append((1, upper or target_high, p.name))

    if range_candidates:
        return min(range_candidates)[2]
    return None


def _get_suggested_program_internal(overall_band):
    programs = frappe.get_all(
        "Program",
        fields=["name", "program_name", "custom_ielts_upper_band"],
        order_by="name asc",
    )
    return _find_matching_program(flt(overall_band), programs)


@frappe.whitelist()
def get_suggested_program(overall_band):
    """Tìm Program tương ứng với overall_band theo bảng cấp độ Ling IELTS."""
    if frappe.session.user != "Administrator":
        frappe.has_permission("Program", "read", throw=True)
    return _get_suggested_program_internal(overall_band)


def _latest_placement_for_student(student):
    if not student or not frappe.has_permission("IELTS Placement Test", "read"):
        return None
    rows = frappe.get_list(
        "IELTS Placement Test",
        filters={"student": student, "suggested_program": ["is", "set"]},
        fields=["name", "test_date", "overall_band", "suggested_program"],
        order_by="test_date desc, modified desc",
        limit_page_length=1,
    )
    if not rows:
        return None
    program = rows[0].suggested_program
    if not program or not frappe.db.exists("Program", program) or not frappe.has_permission("Program", "read", doc=program):
        return None
    return rows[0]


@frappe.whitelist()
def get_student_placement_defaults(student=None):
    """Trả cấp độ đề xuất từ bài test đầu vào mới nhất và ghi danh gần nhất của học viên."""
    if not student:
        return {}
    frappe.has_permission("Student", "read", doc=student, throw=True)

    placement = _latest_placement_for_student(student)
    enrollment = None
    if frappe.has_permission("Program Enrollment", "read"):
        filters = {"student": student, "docstatus": 1}
        enrs = frappe.get_list(
            "Program Enrollment",
            filters=filters,
            fields=["name", "program", "academic_year", "academic_term"],
            order_by="enrollment_date desc, creation desc",
            limit_page_length=1,
        )
        if enrs:
            enrollment = enrs[0]

    return {
        "placement_test": placement.name if placement else "",
        "test_date": str(placement.test_date) if placement and placement.test_date else "",
        "overall_band": flt(placement.overall_band) if placement else 0,
        "suggested_program": placement.suggested_program if placement else "",
        "program_enrollment": enrollment.name if enrollment else "",
        "enrolled_program": enrollment.program if enrollment else "",
        "academic_year": enrollment.academic_year if enrollment else "",
        "academic_term": enrollment.academic_term if enrollment else "",
    }


def autofill_program_enrollment_from_placement(doc, method=None):
    """Tự điền Program trên Program Enrollment từ kết quả test đầu vào nếu chưa chọn."""
    if not doc.is_new() or not doc.student or doc.program:
        return
    placement = _latest_placement_for_student(doc.student)
    if placement and placement.suggested_program:
        doc.program = placement.suggested_program


@frappe.whitelist()
def get_placement_enrollment_status(placement_test):
    """Lấy trạng thái ghi danh, học phí và các lớp phù hợp với cấp độ đề xuất sau test đầu vào."""
    doc = frappe.get_doc("IELTS Placement Test", placement_test)
    doc.check_permission("read")

    program = doc.suggested_program or ""
    student = doc.student or ""
    if not program:
        return {"program": "", "student": student, "program_enrollment": None, "fees": None, "student_groups": []}

    from ling_ielts.enrollment_fees import academic_defaults

    defaults = academic_defaults() if frappe.has_permission("Program Enrollment", "create") else {}
    enrollment = None
    if student and frappe.has_permission("Program Enrollment", "read"):
        enrs = frappe.get_list(
            "Program Enrollment",
            filters={"student": student, "program": program, "docstatus": ["<", 2]},
            fields=["name", "docstatus", "academic_year", "academic_term"],
            order_by="docstatus desc, enrollment_date desc, creation desc",
            limit_page_length=1,
        )
        enrollment = enrs[0] if enrs else None

    fee = None
    if student and frappe.has_permission("Fees", "read"):
        fees = frappe.get_list(
            "Fees",
            filters={"student": student, "program": program, "docstatus": ["<", 2],
                     **({"program_enrollment": enrollment.name} if enrollment else {})},
            fields=["name", "docstatus", "outstanding_amount", "program_enrollment"],
            order_by="docstatus desc, outstanding_amount asc, creation desc",
            limit_page_length=1,
        )
        if fees:
            row = fees[0]
            fee = {
                "name": row.name,
                "docstatus": row.docstatus,
                "outstanding_amount": flt(row.outstanding_amount),
                "fully_paid": row.docstatus == 1 and flt(row.outstanding_amount) <= 0,
            }

    student_groups = []
    if frappe.has_permission("Student Group", "read"):
        groups = frappe.get_list(
            "Student Group",
            filters={"program": program, "disabled": 0},
            fields=["name", "academic_year", "academic_term", "max_strength"],
            order_by="modified desc",
            limit_page_length=50,
        )
        group_names = [g.name for g in groups]
        counts = {}
        joined = set()
        if group_names:
            for row in frappe.get_all(
                "Student Group Student",
                filters={"parenttype": "Student Group", "parent": ["in", group_names]},
                fields=["parent", "student"],
            ):
                counts[row.parent] = counts.get(row.parent, 0) + 1
                if student and row.student == student:
                    joined.add(row.parent)
        for g in groups:
            student_groups.append(
                {
                    "name": g.name,
                    "academic_year": g.academic_year,
                    "academic_term": g.academic_term,
                    "max_strength": g.max_strength or 0,
                    "student_count": counts.get(g.name, 0),
                    "already_joined": g.name in joined,
                }
            )

    return {
        "program": program,
        "student": student,
        "academic_defaults": defaults,
        "program_enrollment": enrollment,
        "fees": fee,
        "student_groups": student_groups,
    }


@frappe.whitelist(methods=["POST"])
def assign_student_to_group(placement_test, student_group):
    """Xếp học viên từ bài test đầu vào vào lớp học đúng cấp độ đề xuất."""
    test = frappe.get_doc("IELTS Placement Test", placement_test)
    test.check_permission("read")
    if not test.student:
        frappe.throw(_("Vui lòng gắn Học viên trên bài kiểm tra đầu vào trước khi xếp lớp."))
    if not test.suggested_program:
        frappe.throw(_("Bài kiểm tra đầu vào chưa có Cấp độ đề xuất."))

    group = frappe.get_doc("Student Group", student_group)
    group.check_permission("write")
    if group.disabled:
        frappe.throw(_("Lớp học {0} đã ngừng hoạt động.").format(group.name))
    if group.program != test.suggested_program:
        frappe.throw(
            _("Lớp học {0} đang thuộc cấp độ {1}, không khớp với cấp độ đề xuất {2}.").format(
                group.name, group.program or _("(trống)"), test.suggested_program
            )
        )

    if any(row.student == test.student for row in (group.students or [])):
        return {"already_joined": True, "student_group": group.name}

    if group.group_based_on != "Activity":
        enrolled = frappe.db.exists(
            "Program Enrollment",
            {"student": test.student, "program": group.program, "docstatus": 1},
        )
        if not enrolled:
            frappe.throw(
                _("Học viên chưa có Ghi danh khóa học (Program Enrollment) đã xác nhận cho cấp độ {0}.").format(
                    group.program
                )
            )

    group.append(
        "students",
        {
            "student": test.student,
            "student_name": frappe.db.get_value("Student", test.student, "student_name"),
            "active": 1,
        },
    )
    group.save()
    return {"already_joined": False, "student_group": group.name}


def calculate_ielts_overall_band(listening, reading, writing, speaking):
    """BR-STU-03: Trung bình cộng 4 kỹ năng, làm tròn nửa-lên tới 0.5 gần nhất theo chuẩn IELTS."""
    total = (
        Decimal(str(flt(listening)))
        + Decimal(str(flt(reading)))
        + Decimal(str(flt(writing)))
        + Decimal(str(flt(speaking)))
    )
    average = total / Decimal("4")
    rounded_half = (average * Decimal("2")).quantize(Decimal("1"), rounding=ROUND_HALF_UP) / Decimal("2")
    return float(rounded_half)


class IELTSPlacementTest(Document):
    def before_validate(self):
        if self.student and not self.candidate_name:
            student_name = frappe.db.get_value("Student", self.student, "student_name")
            if student_name:
                self.candidate_name = student_name

    def validate(self):
        # AC-02.2: Đủ 4 kỹ năng và mỗi điểm phải nằm trong thang 0–9
        for field in SKILL_FIELDS:
            raw = getattr(self, field, None)
            if raw is None or raw == "":
                frappe.throw(_("Vui lòng nhập đầy đủ điểm {0} (AC-02.2).").format(field.title()))
            try:
                score = Decimal(str(raw).strip())
            except InvalidOperation:
                frappe.throw(_("Điểm {0} phải là số từ 0 đến 9.").format(field.title()))
            if not score.is_finite() or score < 0 or score > 9:
                frappe.throw(
                    _("Điểm {0} ({1}) phải nằm trong thang 0–9 (AC-02.2).").format(field.title(), score)
                )

        # BR-STU-03: Tự tính overall_band làm tròn 0.5
        self.overall_band = calculate_ielts_overall_band(
            self.listening,
            self.reading,
            self.writing,
            self.speaking,
        )

        # BR-STU-05: Chỉ tiếp nhận học viên có band tổng từ 3.0 đến 8.0
        if self.overall_band < 3.0 or self.overall_band > 8.0:
            frappe.throw(
                _("Band tổng ({0}) nằm ngoài phạm vi tiếp nhận 3.0–8.0 của trung tâm (BR-STU-05).").format(
                    self.overall_band
                )
            )

        # Tự động gợi ý Program nếu chưa chọn hoặc điểm kỹ năng thay đổi
        score_changed = self.is_new() or any(self.has_value_changed(f) for f in SKILL_FIELDS)
        if not self.suggested_program or score_changed:
            matched_program = _get_suggested_program_internal(self.overall_band)
            self.suggested_program = matched_program
