"""Staff attachment endpoints. Normal File APIs own storage and deletion."""
import frappe
from frappe import _

from ling_ielts.resources.file_model import lock_resource
from ling_ielts.resources.file_security import BINDING, binding_access, binding_write


def checked_binding(name):
    if frappe.session.user == "Guest":
        frappe.throw(_("Hãy đăng nhập."), frappe.PermissionError)
    if not isinstance(name, str) or not name:
        frappe.throw(_("Mã bản ghi file không hợp lệ."))
    resource_name = frappe.db.get_value(BINDING, name, "resource")
    if not resource_name:
        frappe.throw(_("Không tìm thấy bản ghi file."), frappe.DoesNotExistError)
    lock_resource(resource_name).check_permission("write")
    row = frappe.get_doc(BINDING, name, for_update=True)
    row.check_permission("write")
    if not binding_access(row, write=True):
        frappe.throw(_("Bạn không có quyền thay file."), frappe.PermissionError)
    return row


def replace_content(binding, filename, content):
    """Internal service; callers must also authenticate and authorize."""
    from frappe.core.doctype.file.utils import get_content_hash
    from ling_ielts.resources.file_policy import validate_upload
    row = checked_binding(binding)
    validate_upload(filename, content)
    old = row.file
    if old and frappe.db.get_value("File", old, "content_hash") == get_content_hash(content):
        file = frappe.get_doc("File", old)
        return {"name": file.name, "file_name": file.file_name, "file_url": file.file_url, "is_private": 1}
    with binding_write():
        file = frappe.get_doc({"doctype": "File", "file_name": filename, "content": content,
            "is_private": 1, "attached_to_doctype": BINDING, "attached_to_name": row.name}).insert()
        row.file = file.name
        row.save()
    if old:
        frappe.enqueue("ling_ielts.resources.file_security.cleanup_obsolete", file_name=old,
            enqueue_after_commit=True, queue="short")
    return {"name": file.name, "file_name": file.file_name, "file_url": file.file_url, "is_private": 1}


@frappe.whitelist(methods=["POST"])
def upload_resource_file():
    """Called by native upload_file's method after multipart assembly."""
    if frappe.form_dict.doctype != BINDING:
        frappe.throw(_("Đích upload không hợp lệ."), frappe.PermissionError)
    return replace_content(frappe.form_dict.docname, frappe.local.uploaded_filename,
        frappe.local.uploaded_file)


@frappe.whitelist(allow_guest=True, methods=["POST"])
def upload_file():
    """Guard protected uploads BEFORE native multipart chunks touch disk.

    Ordinary uploads preserve Frappe's own authentication/upload policy.
    """
    from frappe.handler import upload_file as native_upload
    from frappe.utils import cint
    from ling_ielts.resources.file_policy import reject_direct_attachment
    target = frappe.form_dict.doctype
    method = frappe.form_dict.method
    reject_direct_attachment(target)
    if target == BINDING or method == "ling_ielts.api.resources.upload_resource_file":
        if target != BINDING or method != "ling_ielts.api.resources.upload_resource_file":
            frappe.throw(_("Hãy dùng chức năng Tải lên / Thay file."), frappe.PermissionError)
        checked_binding(frappe.form_dict.docname)
        if not cint(frappe.form_dict.is_private) or frappe.form_dict.file_url or frappe.form_dict.library_file_name:
            frappe.throw(_("Upload tài liệu chỉ nhận file private mới, không nhận URL hoặc File Library."), frappe.PermissionError)
    return native_upload()


@frappe.whitelist(methods=["POST"])
def remove_resource_file(name):
    row = checked_binding(name)
    row.check_permission("delete")
    row.delete()
    return {"name": name, "deleted": True}


@frappe.whitelist()
def list_resource_files(resource):
    if not isinstance(resource, str) or not resource or frappe.session.user == "Guest":
        frappe.throw(_("Tài liệu hoặc phiên đăng nhập không hợp lệ."), frappe.PermissionError)
    doc = frappe.get_doc("Learning Resource", resource)
    doc.check_permission("read")
    from ling_ielts.resources.sharing import resource_readable
    if not resource_readable(doc):
        frappe.throw(_("Bạn không có quyền xem tài liệu này."), frappe.PermissionError)
    rows = frappe.get_list(BINDING, filters={"resource": resource},
        fields=["name", "file_role", "file_name", "display_order", "caption"], order_by="display_order asc", limit=0)
    return {"files": [r for r in rows if binding_access(frappe.get_doc(BINDING, r.name))]}


@frappe.whitelist()
def get_resource_file(name):
    if not isinstance(name, str) or not name or frappe.session.user == "Guest":
        frappe.throw(_("Bản ghi file hoặc phiên đăng nhập không hợp lệ."), frappe.PermissionError)
    row = frappe.get_doc(BINDING, name)
    row.check_permission("read")
    if not row.file or not binding_access(row):
        frappe.throw(_("Bạn không có quyền tải file này."), frappe.PermissionError)
    file = frappe.get_doc("File", row.file)
    if not file.is_downloadable():
        frappe.throw(_("Bạn không có quyền tải file này."), frappe.PermissionError)
    return {"name": row.name, "file_name": file.file_name, "file_url": file.file_url}


