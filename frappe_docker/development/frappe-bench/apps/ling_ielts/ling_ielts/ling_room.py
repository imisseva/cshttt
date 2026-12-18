"""Room type filter and save validation for the Ling IELTS room allocation flow.

Luồng 3 - Phân bổ phòng học:
  - room_query: lọc danh sách phòng theo loại yêu cầu của môn học (BR-ROOM-02).
  - validate_course_schedule_room: chặn lưu khi phòng không đúng loại yêu cầu.
Quy tắc chặn trùng phòng (BR-ROOM-01) đã có sẵn trong CourseSchedule.validate_overlap().
"""
from frappe import _
import frappe
from frappe.utils import cint, today


def _active_student_count(student_group, group_doc=None):
    if group_doc is not None:
        return sum(
            1
            for row in (group_doc.get("students") or [])
            if getattr(row, "student", None) and (getattr(row, "active", None) is None or cint(row.active))
        )
    return cint(
        frappe.db.sql(
            """SELECT COUNT(*) FROM `tabStudent Group Student`
               WHERE parenttype = 'Student Group' AND parent = %s AND COALESCE(active, 1) = 1""",
            (student_group,),
        )[0][0]
    )


def validate_room_capacity(room, student_group=None, *, group_doc=None):
    """Chặn xếp lớp hoặc buổi học vào phòng có sức chứa nhỏ hơn sĩ số đang học."""
    if not room or (not student_group and group_doc is None):
        return
    capacity = cint(frappe.db.get_value("Room", room, "seating_capacity"))
    if capacity <= 0:
        return
    student_count = _active_student_count(student_group, group_doc=group_doc)
    if student_count > capacity:
        group_name = getattr(group_doc, "name", None) or student_group
        frappe.throw(
            _("Phòng {0} chỉ có sức chứa {1} chỗ nhưng lớp {2} hiện có {3} học viên.").format(
                room, capacity, group_name, student_count
            )
        )


def get_required_room_type(course):
    """Trả về loại phòng mà môn học yêu cầu, hoặc None khi chưa thiết lập."""
    if not course:
        return None
    return frappe.db.get_value("Course", course, "custom_required_room_type") or None


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def room_query(doctype, txt, searchfield, start, page_len, filters):
    """Tìm kiếm phòng học, giới hạn theo loại phòng mà Course yêu cầu."""
    if doctype != "Room":
        frappe.throw(_("Loại dữ liệu tìm kiếm không hợp lệ."))
    if not (
        frappe.has_permission("Course Schedule", "create")
        or frappe.has_permission("Course Schedule", "write")
    ):
        frappe.throw(_("Bạn chưa có quyền xếp lịch."), frappe.PermissionError)

    filters = frappe.parse_json(filters) or {}
    required = get_required_room_type(filters.get("course"))

    conditions = {}
    if required:
        conditions["custom_room_type"] = required

    rooms = frappe.get_list(
        "Room",
        filters=conditions,
        or_filters={
            "name": ["like", f"%{txt}%"],
            "room_name": ["like", f"%{txt}%"],
        },
        fields=["name", "room_name"],
        order_by="room_name asc, name asc",
        limit_page_length=0,
    )

    offset = max(0, cint(start))
    page_size = min(100, max(1, cint(page_len) or 20))
    return [[room.name, room.room_name] for room in rooms][offset : offset + page_size]


def validate_course_schedule_room(doc, method=None):
    """BR-ROOM-02 & sức chứa phòng: đúng loại yêu cầu và không vượt seating_capacity."""
    if cint(getattr(doc, "custom_is_online", 0)):
        return

    room = getattr(doc, "room", None)
    validate_room_capacity(room, getattr(doc, "student_group", None))

    if not doc.course or not room:
        return

    required = get_required_room_type(doc.course)
    if not required:
        return

    actual = frappe.db.get_value("Room", room, "custom_room_type")
    if actual != required:
        frappe.throw(
            _("Phòng {0} có loại '{1}' nhưng buổi học yêu cầu loại '{2}' (BR-ROOM-02). Hãy chọn phòng đúng loại.").format(
                room, actual or _("Chưa phân loại"), required
            )
        )


def validate_student_group_room_capacity(doc, method=None):
    """Chặn thêm học viên hoặc gắn phòng có sức chứa nhỏ hơn sĩ số lớp."""
    rooms = {
        r
        for r in [
            doc.get("custom_default_room"),
            *(getattr(row, "room", None) for row in (doc.get("custom_weekly_schedule") or [])),
        ]
        if r
    }
    if not doc.is_new() and doc.name:
        booked = frappe.get_all(
            "Course Schedule",
            filters={
                "student_group": doc.name,
                "docstatus": ["<", 2],
                "custom_is_online": 0,
                "custom_session_status": ["not in", ["Đã hủy", "Hủy", "Nghỉ - chờ bù"]],
                "schedule_date": [">=", today()],
                "room": ["is", "set"],
            },
            pluck="room",
            distinct=True,
        )
        rooms.update(r for r in booked if r)
    for room in sorted(rooms):
        validate_room_capacity(room, doc.name, group_doc=doc)
