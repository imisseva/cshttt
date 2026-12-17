"""API phục vụ Web Portal (/ling-portal) cho Học viên và Phụ huynh."""
from __future__ import annotations

import frappe
from frappe import _
from frappe.utils import cint, flt

MANAGER_ROLES = {"System Manager", "Education Manager"}


def _require_logged_in() -> str:
    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw(_("Vui lòng đăng nhập để xem cổng thông tin."), frappe.AuthenticationError)
    return user


def _is_manager(user: str) -> bool:
    if user == "Administrator":
        return True
    return bool(MANAGER_ROLES.intersection(frappe.get_roles(user)))


def _user_student_ids(user: str) -> list[str]:
    if not user or user in ("Guest", "Administrator"):
        return []
    return frappe.get_all(
        "Student",
        or_filters={"user": user, "student_email_id": user},
        pluck="name",
        limit_page_length=0,
    )


def _user_guardian_student_ids(user: str) -> list[str]:
    if not user or user in ("Guest", "Administrator"):
        return []
    esc = frappe.db.escape(user)
    rows = frappe.db.sql(
        f"""
        SELECT DISTINCT sg.parent
        FROM `tabStudent Guardian` sg
        INNER JOIN `tabGuardian` g ON g.name = sg.guardian
        WHERE sg.parenttype = 'Student'
          AND (
              LOWER(COALESCE(g.user, '')) = LOWER({esc})
              OR (COALESCE(g.user, '') = '' AND LOWER(COALESCE(g.email_address, '')) = LOWER({esc}))
          )
        """,
        as_list=True,
    )
    return [r[0] for r in rows if r and r[0]]


def _accessible_student_ids(user: str) -> list[str]:
    return sorted(set(_user_student_ids(user)) | set(_user_guardian_student_ids(user)))


def _student_group_ids_for_students(student_ids: list[str]) -> list[str]:
    if not student_ids:
        return []
    in_clause = ", ".join(frappe.db.escape(v) for v in student_ids)
    rows = frappe.db.sql(
        f"""
        SELECT DISTINCT parent
        FROM `tabStudent Group Student`
        WHERE parenttype = 'Student Group'
          AND COALESCE(active, 1) = 1
          AND student IN ({in_clause})
        """,
        as_list=True,
    )
    return [r[0] for r in rows if r and r[0]]


def _allowed_students_for_portal(user: str) -> tuple[str, list[dict]]:
    roles = set(frappe.get_roles(user))
    own_ids = _user_student_ids(user)
    ward_ids = _user_guardian_student_ids(user)
    all_ids = sorted(set(own_ids) | set(ward_ids))

    if _is_manager(user) or ("Instructor" in roles and not all_ids):
        return "Staff", []

    role = "Guardian" if ("Guardian" in roles or (ward_ids and not own_ids)) else "Student"
    if not all_ids:
        return role, []

    students = frappe.get_all(
        "Student",
        filters={"name": ["in", all_ids]},
        fields=["name", "student_name", "student_email_id", "date_of_birth"],
        order_by="student_name asc",
        limit_page_length=0,
    )
    return role, students


def _check_student_access(student: str, user: str) -> None:
    if _is_manager(user):
        return
    if student not in set(_accessible_student_ids(user)):
        frappe.throw(_("Bạn không có quyền xem dữ liệu của học viên này."), frappe.PermissionError)


def _existing_fields(doctype: str, desired: list[str]) -> list[str]:
    cols = set(frappe.db.get_table_columns(doctype) or [])
    return [f for f in desired if f in cols] if cols else desired


