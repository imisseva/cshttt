"""Native DocShare is the sole grant store. Relationships constrain who may be granted."""
import frappe
from frappe import _

from ling_ielts.resources.model import manager

RESOURCE = "Learning Resource"
BINDING = "Learning Resource File"
PROTECTED = {RESOURCE, BINDING, "Learning Material", "Assessment Resource"}
READ = {"read", "select", "print", "email"}


def students_for_user(user):
    roles = set(frappe.get_roles(user))
    students = set()
    if "Student" in roles:
        students.update(frappe.get_all("Student", filters={"enabled": 1},
            or_filters={"user": user, "student_email_id": user}, pluck="name"))
    if "Guardian" in roles:
        from ling_ielts.relationships import ward_students
        wards = ward_students(user)
        if wards:
            students.update(frappe.get_all("Student", filters={"enabled": 1, "name": ["in", wards]}, pluck="name"))
    return students


def active_groups():
    return frappe.get_all("Student Group", filters={"disabled": 0}, fields=["name", "course", "program"])


def teacher_groups(user):
    # Same Instructor/User/Employee mapping as role_access, expressed with ORM
    # rather than introducing ordinary-business raw SQL.
    names = frappe.get_all("Instructor", or_filters={"custom_email": user}, pluck="name")
    if frappe.db.table_exists("Employee"):
        employees = frappe.get_all("Employee", filters={"user_id": user}, pluck="name")
        if employees:
            names += frappe.get_all("Instructor", filters={"employee": ["in", employees]}, pluck="name")
    if not names:
        return set()
    groups = set(frappe.get_all("Student Group Instructor", filters={"parenttype": "Student Group",
        "instructor": ["in", names]}, pluck="parent"))
    return groups & {g.name for g in active_groups()}


def group_courses(group):
    if group.course:
        return {group.course}
    if group.program:
        return set(frappe.get_all("Program Course", filters={"parenttype": "Program", "parent": group.program}, pluck="course"))
    return set()


def allowed_students(resource, actor):
    groups = active_groups()
    if not manager(actor):
        assigned = teacher_groups(actor)
        groups = [g for g in groups if g.name in assigned]
    if resource.sharing_scope == "Course-specific":
        classes = {r.get("class") for r in resource.classes}
        courses = {r.course for r in resource.courses}
        if classes:
            groups = [g for g in groups if g.name in classes]
        elif courses:
            groups = [g for g in groups if group_courses(g) & courses]
        else:
            return set()
    elif manager(actor):
        return set(frappe.get_all("Student", filters={"enabled": 1}, pluck="name"))
    names = [g.name for g in groups]
    if not names:
        return set()
    students = frappe.get_all("Student Group Student", filters={"parenttype": "Student Group",
        "parent": ["in", names], "active": 1}, pluck="student")
    return set(frappe.get_all("Student", filters={"name": ["in", students], "enabled": 1}, pluck="name")) if students else set()


def current_rows(doctype, filters, fields):
    """Internal authorization maintenance: current read under MariaDB REPEATABLE READ."""
    return frappe.qb.get_query(doctype, filters=filters, fields=fields,
        ignore_permissions=True, for_update=True).run(as_dict=True)


def has_share(doctype, name, user, for_update=False):
    # Deliberately exclude Everyone. There is no parallel grant table.
    filters = {"share_doctype": doctype, "share_name": name, "user": user, "everyone": 0, "read": 1}
    return bool(current_rows("DocShare", filters, ["name"])) if for_update else bool(frappe.db.exists("DocShare", filters))


def require_share_post(doctype):
    request = getattr(frappe.local, "request", None)
    if doctype in PROTECTED and request and request.method != "POST":
        frappe.throw(_("Thay đổi Share tài liệu phải dùng POST."), frappe.PermissionError)


@frappe.whitelist()
def share_add(doctype, name, user=None, read=1, write=0, submit=0, share=0, everyone=0, notify=0, **kwargs):
    from frappe.share import add
    require_share_post(doctype)
    return add(doctype, name, user=user, read=read, write=write, submit=submit,
        share=share, everyone=everyone, notify=notify, **kwargs)


