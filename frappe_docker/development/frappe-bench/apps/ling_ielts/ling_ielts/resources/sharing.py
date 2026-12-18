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


def instructor_names_for_user(user):
    # Same Instructor/User/Employee mapping as role_access, expressed with ORM
    # rather than introducing ordinary-business raw SQL.
    names = set(frappe.get_all("Instructor", or_filters={"custom_email": user}, pluck="name"))
    if frappe.db.table_exists("Employee"):
        employees = frappe.get_all("Employee", filters={"user_id": user}, pluck="name")
        if employees:
            names |= set(frappe.get_all("Instructor", filters={"employee": ["in", employees]}, pluck="name"))
    return names


def teacher_groups(user):
    names = instructor_names_for_user(user)
    if not names:
        return set()
    groups = set(frappe.get_all("Student Group Instructor", filters={"parenttype": "Student Group",
        "instructor": ["in", list(names)]}, pluck="parent"))
    return groups & {g.name for g in active_groups()}


def group_courses(group):
    if group.course:
        return {group.course}
    if group.program:
        return set(frappe.get_all("Program Course", filters={"parenttype": "Program", "parent": group.program}, pluck="course"))
    return set()


def scope_group_names(resource):
    """Các lớp đang hoạt động được gắn vào tài liệu qua field `classes`."""
    classes = {r.get("class") for r in resource.get("classes", []) if r.get("class")}
    if not classes:
        return set()
    return classes & {g.name for g in active_groups()}


def scope_student_names(resource):
    groups = scope_group_names(resource)
    if not groups:
        return set()
    students = frappe.get_all("Student Group Student", filters={"parenttype": "Student Group",
        "parent": ["in", list(groups)], "active": 1}, pluck="student")
    if not students:
        return set()
    return set(frappe.get_all("Student", filters={"name": ["in", students], "enabled": 1}, pluck="name"))


def scope_instructor_users(resource):
    """Tài khoản của các giáo viên được phân công vào lớp thuộc `classes`."""
    groups = scope_group_names(resource)
    if not groups:
        return set()
    names = frappe.get_all("Student Group Instructor", filters={"parenttype": "Student Group",
        "parent": ["in", list(groups)]}, pluck="instructor")
    if not names:
        return set()
    users = {u for u in frappe.get_all("Instructor", filters={"name": ["in", names]}, pluck="custom_email") if u}
    if frappe.db.table_exists("Employee"):
        employees = frappe.get_all("Instructor", filters={"name": ["in", names]}, pluck="employee")
        if employees:
            users |= {u for u in frappe.get_all("Employee", filters={"name": ["in", employees]}, pluck="user_id") if u}
    return users


def has_class_scope_access(resource, user):
    """Học viên/phụ huynh của lớp và giáo viên phân công lớp được đọc tài liệu Published."""
    if not scope_group_names(resource):
        return False
    if "Instructor" in frappe.get_roles(user):
        return user in scope_instructor_users(resource)
    students = students_for_user(user)
    return bool(students & scope_student_names(resource)) if students else False


def class_scope_resource_names(user):
    """Danh sách tài liệu Published mà user được đọc nhờ tư cách thành viên lớp."""
    if user in (None, "", "Guest") or not frappe.db.get_value("User", user, "enabled"):
        return set()
    roles = set(frappe.get_roles(user))
    groups = set()
    if "Instructor" in roles:
        instructor_names = instructor_names_for_user(user)
        if instructor_names:
            groups |= set(frappe.get_all("Student Group Instructor", filters={"parenttype": "Student Group",
                "instructor": ["in", list(instructor_names)]}, pluck="parent"))
    if "Student" in roles or "Guardian" in roles:
        students = students_for_user(user)
        if students:
            groups |= set(frappe.get_all("Student Group Student", filters={"parenttype": "Student Group",
                "active": 1, "student": ["in", list(students)]}, pluck="parent"))
    groups &= {g.name for g in active_groups()}
    if not groups:
        return set()
    return set(frappe.get_all("Resource Class Item", filters={"class": ["in", list(groups)]}, pluck="parent"))


def is_answer_key_binding(binding):
    role = binding.get("file_role") if binding else None
    return bool(role and frappe.db.get_value("Learning Resource File Role", role, "is_answer_key"))


def can_share_answer_key(resource, user=None):
    """Chủ sở hữu/quản lý luôn được; giáo viên được phân công lớp của tài liệu
    Course-specific cũng được cấp/thu hồi đáp án (chỉ trong phạm vi lớp đó)."""
    user = user or frappe.session.user
    if user in (None, "", "Guest"):
        return False
    from ling_ielts.resources.file_security import can_manage
    if can_manage(resource, user):
        return True
    return bool(
        resource.status == "Published"
        and getattr(resource, "sharing_scope", None) == "Course-specific"
        and "Instructor" in frappe.get_roles(user)
        and frappe.db.get_value("User", user, "enabled")
        and user in scope_instructor_users(resource)
    )


def answer_key_auto_access(resource, user):
    """Đáp án tự mở: Center-wide (Published) cho người đọc được tài liệu,
    hoặc giáo viên được phân công lớp (Course-specific)."""
    if getattr(resource, "status", None) != "Published" or not frappe.db.get_value("User", user, "enabled"):
        return False
    roles = set(frappe.get_roles(user))
    if getattr(resource, "sharing_scope", None) == "Center-wide" and (roles & {"Student", "Guardian", "Instructor"}):
        return True
    if "Instructor" in roles and user in scope_instructor_users(resource):
        return True
    return False


