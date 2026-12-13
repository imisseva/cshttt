import frappe

from ling_ielts.learning_plans import service
from ling_ielts.resources.operations import actor


@frappe.whitelist()
def list_plans():
    actor()
    plans = frappe.get_list(
        "Learning Plan",
        fields=["name", "title", "student", "status", "current_level", "target_level", "start_date", "end_date", "created_by_type"],
        order_by="modified desc",
        limit=100,
    )
    if not plans:
        return {"plans": []}
    plan_names = [p.name for p in plans]
    counts = {name: {"total": 0, "completed": 0} for name in plan_names}
    for row in frappe.get_list(
        "Learning Plan Item",
        filters={"learning_plan": ["in", plan_names]},
        fields=["learning_plan", "status"],
        limit=0,
    ):
        bucket = counts.get(row.learning_plan)
        if not bucket:
            continue
        bucket["total"] += 1
        if row.status == "Completed":
            bucket["completed"] += 1
    students = {p.student for p in plans if p.student}
    student_names = {
        s.name: s.student_name
        for s in frappe.get_all("Student", filters={"name": ["in", list(students)]}, fields=["name", "student_name"])
    } if students else {}
    for p in plans:
        bucket = counts.get(p.name, {"total": 0, "completed": 0})
        p["total_steps"] = bucket["total"]
        p["completed_steps"] = bucket["completed"]
        p["student_name"] = student_names.get(p.student) or p.student
    return {"plans": plans}


@frappe.whitelist()
def get_plan(name):
    actor()
    if not isinstance(name, str):
        frappe.throw("Kế hoạch không hợp lệ.")
    doc = frappe.get_doc("Learning Plan", name)
    doc.check_permission("read")
    fields = ["name", "title", "description", "student", "current_level", "target_level", "start_date", "end_date", "status", "created_by_type"]
    result = {key: doc.get(key) for key in fields}
    result["items"] = []
    for row in frappe.get_list("Learning Plan Item", filters={"learning_plan": name}, fields=["name"], order_by="sequence asc", limit=0):
        item = frappe.get_doc("Learning Plan Item", row.name); item.check_permission("read")
        data = {key: item.get(key) for key in ("title", "description", "planned_date", "status", "notes")}
        data["resources"] = []
        data["resource_labels"] = {}
        data["unavailable_resources"] = 0
        for ref in item.resources:
            try:
                resource = service.check_resource(ref.resource)
                data["resources"].append(ref.resource)
                data["resource_labels"][ref.resource] = resource.title
            except (frappe.PermissionError, frappe.DoesNotExistError):
                data["unavailable_resources"] += 1
        result["items"].append(data)
    result["can_edit"] = doc.owner == frappe.session.user and "Student" in frappe.get_roles()
    return result


@frappe.whitelist(methods=["POST"])
def save_plan(payload, name=None):
    return service.save(payload, name)


@frappe.whitelist(methods=["POST"])
def delete_plan(name):
    doc = frappe.get_doc("Learning Plan", name, for_update=True)
    doc.check_permission("delete"); service.assert_write(doc); doc.delete()
    return {"deleted": True}


@frappe.whitelist(methods=["POST"])
def propose_plan(goal, start_date, end_date, target_level=""):
    from ling_ielts.learning_plans.proposals import propose
    return propose(goal, start_date, end_date, target_level)


@frappe.whitelist()
def review_proposal(token):
    from ling_ielts.learning_plans.proposals import reviewed
    payload = reviewed(token)["payload"]
    labels = {name: service.check_resource(name).title for item in payload["items"] for name in item.get("resources", [])}
    return {"proposal": payload, "resource_labels": labels}


@frappe.whitelist(methods=["POST"])
def save_proposal(token):
    from ling_ielts.learning_plans.proposals import reviewed
    from ling_ielts.resources.operations import throttle
    throttle("save-proposal", 10)
    service.own_student()
    if not isinstance(token, str) or len(token) != 32:
        frappe.throw("Mã đề xuất không hợp lệ.")
    existing = frappe.db.get_value("Learning Plan", {"proposal_token": token, "owner": frappe.session.user}, "name")
    if existing:
        doc = frappe.get_doc("Learning Plan", existing); doc.check_permission("read")
        return {"name": doc.name, "student": doc.student, "status": doc.status}
    # A short Redis lock makes the explicit review/save action single-use.
    with frappe.cache.lock("ling-plan-save:" + str(token), timeout=30):
        value = reviewed(token)
        result = service.save(value["payload"], model=value["model"], proposal_token=token)
        frappe.db.after_commit.add(lambda: frappe.cache.delete_value("ling-plan-proposal:" + token))
        return result