@frappe.whitelist()
def share_set_permission(doctype, name, user, permission_to, value=1, everyone=0):
    from frappe.share import set_permission
    require_share_post(doctype)
    return set_permission(doctype, name, user, permission_to, value=value, everyone=everyone)


def resource_readable(resource, user=None):
    user = user or frappe.session.user
    if user == "Guest":
        return False
    if manager(user):
        return True
    roles = set(frappe.get_roles(user))
    if "Instructor" in roles and resource.owner == user:
        return True
    return bool(resource.status == "Published" and frappe.db.get_value("User", user, "enabled")
        and students_for_user(user) and has_share(RESOURCE, resource.name, user))


def root_document(doc):
    return doc if doc.doctype == RESOURCE else frappe.get_doc(RESOURCE, doc.resource)


def validate_management_scope(resource):
    if manager():
        return
    roles = set(frappe.get_roles())
    if "Instructor" not in roles:
        frappe.throw(_("Chỉ giáo viên hoặc quản lý được sửa tài liệu."), frappe.PermissionError)
    previous = resource.get_doc_before_save()
    for table, column in (("classes", "class"), ("courses", "course")):
        values = {r.get(column) for r in resource.get(table, [])}
        old = {r.get(column) for r in previous.get(table, [])} if previous else set()
        if values <= old:
            continue  # Historical assignments can be retained or removed.
        assigned = teacher_groups(frappe.session.user)
        allowed = assigned if table == "classes" else set().union(
            *(group_courses(g) for g in active_groups() if g.name in assigned))
        if not values - old <= allowed:
            frappe.throw(_("Bạn chỉ được gắn lớp/môn học thuộc phạm vi được phân công."), frappe.PermissionError)


def validate_share(doc, method=None):
    previous = doc.get_doc_before_save()
    if previous and (doc.share_doctype in PROTECTED or previous.share_doctype in PROTECTED):
        if any(doc.get(k) != previous.get(k) for k in ("share_doctype", "share_name", "user", "everyone")):
            frappe.throw(_("Hãy thu hồi Share cũ và tạo Share mới; không đổi định danh bản ghi Share."), frappe.PermissionError)
    if doc.share_doctype not in PROTECTED:
        return
    target = frappe.get_doc(doc.share_doctype, doc.share_name)
    root = root_document(target)
    # Serialize grants with archive/unpublish and parent grant revocation.
    from ling_ielts.resources.file_model import lock_resource
    root = lock_resource(root.name)
    target.check_permission("share")
    if doc.everyone or not doc.user:
        frappe.throw(_("Hãy Share cho từng tài khoản cụ thể; không dùng Everyone."), frappe.PermissionError)
    if doc.write or doc.submit or doc.share:
        frappe.throw(_("Share chỉ cấp Read. Quyền quản lý do Role và chủ sở hữu quyết định."), frappe.PermissionError)
    if not doc.read:
        return  # Always permit authorized revocation, even after state changes.
    if not frappe.get_doc("User", doc.user, for_update=True).enabled:
        frappe.throw(_("Tài khoản nhận Share không hoạt động."), frappe.PermissionError)
    if manager(doc.user):
        return
    if doc.share_doctype not in {RESOURCE, BINDING}:
        frappe.throw(_("Hãy Share Learning Resource, không Share bản ghi chuyên biệt."), frappe.PermissionError)
    if root.status != "Published":
        frappe.throw(_("Chỉ Share tài liệu Published cho người học/phụ huynh."), frappe.PermissionError)
    if not students_for_user(doc.user) & allowed_students(root, frappe.session.user):
        frappe.throw(_("Người nhận không thuộc phạm vi học viên/phụ huynh bạn được phép chia sẻ."), frappe.PermissionError)
    if doc.share_doctype == BINDING and not has_share(RESOURCE, root.name, doc.user, for_update=True):
        frappe.throw(_("Hãy Share tài liệu chính cho tài khoản này trước khi Share file hoặc đáp án."), frappe.PermissionError)


def revoke(doctype, name, user):
    from frappe.share import set_docshare_permission
    set_docshare_permission(doctype, name, user, "read", 0)


