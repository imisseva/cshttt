"""Student-owned plans. AI produces reviewable proposals, never performs silent writes."""
from contextlib import contextmanager
from contextvars import ContextVar

import frappe
from frappe.model.document import Document
from frappe.utils import getdate

from ling_ielts.resources.operations import actor
from ling_ielts.resources.sharing import manager, resource_readable, students_for_user, teacher_groups

_origin = ContextVar("ling_plan_origin", default=None)


def own_student():
    user = actor()
    if "Student" not in frappe.get_roles(user):
        frappe.throw("Chỉ tài khoản học viên được tạo kế hoạch cá nhân.", frappe.PermissionError)
    names = frappe.get_all("Student", filters={"enabled": 1, "user": user}, pluck="name")
    if len(names) != 1:
        frappe.throw("Tài khoản cần liên kết chính xác một học viên đang hoạt động.", frappe.PermissionError)
    frappe.get_doc("Student", names[0]).check_permission("read")
    return names[0]


def visible_students(user):
    result = students_for_user(user)
    if "Instructor" in frappe.get_roles(user):
        groups = teacher_groups(user)
        if groups:
            result.update(frappe.get_all("Student Group Student", filters={"parenttype": "Student Group",
                "parent": ["in", list(groups)], "active": 1}, pluck="student"))
    return result


def can_write(plan):
    return plan.owner == frappe.session.user and plan.student == own_student()


def assert_write(plan):
    if not can_write(plan):
        frappe.throw("Bạn chỉ được sửa kế hoạch của chính mình.", frappe.PermissionError)


def check_resource(name):
    if not isinstance(name, str):
        frappe.throw("Tham chiếu tài liệu không hợp lệ.")
    doc = frappe.get_doc("Learning Resource", name)
    doc.check_permission("read")
    if doc.status != "Published" or not resource_readable(doc):
        frappe.throw("Tài liệu đã bị thu hồi hoặc chưa Published.", frappe.PermissionError)
    return doc


class PlanDocument(Document):
    def before_insert(self):
        self.student = own_student()
        self.owner = frappe.session.user
        self.created_by_type = "AI" if _origin.get() else "Student"
        self.generation_model = _origin.get()[0] if _origin.get() else None
        self.proposal_token = _origin.get()[1] if _origin.get() else None

    def validate(self):
        assert_write(self)
        previous = self.get_doc_before_save()
        if previous and any(self.get(k) != previous.get(k) for k in ("student", "owner", "created_by_type", "generation_model", "proposal_token")):
            frappe.throw("Không được đổi danh tính hoặc nguồn tạo kế hoạch.", frappe.PermissionError)
        self.title = (self.title or "").strip()
        if not self.title or getdate(self.start_date) > getdate(self.end_date):
            frappe.throw("Tiêu đề hoặc khoảng ngày kế hoạch không hợp lệ.")
        for field in ("current_level", "target_level"):
            if self.get(field):
                frappe.get_doc("Program", self.get(field)).check_permission("read")
        items = frappe.get_all("Learning Plan Item", filters={"learning_plan": self.name}, fields=["planned_date", "status"]) if not self.is_new() else []
        if any(not getdate(self.start_date) <= getdate(r.planned_date) <= getdate(self.end_date) for r in items):
            frappe.throw("Có bước học nằm ngoài khoảng ngày kế hoạch.")
        if self.status in ("Active", "Completed") and not items:
            frappe.throw("Kế hoạch cần ít nhất một bước học trước khi Active/Completed.")
        if self.status == "Completed" and any(r.status != "Completed" for r in items):
            frappe.throw("Chỉ hoàn thành kế hoạch khi tất cả bước học đã Completed.")

    def on_trash(self):
        assert_write(self)
        for name in frappe.get_all("Learning Plan Item", filters={"learning_plan": self.name}, pluck="name"):
            frappe.delete_doc("Learning Plan Item", name)


class PlanItemDocument(Document):
    def validate(self):
        plan = frappe.get_doc("Learning Plan", self.learning_plan, for_update=True)
        assert_write(plan)
        self.owner = plan.owner
        previous = self.get_doc_before_save()
        if previous and previous.learning_plan != self.learning_plan:
            frappe.throw("Không chuyển bước học sang kế hoạch khác.", frappe.PermissionError)
        if not self.title or self.sequence < 1 or not getdate(plan.start_date) <= getdate(self.planned_date) <= getdate(plan.end_date):
            frappe.throw("Thứ tự, tiêu đề hoặc ngày của bước học không hợp lệ.")
        if frappe.db.exists(self.doctype, {"learning_plan": plan.name, "sequence": self.sequence, "name": ["!=", self.name or ""]}):
            frappe.throw("Thứ tự bước học bị trùng.")
        resources = [r.resource for r in self.resources]
        if len(set(resources)) != len(resources):
            frappe.throw("Tài liệu bị trùng trong bước học.")
        for name in resources:
            check_resource(name)

    def on_trash(self):
        assert_write(frappe.get_doc("Learning Plan", self.learning_plan, for_update=True))