def _enrich_assessment_results(results: list[dict]) -> list[dict]:
    """Bổ sung ngày kiểm tra, tên bài và giáo viên chấm từ Assessment Plan."""
    plan_ids = sorted({r.get("assessment_plan") for r in results if r.get("assessment_plan")})
    plan_map = {}
    instructor_names = {}
    if plan_ids:
        plan_fields = _existing_fields(
            "Assessment Plan",
            [
                "name",
                "assessment_name",
                "schedule_date",
                "examiner",
                "examiner_name",
                "custom_ling_assessment_kind",
            ],
        )
        plans = frappe.get_all(
            "Assessment Plan",
            filters={"name": ["in", plan_ids]},
            fields=plan_fields,
            limit_page_length=0,
        )
        plan_map = {p["name"]: p for p in plans}
        missing_examiners = sorted(
            {p.get("examiner") for p in plans if p.get("examiner") and not p.get("examiner_name")}
        )
        if missing_examiners:
            instructor_names = {
                row["name"]: row.get("instructor_name") or row["name"]
                for row in frappe.get_all(
                    "Instructor",
                    filters={"name": ["in", missing_examiners]},
                    fields=["name", "instructor_name"],
                    limit_page_length=0,
                )
            }

    for row in results:
        plan = plan_map.get(row.get("assessment_plan")) or {}
        row["assessment_name"] = plan.get("assessment_name") or ""
        row["schedule_date"] = plan.get("schedule_date") or ""
        row["examiner_name"] = (
            plan.get("examiner_name") or instructor_names.get(plan.get("examiner")) or ""
        )
        row["custom_ling_assessment_kind"] = plan.get("custom_ling_assessment_kind") or ""

    results.sort(
        key=lambda r: (
            str(r.get("schedule_date") or str(r.get("modified") or "")[:10]),
            str(r.get("modified") or ""),
        ),
        reverse=True,
    )
    return results


def _attach_assessment_skill_details(results: list[dict]) -> list[dict]:
    """Đính kèm điểm chi tiết từng kỹ năng/tiêu chí cho danh sách Assessment Result."""
    result_ids = [r.get("name") for r in results if r.get("name")]
    if not result_ids:
        return results
    detail_rows = frappe.get_all(
        "Assessment Result Detail",
        filters={"parent": ["in", result_ids], "parenttype": "Assessment Result"},
        fields=["parent", "assessment_criteria", "score", "maximum_score", "idx"],
        order_by="idx asc",
        limit_page_length=0,
    )
    by_parent: dict[str, list[dict]] = {}
    for row in detail_rows:
        by_parent.setdefault(row["parent"], []).append(
            {
                "assessment_criteria": row.get("assessment_criteria") or "",
                "score": row.get("score"),
                "maximum_score": row.get("maximum_score"),
            }
        )
    for r in results:
        r["details"] = by_parent.get(r.get("name"), [])
    return results


def _enrich_transfer_requests(transfers: list[dict], fees: list[dict]) -> list[dict]:
    """Gắn trạng thái phiếu phụ thu (nếu đã lập) vào từng yêu cầu chuyển cấp."""
    fee_map = {f.get("name"): f for f in fees if f.get("name")}
    missing_fee_ids = sorted(
        {t.get("fees_doc") for t in transfers if t.get("fees_doc") and t.get("fees_doc") not in fee_map}
    )
    if missing_fee_ids:
        for row in frappe.get_all(
            "Fees",
            filters={"name": ["in", missing_fee_ids], "docstatus": 1},
            fields=["name", "grand_total", "outstanding_amount"],
            limit_page_length=0,
        ):
            fee_map[row["name"]] = row

    for row in transfers:
        fee = fee_map.get(row.get("fees_doc"))
        if fee:
            outstanding = flt(fee.get("outstanding_amount"))
            row["fee_outstanding"] = outstanding
            row["fee_paid"] = outstanding <= 0
        else:
            row["fee_outstanding"] = 0.0
            row["fee_paid"] = False
    return transfers


@frappe.whitelist()
def get_portal_bootstrap() -> dict:
    """Thông tin khởi tạo Portal: vai trò người dùng và danh sách học viên được phép xem."""
    user = _require_logged_in()
    role, students = _allowed_students_for_portal(user)
    return {
        "user": user,
        "role": role,
        "students": students,
    }