def share_target(doctype, name):
    from ling_ielts.resources.sharing import RESOURCE, can_share_answer_key, is_answer_key_binding, root_document
    from ling_ielts.resources.file_security import can_manage
    if doctype not in {RESOURCE, BINDING} or not isinstance(name, str) or not name or frappe.session.user == "Guest":
        frappe.throw(_("Đối tượng Share không hợp lệ."), frappe.PermissionError)
    target = frappe.get_doc(doctype, name)
    root = root_document(target)
    # Giáo viên được phân công lớp được cấp/thu hồi đáp án của tài liệu Course-specific.
    if doctype == BINDING and is_answer_key_binding(target) and can_share_answer_key(root):
        return target
    target.check_permission("share")
    if not can_manage(root):
        frappe.throw(_("Bạn không có quyền thay đổi Share."), frappe.PermissionError)
    return target


def _sharing_users(root, doctype, name):
    from ling_ielts.resources.sharing import allowed_students, scope_instructor_users, students_for_user
    students = allowed_students(root, frappe.session.user)
    candidates = set()
    if students:
        for student in frappe.get_all("Student", filters={"name": ["in", list(students)]}, fields=["user", "student_email_id"]):
            candidates.update((student.user, student.student_email_id))
        guardians = frappe.get_all("Student Guardian", filters={"parenttype": "Student", "parent": ["in", list(students)]}, pluck="guardian")
        if guardians:
            for guardian in frappe.get_all("Guardian", filters={"name": ["in", guardians]}, fields=["user", "email_address"]):
                candidates.add(guardian.user or guardian.email_address)
    # Giáo viên được phân công vào lớp của tài liệu cũng có thể nhận share.
    instructors = scope_instructor_users(root)
    candidates |= instructors
    current = frappe.get_all("DocShare", filters={"share_doctype": doctype, "share_name": name, "read": 1},
        fields=["user"])
    shared = {r.user for r in current if r.user}
    # Không chia sẻ cho chính mình; vẫn giữ share cũ (nếu có) để thu hồi được.
    candidates -= {None, "", "Guest", frappe.session.user}
    users = frappe.get_all("User", filters={"enabled": 1, "name": ["in", list(candidates | shared)]},
        fields=["name", "full_name"], order_by="full_name asc") if candidates | shared else []
    for user in users:
        user.can_grant = bool(
            (students_for_user(user.name) & students or user.name in instructors)
            and root.status == "Published"
        )
        user.shared = user.name in shared
    return {"users": users, "status": root.status}


@frappe.whitelist()
def resource_sharing(doctype, name):
    """Scoped recipient picker; never expose the global User directory."""
    from ling_ielts.resources.sharing import root_document
    target = share_target(doctype, name)
    return _sharing_users(root_document(target), doctype, name)


@frappe.whitelist(methods=["POST"])
def set_resource_share(doctype, name, user, read=1):
    from frappe.share import add, set_permission
    from frappe.utils import cint
    share_target(doctype, name)
    if not isinstance(user, str) or not user or str(read) not in {"0", "1"}:
        frappe.throw(_("Tài khoản hoặc thao tác Share không hợp lệ."))
    if cint(read):
        add(doctype, name, user=user, read=1, write=0, share=0, submit=0, everyone=0, notify=0)
    else:
        set_permission(doctype, name, user, "read", 0)
    return {"name": name, "user": user, "read": cint(read)}


def answer_key_bindings(resource):
    roles = frappe.get_all("Learning Resource File Role", filters={"is_answer_key": 1}, pluck="name")
    if not roles:
        return []
    return frappe.get_all(BINDING, filters={"resource": resource, "file_role": ["in", list(roles)]},
        order_by="display_order asc", pluck="name")


@frappe.whitelist()
def answer_key_permission(resource):
    """Có được cấp/thu hồi đáp án của tài liệu này không (chủ sở hữu/quản lý/GV phân công lớp)."""
    from ling_ielts.resources.sharing import RESOURCE, can_share_answer_key
    if frappe.session.user == "Guest" or not isinstance(resource, str) or not resource:
        return False
    return bool(can_share_answer_key(frappe.get_doc(RESOURCE, resource)))


