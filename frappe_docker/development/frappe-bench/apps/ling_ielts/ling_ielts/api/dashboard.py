"""Read-only presentation data for the Ling Desk dashboard.

Reuse native permissions and the app's existing record relationship checks.
No aggregate bypasses document permissions; bounded results disclose their limit.
"""
import json
from pathlib import Path

import frappe
from frappe.model import get_permitted_fields
from frappe.utils import add_days, getdate, now_datetime, today

from ling_ielts.ai.security import actor, check_record
from ling_ielts.role_access import navigation_allowed
from ling_ielts.role_ui import context

ROW_LIMIT = 200


def read_rows(doctype, fields=(), filters=None, order_by="modified desc"):
    if not frappe.has_permission(doctype, "read"):
        return {"available": False, "rows": [], "limited": False}
    permitted = set(get_permitted_fields(doctype, user=frappe.session.user))
    # Hidden dates/status fields must not be exposed indirectly through filtering.
    if not set(filters or {}).issubset(permitted | {"docstatus", "name"}):
        return {"available": False, "rows": [], "limited": False}
    selected = [field for field in fields if field in permitted]
    try:
        candidates = frappe.get_list(doctype, fields=["name", *selected], filters=filters,
                                     order_by=order_by, limit=ROW_LIMIT + 1)
    except frappe.PermissionError:
        return {"available": False, "rows": [], "limited": False}
    rows = []
    for row in candidates[:ROW_LIMIT]:
        try:
            check_record(doctype, row.name)
        except (frappe.PermissionError, frappe.DoesNotExistError):
            continue
        rows.append(dict(row))
    return {"available": True, "rows": rows, "limited": len(candidates) > ROW_LIMIT}


def navigation():
    source = Path(frappe.get_app_path("ling_ielts", "ling_ielts", "sidebar", "ling_ielts", "ling_ielts.json"))
    groups = []
    current = None
    for item in json.loads(source.read_text(encoding="utf-8"))["items"]:
        if item["type"] == "Section Break":
            current = {"label": item["label"], "items": []}
            groups.append(current)
        elif current is not None and item.get("link_type") == "DocType" and not item.get("hidden"):
            doctype = item["link_to"]
            if navigation_allowed(doctype) and frappe.has_permission(doctype, "read"):
                current["items"].append({"label": item["label"], "doctype": doctype,
                    "can_create": bool(frappe.has_permission(doctype, "create")) and not frappe.get_meta(doctype).issingle})
    return [group for group in groups if group["items"]]


@frappe.whitelist()
def get_overview(date=None):
    actor()
    try:
        selected = getdate(date or today())
    except Exception:
        frappe.throw("Ngày xem lịch không hợp lệ.", frappe.ValidationError)
    start = add_days(selected, -selected.weekday())
    end = add_days(start, 6)
    schedules = read_rows("Course Schedule", ("schedule_date", "from_time", "to_time", "course", "student_group",
        "instructor_name", "room", "custom_is_online", "custom_session_status"),
        {"schedule_date": ["between", [start, end]]}, "schedule_date asc, from_time asc")
    # A field hidden by a permission level is never reconstructed from the document.
    students = read_rows("Student")
    classes = read_rows("Student Group", filters={"disabled": 0})
    pending = []
    pending_available = False
    pending_limited = False
    for doctype, field in (("Level Transfer Request", "status"),
                           ("Instructor Reschedule Request", "status"),
                           ("Student Leave Application", "custom_leave_status")):
        data = read_rows(doctype, ("student_name", "instructor", field),
                         {field: "Chờ duyệt", "docstatus": ["<", 2]})
        pending_available |= data["available"]
        pending_limited |= data["limited"]
        pending.extend({**row, "doctype": doctype} for row in data["rows"])
    counts = {"students": {"available": students["available"], "value": len(students["rows"]), "limited": students["limited"]},
              "classes": {"available": classes["available"], "value": len(classes["rows"]), "limited": classes["limited"]},
              "pending": {"available": pending_available, "value": len(pending), "limited": pending_limited}}
    return {"date": str(selected), "today": today(), "week_start": str(start), "week_end": str(end),
            "generated_at": str(now_datetime()), "counts": counts, "schedule": schedules,
            "pending": pending[:6], "navigation": navigation(), "row_limit": ROW_LIMIT, "access": context()}