@frappe.whitelist()
def get_student_dashboard(student: str) -> dict:
    """Trả về toàn bộ lịch học, điểm danh, điểm IELTS, học phí và đơn xin nghỉ của học viên."""
    user = _require_logged_in()
    _check_student_access(student, user)

    student_info = frappe.db.get_value(
        "Student",
        student,
        ["name", "student_name", "student_email_id", "date_of_birth"],
        as_dict=True,
    )
    if not student_info:
        frappe.throw(_("Không tìm thấy hồ sơ học viên {0}.").format(student))

    group_ids = _student_group_ids_for_students([student])
    schedules = []
    if group_ids:
        schedule_fields = _existing_fields(
            "Course Schedule",
            [
                "name",
                "student_group",
                "program",
                "course",
                "instructor_name",
                "schedule_date",
                "from_time",
                "to_time",
                "room",
                "custom_is_online",
                "custom_online_meeting_link",
                "custom_session_status",
            ],
        )
        schedules = frappe.get_all(
            "Course Schedule",
            filters={"student_group": ["in", group_ids], "docstatus": ["<", 2]},
            fields=schedule_fields,
            order_by="schedule_date asc, from_time asc",
            limit_page_length=100,
        )

    attendance = frappe.get_all(
        "Student Attendance",
        filters={"student": student, "docstatus": 1},
        fields=["name", "date", "student_group", "course_schedule", "status"],
        order_by="date desc",
        limit_page_length=100,
    )

    results = _attach_assessment_skill_details(
        _enrich_assessment_results(
            frappe.get_all(
                "Assessment Result",
                filters={"student": student, "docstatus": 1},
                fields=[
                    "name",
                    "assessment_plan",
                    "course",
                    "student_group",
                    "total_score",
                    "maximum_score",
                    "grade",
                    "modified",
                ],
                order_by="modified desc",
                limit_page_length=50,
            )
        )
    )

    fees = frappe.get_all(
        "Fees",
        filters={"student": student, "docstatus": 1},
        fields=["name", "posting_date", "due_date", "program", "grand_total", "outstanding_amount"],
        order_by="posting_date desc",
        limit_page_length=50,
    )
    for row in fees:
        row["paid_amount"] = flt(row.get("grand_total")) - flt(row.get("outstanding_amount"))

    leave_fields = _existing_fields(
        "Student Leave Application",
        ["name", "course_schedule", "student_group", "from_date", "reason", "custom_leave_status", "docstatus"],
    )
    leaves = frappe.get_all(
        "Student Leave Application",
        filters={"student": student, "docstatus": ["<", 2]},
        fields=leave_fields,
        order_by="creation desc",
        limit_page_length=50,
    )

    transfers = _enrich_transfer_requests(
        frappe.get_all(
            "Level Transfer Request",
            filters={"student": student, "docstatus": ["<", 2]},
            fields=[
                "name",
                "current_program",
                "new_program",
                "additional_fee",
                "quote_note",
                "fees_doc",
                "status",
                "docstatus",
                "rejection_reason",
            ],
            order_by="creation desc",
            limit_page_length=20,
        ),
        fees,
    )

    assessments = []
    if group_ids:
        assessment_fields = _existing_fields(
            "Assessment Plan",
            [
                "name",
                "assessment_name",
                "course",
                "student_group",
                "schedule_date",
                "from_time",
                "to_time",
                "room",
                "examiner_name",
                "custom_ling_assessment_kind",
                "custom_description",
            ],
        )
        assessments = frappe.get_all(
            "Assessment Plan",
            filters={"student_group": ["in", group_ids], "docstatus": 1},
            fields=assessment_fields,
            order_by="schedule_date asc, from_time asc",
            limit_page_length=100,
        )

    return {
        "student": student_info,
        "student_groups": group_ids,
        "schedules": schedules,
        "assessments": assessments,
        "attendance": attendance,
        "results": results,
        "fees": fees,
        "leaves": leaves,
        "transfers": transfers,
        "can_respond_transfer": bool(frappe.has_permission("Level Transfer Request", "write")),
    }