def answer_key_resource_names(user):
    """Tài liệu mà user được tự xem Answer Key (Center-wide, hoặc GV phân công lớp)."""
    if user in (None, "", "Guest") or not frappe.db.get_value("User", user, "enabled"):
        return set()
    roles = set(frappe.get_roles(user))
    names = set()
    if roles & {"Student", "Guardian", "Instructor"}:
        names |= set(frappe.get_all("Learning Resource",
            filters={"status": "Published", "sharing_scope": "Center-wide"}, pluck="name"))
    if "Instructor" in roles:
        instructor_names = instructor_names_for_user(user)
        if instructor_names:
            groups = set(frappe.get_all("Student Group Instructor", filters={"parenttype": "Student Group",
                "instructor": ["in", list(instructor_names)]}, pluck="parent"))
            groups &= {g.name for g in active_groups()}
            if groups:
                names |= set(frappe.get_all("Resource Class Item", filters={"class": ["in", list(groups)]}, pluck="parent"))
    return names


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


def resource_readable(resource, user=None):
    user = user or frappe.session.user
    if user == "Guest":
        return False
    if manager(user):
        return True
    roles = set(frappe.get_roles(user))
    if "Instructor" in roles and resource.owner == user:
        return True
    if not (resource.status == "Published" and frappe.db.get_value("User", user, "enabled")):
        return False
    # Center-wide: mọi học viên / phụ huynh / giáo viên đang hoạt động đều đọc được.
    if getattr(resource, "sharing_scope", None) == "Center-wide" and (roles & {"Student", "Guardian", "Instructor"}):
        return True
    # DocShare (manual grant, nay nhận cả giáo viên) hoặc tư cách thành viên lớp.
    return bool(has_share(RESOURCE, resource.name, user) or has_class_scope_access(resource, user))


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
    require_share_post(doc.share_doctype)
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
    if not (doc.share_doctype == BINDING and is_answer_key_binding(target) and can_share_answer_key(root)):
        target.check_permission("share")
    if doc.everyone or not doc.user:
        frappe.throw(_("Hãy Share cho từng tài khoản cụ thể; không dùng Everyone."), frappe.PermissionError)
    if doc.user == frappe.session.user:
        frappe.throw(_("Không thể chia sẻ tài liệu cho chính mình."), frappe.PermissionError)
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
    if not (students_for_user(doc.user) & allowed_students(root, frappe.session.user)):
        # Giáo viên được phân công vào lớp của tài liệu cũng là người nhận hợp lệ.
        if not ("Instructor" in frappe.get_roles(doc.user) and doc.user in scope_instructor_users(root)):
            frappe.throw(_("Người nhận không thuộc phạm vi học viên/phụ huynh/giáo viên của lớp bạn được phép chia sẻ."), frappe.PermissionError)
    if doc.share_doctype == BINDING and not (
            has_share(RESOURCE, root.name, doc.user, for_update=True) or resource_readable(root, doc.user)):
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
    require_share_post(doc.share_doctype)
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
    for user in candidates - {None, "", "Guest"}:
        if not frappe.db.exists("User", user):
            continue
        if manager(user):
            continue
        valid = frappe.db.get_value("User", user, "enabled") and students_for_user(user)
        # get_all/get_doc do not consult permissions and native revoke ignores
        # them (it sets ignore_permissions itself), so the profile editor does
        # not need Share permission on the affected resources.
        for share in frappe.get_all("DocShare", filters={"user": user,
                "share_doctype": ["in", list(PROTECTED)]}, fields=["share_doctype", "share_name"]):
            target = frappe.get_doc(share.share_doctype, share.share_name)
            root = root_document(target)
            if not valid or root.status != "Published":
                revoke(share.share_doctype, share.share_name, user)


def condition_for(doctype, user):
    if manager(user):
        return ""
    root = frappe.qb.DocType(RESOURCE)
    shared = frappe.qb.DocType("DocShare")
    roles = set(frappe.get_roles(user))
    root_filter = root.owner == user if "Instructor" in roles else root.name.isnull()
    # Center-wide (Published): mọi học viên / phụ huynh / giáo viên đều thấy.
    if roles & {"Student", "Guardian", "Instructor"}:
        root_filter |= (root.status == "Published") & (root.sharing_scope == "Center-wide")
    if students_for_user(user) or "Instructor" in roles:
        grants = frappe.qb.from_(shared).select(shared.share_name).where(
            (shared.share_doctype == RESOURCE) & (shared.user == user) & (shared.read == 1) & (shared.everyone == 0))
        root_filter |= (root.status == "Published") & root.name.isin(grants)
    # Tư cách thành viên lớp / giáo viên phân công lớp (đọc động theo roster).
    scoped = class_scope_resource_names(user)
    if scoped:
        root_filter |= (root.status == "Published") & root.name.isin(list(scoped))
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
        answer_ok = (~table.file_role.isin(answer_roles) | table.name.isin(files) | table.resource.isin(owned))
        auto_answer = answer_key_resource_names(user)
        if auto_answer:
            answer_ok = answer_ok | table.resource.isin(list(auto_answer))
        criterion &= answer_ok
    return criterion.get_sql(quote_char="`")