def revoke_file_grants(resource, user):
    rows = [r.name for r in current_rows(BINDING, {"resource": resource}, ["name"])]
    if rows:
        for share in current_rows("DocShare", {"share_doctype": BINDING,
                "share_name": ["in", rows], "user": user}, ["share_name", "user"]):
            revoke(BINDING, share.share_name, share.user)


def on_share_removed(doc, method=None):
    if doc.share_doctype == RESOURCE:
        from ling_ielts.resources.file_model import lock_resource
        lock_resource(doc.share_name)
        revoke_file_grants(doc.share_name, doc.user)


def sync_lifecycle(resource, method=None):
    if resource.status == "Published":
        return
    rows = [r.name for r in current_rows(BINDING, {"resource": resource.name}, ["name"])]
    for doctype, names in ((RESOURCE, [resource.name]), (BINDING, rows)):
        if not names:
            continue
        for share in current_rows("DocShare", {"share_doctype": doctype,
                "share_name": ["in", names]}, ["share_name", "user"]):
            if share.user and not manager(share.user):
                revoke(doctype, share.share_name, share.user)


def reconcile_accounts(doc, method=None):
    """Security invalidation, never grant/sync class shares automatically."""
    candidates = set()
    if doc.doctype == "User":
        frappe.clear_cache(user=doc.name)
    previous = doc.get_doc_before_save()
    for record in (doc, previous):
        if not record:
            continue
        if record.doctype == "User":
            candidates.add(record.name)
        elif record.doctype == "Guardian":
            candidates.update((record.user, record.email_address))
        elif record.doctype == "Student":
            candidates.update((record.user, record.student_email_id))
            for row in record.guardians or []:
                guardian = frappe.get_doc("Guardian", row.guardian)
                candidates.update((guardian.user, guardian.email_address))
    original_user = frappe.session.user
    try:
        # Narrow internal cleanup: the person editing a profile need not have
        # Share permission on every affected resource. No external entry point.
        frappe.set_user("Administrator")
        for user in candidates - {None, "", "Guest"}:
            if not frappe.db.exists("User", user):
                continue
            if manager(user):
                continue
            valid = frappe.db.get_value("User", user, "enabled") and students_for_user(user)
            for share in frappe.get_all("DocShare", filters={"user": user,
                    "share_doctype": ["in", list(PROTECTED)]}, fields=["share_doctype", "share_name"]):
                target = frappe.get_doc(share.share_doctype, share.share_name)
                root = root_document(target)
                if not valid or root.status != "Published":
                    revoke(share.share_doctype, share.share_name, user)
    finally:
        frappe.set_user(original_user)


def condition_for(doctype, user):
    if manager(user):
        return ""
    root = frappe.qb.DocType(RESOURCE)
    shared = frappe.qb.DocType("DocShare")
    root_filter = root.owner == user if "Instructor" in frappe.get_roles(user) else root.name.isnull()
    if students_for_user(user):
        grants = frappe.qb.from_(shared).select(shared.share_name).where(
            (shared.share_doctype == RESOURCE) & (shared.user == user) & (shared.read == 1) & (shared.everyone == 0))
        root_filter |= (root.status == "Published") & root.name.isin(grants)
    if doctype == RESOURCE:
        return root_filter.get_sql(quote_char="`")
    table = frappe.qb.DocType(doctype)
    criterion = table.resource.isin(frappe.qb.from_(root).select(root.name).where(root_filter))
    if doctype == BINDING and not manager(user):
        role = frappe.qb.DocType("Learning Resource File Role")
        answer_roles = frappe.qb.from_(role).select(role.name).where(role.is_answer_key == 1)
        files = frappe.qb.from_(shared).select(shared.share_name).where(
            (shared.share_doctype == BINDING) & (shared.user == user) & (shared.read == 1) & (shared.everyone == 0))
        owned = frappe.qb.from_(root).select(root.name).where(root.owner == user)
        criterion &= (~table.file_role.isin(answer_roles) | table.name.isin(files) | table.resource.isin(owned))
    return criterion.get_sql(quote_char="`")