def has_permission(doc, user=None, ptype=None, **kwargs):
    user = user or frappe.session.user
    if not doc or user == "Guest":
        return False
    if doc.is_new():
        return "Student" in frappe.get_roles(user)
    plan = doc if doc.doctype == "Learning Plan" else frappe.get_doc("Learning Plan", doc.learning_plan)
    if ptype in {"read", "select", "print"}:
        return manager(user) or plan.student in visible_students(user)
    return user == plan.owner and "Student" in frappe.get_roles(user) and plan.student in students_for_user(user)


def query_conditions(user=None, doctype=None):
    user = user or frappe.session.user
    if manager(user):
        return ""
    students = visible_students(user)
    if not students:
        return "1=0"
    plan = frappe.qb.DocType("Learning Plan")
    criterion = plan.student.isin(list(students))
    if doctype == "Learning Plan Item":
        item = frappe.qb.DocType(doctype)
        criterion = item.learning_plan.isin(frappe.qb.from_(plan).select(plan.name).where(criterion))
    return criterion.get_sql(quote_char="`")


def reject_share(doc, method=None):
    if doc.share_doctype in {"Learning Plan", "Learning Plan Item"} and (doc.read or doc.write or doc.share or doc.submit):
        frappe.throw("Kế hoạch cá nhân dùng quan hệ học viên/phụ huynh/giáo viên, không cấp DocShare riêng.", frappe.PermissionError)


def validate_payload(payload, proposal=False):
    payload = frappe.parse_json(payload) if isinstance(payload, str) else payload
    allowed = {"title", "description", "current_level", "target_level", "start_date", "end_date", "status", "items"}
    if not isinstance(payload, dict) or set(payload) - allowed:
        frappe.throw("Payload kế hoạch không hợp lệ.")
    if proposal and payload.get("status", "Draft") != "Draft":
        frappe.throw("Đề xuất AI phải là Draft, chưa Active hoặc Completed.")
    if not isinstance(payload.get("title"), str) or not payload["title"].strip() or len(payload["title"]) > 140:
        frappe.throw("Tiêu đề kế hoạch không hợp lệ.")
    for field in ("description", "current_level", "target_level"):
        if field in payload and not isinstance(payload[field], str):
            frappe.throw("Trường kế hoạch không hợp lệ.")
    if not payload.get("start_date") or not payload.get("end_date") or getdate(payload["start_date"]) > getdate(payload["end_date"]):
        frappe.throw("Khoảng ngày kế hoạch không hợp lệ.")
    for field in ("current_level", "target_level"):
        if payload.get(field) and not frappe.db.exists("Program", payload[field]):
            frappe.throw("Cấp độ kế hoạch không tồn tại.")
    items = payload.get("items")
    if not isinstance(items, list) or not 1 <= len(items) <= 50:
        frappe.throw("Kế hoạch cần từ 1 đến 50 bước học.")
    for item in items:
        if not isinstance(item, dict) or set(item) - {"title", "description", "planned_date", "status", "notes", "resources"}:
            frappe.throw("Bước học không hợp lệ.")
        if not isinstance(item.get("title"), str) or not item["title"].strip() or len(item["title"]) > 140:
            frappe.throw("Tên bước học không hợp lệ.")
        if not item.get("planned_date") or not getdate(payload["start_date"]) <= getdate(item["planned_date"]) <= getdate(payload["end_date"]):
            frappe.throw("Ngày bước học ngoài khoảng kế hoạch.")
        if proposal and item.get("status", "Not Started") != "Not Started":
            frappe.throw("AI không được đánh dấu hoạt động đã hoàn thành.")
        for field in ("description", "notes"):
            if field in item and not isinstance(item[field], str):
                frappe.throw("Nội dung bước học không hợp lệ.")
        refs = item.get("resources", [])
        if not isinstance(refs, list) or len(refs) > 20 or any(not isinstance(r, str) for r in refs) or len(set(refs)) != len(refs):
            frappe.throw("Danh sách tài liệu bước học không hợp lệ.")
        for name in refs:
            check_resource(name)
    return payload


def save(payload, name=None, model=None, proposal_token=None):
    own_student()
    data = validate_payload(payload)
    token = _origin.set((model, proposal_token) if model else None)
    try:
        if name:
            plan = frappe.get_doc("Learning Plan", name, for_update=True)
            plan.check_permission("write"); assert_write(plan)
            plan.status = "Draft"; plan.save()
            for item in frappe.get_all("Learning Plan Item", filters={"learning_plan": name}, pluck="name"):
                frappe.delete_doc("Learning Plan Item", item)
        else:
            plan = frappe.new_doc("Learning Plan")
        for key in ("title", "description", "current_level", "target_level", "start_date", "end_date"):
            plan.set(key, data.get(key))
        plan.status = "Draft"
        plan.save()
        for sequence, item in enumerate(data["items"], 1):
            frappe.get_doc({"doctype": "Learning Plan Item", "learning_plan": plan.name, "sequence": sequence,
                **{k: v for k, v in item.items() if k != "resources"},
                "resources": [{"resource": r} for r in item.get("resources", [])]}).insert()
        plan.status = data.get("status", "Draft")
        plan.save()
        return {"name": plan.name, "student": plan.student, "status": plan.status}
    finally:
        _origin.reset(token)