@frappe.whitelist()
def submit_student_leave(student: str, course_schedule: str, reason: str) -> dict:
    """Tạo đơn xin nghỉ cho 1 buổi học từ Portal."""
    user = _require_logged_in()
    _check_student_access(student, user)
    if not reason or not reason.strip():
        frappe.throw(_("Vui lòng nhập lý do xin nghỉ."))

    cs = frappe.db.get_value(
        "Course Schedule",
        course_schedule,
        ["name", "student_group", "schedule_date"],
        as_dict=True,
    )
    if not cs:
        frappe.throw(_("Buổi học không tồn tại."))
    if cs.student_group not in set(_student_group_ids_for_students([student])):
        frappe.throw(_("Buổi học không thuộc lớp đang theo học của học viên."), frappe.PermissionError)

    doc = frappe.get_doc(
        {
            "doctype": "Student Leave Application",
            "student": student,
            "attendance_based_on": "Course Schedule",
            "course_schedule": cs.name,
            "student_group": cs.student_group,
            "from_date": cs.schedule_date,
            "to_date": cs.schedule_date,
            "reason": reason.strip(),
            "custom_leave_status": "Chờ duyệt",
        }
    )
    doc.insert()
    return {
        "name": doc.name,
        "custom_leave_status": getattr(doc, "custom_leave_status", "Chờ duyệt"),
    }


@frappe.whitelist()
def respond_transfer_request(name: str, decision: str, reason: str = "") -> dict:
    """Học viên xác nhận đồng ý hoặc từ chối đề xuất chuyển cấp từ Portal."""
    user = _require_logged_in()
    if decision not in ("agree", "reject"):
        frappe.throw(_("Lựa chọn phản hồi không hợp lệ."))

    doc = frappe.get_doc("Level Transfer Request", name)
    _check_student_access(doc.student, user)
    doc.check_permission("write")

    if doc.docstatus != 0 or doc.status != "Chờ duyệt":
        frappe.throw(_("Chỉ có thể phản hồi yêu cầu đang chờ duyệt."))

    if decision == "agree":
        doc.status = "Học viên đồng ý"
    else:
        clean_reason = (reason or "").strip()
        if not clean_reason:
            frappe.throw(_("Vui lòng nhập lý do từ chối."))
        doc.status = "Học viên từ chối"
        doc.rejection_reason = clean_reason

    doc.save()
    return {"name": doc.name, "status": doc.status}


@frappe.whitelist()
def get_portal_notifications(limit: int = 30) -> dict:
    """Lấy danh sách Notification Log của tài khoản đang đăng nhập."""
    user = _require_logged_in()
    page_limit = min(max(cint(limit) or 30, 1), 100)
    rows = frappe.get_all(
        "Notification Log",
        filters={"for_user": user},
        fields=[
            "name",
            "subject",
            "title",
            "description",
            "email_content",
            "type",
            "read",
            "document_type",
            "document_name",
            "from_user",
            "creation",
        ],
        order_by="creation desc",
        limit_page_length=page_limit,
    )
    unread_count = frappe.db.count("Notification Log", {"for_user": user, "read": 0})
    return {
        "notifications": rows,
        "unread_count": cint(unread_count),
    }


@frappe.whitelist()
def mark_notification_read(name: str) -> dict:
    """Đánh dấu 1 thông báo của chính người dùng hiện tại là đã đọc."""
    user = _require_logged_in()
    owner = frappe.db.get_value("Notification Log", name, "for_user")
    if not owner:
        frappe.throw(_("Không tìm thấy thông báo."))
    if owner != user:
        frappe.throw(_("Bạn không có quyền cập nhật thông báo này."), frappe.PermissionError)
    frappe.db.set_value("Notification Log", name, "read", 1, update_modified=False)
    unread_count = frappe.db.count("Notification Log", {"for_user": user, "read": 0})
    return {"ok": True, "unread_count": cint(unread_count)}


@frappe.whitelist()
def mark_all_notifications_read() -> dict:
    """Đánh dấu toàn bộ thông báo của người dùng hiện tại là đã đọc."""
    user = _require_logged_in()
    frappe.db.set_value(
        "Notification Log",
        {"for_user": user, "read": 0},
        "read",
        1,
        update_modified=False,
    )
    return {"ok": True, "unread_count": 0}