@frappe.whitelist()
def answer_key_sharing(resource):
    """Picker cho đáp án: người nhận trong phạm vi tài liệu + trạng thái đã cấp đáp án."""
    from ling_ielts.resources.sharing import RESOURCE, can_share_answer_key
    if frappe.session.user == "Guest" or not isinstance(resource, str) or not resource:
        frappe.throw(_("Tài liệu hoặc phiên đăng nhập không hợp lệ."), frappe.PermissionError)
    root = frappe.get_doc(RESOURCE, resource)
    if not can_share_answer_key(root):
        frappe.throw(_("Bạn không có quyền chia sẻ đáp án của tài liệu này."), frappe.PermissionError)
    files = answer_key_bindings(resource)
    if not files:
        return {"users": [], "files": [], "status": root.status}
    data = _sharing_users(root, RESOURCE, resource)
    shared = set(frappe.get_all("DocShare", filters={"share_doctype": BINDING,
        "share_name": ["in", files], "read": 1, "everyone": 0}, pluck="user"))
    for user in data["users"]:
        user.answer_shared = user.name in shared
    return {"users": data["users"], "files": files, "status": data["status"]}


@frappe.whitelist(methods=["POST"])
def share_answer_key(resource, user, read=1):
    """Cấp/thu hồi đáp án cho toàn bộ file Answer Key của tài liệu (chỉ người trong phạm vi lớp)."""
    from ling_ielts.resources.sharing import RESOURCE, can_share_answer_key
    from frappe.utils import cint
    if frappe.session.user == "Guest" or not isinstance(resource, str) or not resource:
        frappe.throw(_("Tài liệu hoặc phiên đăng nhập không hợp lệ."), frappe.PermissionError)
    if not can_share_answer_key(frappe.get_doc(RESOURCE, resource)):
        frappe.throw(_("Bạn không có quyền chia sẻ đáp án của tài liệu này."), frappe.PermissionError)
    files = answer_key_bindings(resource)
    if not files:
        frappe.throw(_("Tài liệu chưa có file đáp án (Answer Key)."))
    for name in files:
        set_resource_share(BINDING, name, user, read)
    return {"files": files, "user": user, "read": cint(read)}


@frappe.whitelist()
def browse_resources():
    """Ordinary authorized browse, no semantic/embedding functionality."""
    from ling_ielts.resources.sharing import resource_readable
    if frappe.session.user == "Guest":
        frappe.throw(_("Hãy đăng nhập."), frappe.PermissionError)
    rows = frappe.get_list("Learning Resource", fields=["name", "title", "description", "resource_type", "status"],
        filters={"status": "Published"}, order_by="modified desc", limit=0)
    return {"resources": [row for row in rows if resource_readable(frappe.get_doc("Learning Resource", row.name))]}


@frappe.whitelist()
def search_resources(query="", filters=None, semantic=0, limit=None):
    from frappe.utils import cint
    from ling_ielts.resources.search import search
    return search(query, filters, bool(cint(semantic)), limit)


@frappe.whitelist()
def resource_options():
    from ling_ielts.resources.operations import actor
    from ling_ielts.resources.embedding import configured
    actor()
    result = {}
    for key, dt, label in (("resource_type", "Learning Resource Type", "type_name"), ("skill", "Learning Skill", "type_name"),
            ("level", "Program", "program_name"), ("course", "Course", "course_name"),
            ("class", "Student Group", "student_group_name"), ("material_type", "Learning Material Type", "type_name"),
            ("assessment_type", "Assessment Type", "type_name")):
        result[key] = frappe.get_list(dt, fields=["name", label], limit=200) if frappe.has_permission(dt, "read") else []
    from ling_ielts.ai.config import provider_settings
    provider = provider_settings()
    can_plan = "Student" in frappe.get_roles() and frappe.db.count("Student", {"enabled": 1, "user": frappe.session.user}) == 1
    from ling_ielts.learning_plans.levels import current_level
    return {"current_level": current_level() if can_plan else "", "options": result, "semantic_available": configured(), "can_create_plan": can_plan,
        "plan_ai_available": bool(provider["enabled"] and provider["api_key"])}


@frappe.whitelist(methods=["POST"])
def retry_embedding(resource):
    from ling_ielts.resources.model import manager
    from ling_ielts.resources.embedding import digest, writing, configured
    if not manager() or not configured():
        frappe.throw("Cần quyền quản lý và cấu hình Gemini hợp lệ.", frappe.PermissionError)
    doc = lock_resource(resource); doc.check_permission("write")
    if doc.status != "Published":
        frappe.throw("Chỉ embedding tài liệu Published.")
    with writing():
        doc.metadata_hash = digest(doc); doc.embedding_status = "Pending"; doc.embedding_error = None; doc.save()
    frappe.enqueue("ling_ielts.resources.embedding.run", resource=doc.name, expected_hash=doc.metadata_hash,
        queue="short", timeout=90, enqueue_after_commit=True)
    return {"status": "Pending"}


@frappe.whitelist()
def embedding_overview():
    from ling_ielts.resources.model import manager
    from ling_ielts.resources.embedding import configured
    if not manager():
        frappe.throw("Chỉ quản lý được xem thống kê embedding.", frappe.PermissionError)
    counts = {"Pending": 0, "Completed": 0, "Failed": 0}
    for row in frappe.get_list("Learning Resource", fields=["embedding_status"], limit=0):
        counts[row.embedding_status or "Pending"] += 1
    return {"counts": counts, "configured": configured()}
