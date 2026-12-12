"""Native File extension: authorization applies before owner/share fast paths."""
from contextlib import contextmanager
from contextvars import ContextVar

import frappe
from frappe import _
from frappe.utils import cint

from ling_ielts.resources.model import manager

BINDING = "Learning Resource File"
_binding_write = ContextVar("ling_resource_binding_write", default=False)
_cleanup = ContextVar("ling_resource_cleanup", default=False)


@contextmanager
def binding_write():
    token = _binding_write.set(True)
    try:
        yield
    finally:
        _binding_write.reset(token)


def managed(file):
    return file.attached_to_doctype == BINDING


def can_manage(resource, user=None):
    user = user or frappe.session.user
    return manager(user) or ("Instructor" in frappe.get_roles(user) and resource.owner == user)


def binding_access(binding, user=None, write=False):
    user = user or frappe.session.user
    if user == "Guest":
        return False
    resource = frappe.get_doc("Learning Resource", binding.resource)
    if can_manage(resource, user):
        return frappe.has_permission(resource.doctype, "write" if write else "read", doc=resource, user=user)
    if write:
        return False
    from ling_ielts.resources.sharing import resource_readable, has_share
    if not resource_readable(resource, user) or not frappe.has_permission(resource.doctype, "read", doc=resource, user=user):
        return False
    answer_key = frappe.db.get_value("Learning Resource File Role", binding.file_role, "is_answer_key")
    return not answer_key or has_share(BINDING, binding.name, user)


def accessible(file, user=None):
    if not managed(file):
        return True  # Native authorization is still applied by the caller.
    if not file.is_private or not str(file.file_url or "").startswith("/private/files/"):
        return False
    if not frappe.db.exists(BINDING, file.attached_to_name):
        return False
    row = frappe.get_doc(BINDING, file.attached_to_name)
    return row.file == file.name and binding_access(row, user)


def check_aliases(file):
    """A shared URL is readable if ANY File alias permits it: reject ambiguous aliases."""
    filters = {"name": ["!=", file.name]} if file.name else {}
    alternatives = []
    if file.content_hash:
        alternatives.append(["content_hash", "=", file.content_hash])
    if file.file_url:
        alternatives.append(["file_url", "=", file.file_url])
    if not alternatives:
        return
    # Frappe v16 get_all compatibility wrapper does not accept for_update;
    # use its native permission-aware query builder for a current locking read.
    aliases = frappe.qb.get_query("File", filters=filters, or_filters=alternatives,
        fields=["name", "attached_to_doctype"], ignore_permissions=True, for_update=True).run(as_dict=True)
    if aliases and (managed(file) or any(a.attached_to_doctype == BINDING for a in aliases)):
        frappe.throw(_("File trùng nội dung/đường dẫn với file khác. Không thể dùng chung blob giữa các quyền truy cập khác nhau."), frappe.PermissionError)


def lock_blob_namespace():
    # Serialize alias checks through a native row lock until commit/rollback.
    # This also covers ordinary File uploads racing a protected upload; with the
    # small initial dataset, a coarse fail-fast lock is preferable to an ACL race.
    if frappe.db.exists("DocType", BINDING):
        frappe.get_doc("DocType", BINDING, for_update=True)


def protect_before_insert(file):
    from frappe.core.doctype.file.utils import get_content_hash
    lock_blob_namespace()
    if file.attached_to_doctype in {"Learning Resource", "Learning Material", "Assessment Resource"}:
        frappe.throw(_("Hãy thêm file qua Learning Resource File để áp dụng vai trò và quyền tải riêng."), frappe.PermissionError)
    if file.get("content"):
        file.content_hash = get_content_hash(file.get_content())
    check_aliases(file)
    if not managed(file):
        return
    if not _binding_write.get():
        frappe.throw(_("Hãy dùng nút Tải lên / Thay file trên bản ghi file tài liệu."), frappe.PermissionError)
    row = frappe.get_doc(BINDING, file.attached_to_name)
    if not binding_access(row, write=True):
        frappe.throw(_("Bạn không có quyền tải file cho tài liệu này."), frappe.PermissionError)
    if not cint(file.is_private) or file.file_url or file.is_folder:
        frappe.throw(_("File tài liệu phải được tải lên dạng private, không nhận URL hoặc thư mục."))
    from ling_ielts.resources.file_policy import validate_upload
    validate_upload(file.file_name, file.get_content())


class ResourceFileMixin:
    def before_insert(self):
        protect_before_insert(self)
        super().before_insert()

    def before_validate(self):
        lock_blob_namespace()
        if self.attached_to_doctype in {"Learning Resource", "Learning Material", "Assessment Resource"}:
            frappe.throw(_("Hãy thêm file qua Learning Resource File."), frappe.PermissionError)
        previous = self.get_doc_before_save()
        if previous and managed(previous):
            protected = ("is_private", "file_url", "attached_to_doctype", "attached_to_name", "content_hash")
            if not _binding_write.get() and any(self.get(k) != previous.get(k) for k in protected):
                frappe.throw(_("Không thể đổi quyền công khai hoặc di chuyển file tài liệu. Hãy dùng chức năng thay file."), frappe.PermissionError)
        if managed(self) and not cint(self.is_private):
            frappe.throw(_("File tài liệu phải là private."), frappe.PermissionError)
        check_aliases(self)
        parent = getattr(super(), "before_validate", None)
        if parent:
            parent()

    def is_downloadable(self):
        return accessible(self) and super().is_downloadable()

    def get_content(self, *args, **kwargs):
        if managed(self) and not self.is_new() and not _binding_write.get() and not _cleanup.get():
            if not accessible(self):
                frappe.throw(_("Bạn không có quyền tải file này."), frappe.PermissionError)
        return super().get_content(*args, **kwargs)

    def on_trash(self):
        # Native delete_doc removes the parent before remove_all(File). Permit
        # that cleanup; referenced files are still protected by native Link checks.
        if managed(self) and not _cleanup.get() and frappe.db.exists(BINDING, self.attached_to_name):
            frappe.throw(_("Hãy thay hoặc xóa bản ghi file tài liệu thay vì xóa File trực tiếp."), frappe.PermissionError)
        super().on_trash()


def file_permission(doc, user=None, ptype=None, **kwargs):
    if not managed(doc):
        return True
    if ptype in ("read", "select", "print", "export"):
        return accessible(doc, user)
    if _binding_write.get() or _cleanup.get():
        return True
    return False


def validate_file_share(doc, method=None):
    if doc.share_doctype == "File":
        file = frappe.get_doc("File", doc.share_name)
        if managed(file):
            frappe.throw(_("Hãy Share bản ghi Learning Resource File, không Share File gốc."), frappe.PermissionError)


@frappe.whitelist()
def zip_files(files):
    from frappe.core.api.file import zip_files as native_zip
    names = frappe.parse_json(files) if isinstance(files, str) else files
    if not isinstance(names, list) or any(not isinstance(n, str) for n in names):
        frappe.throw(_("Danh sách file không hợp lệ."))
    for name in names:
        file = frappe.get_doc("File", name)
        if managed(file) and not accessible(file):
            frappe.throw(_("Bạn không có quyền tải một hoặc nhiều file."), frappe.PermissionError)
    return native_zip(frappe.as_json(names))


def cleanup_obsolete(file_name):
    """Internal after-commit job; native File deletion preserves referenced blobs."""
    if not frappe.db.exists("File", file_name):
        return
    file = frappe.get_doc("File", file_name)
    if not managed(file) or frappe.db.exists(BINDING, {"file": file_name}):
        return
    original_user = frappe.session.user
    token = _cleanup.set(True)
    try:
        frappe.set_user("Administrator")
        frappe.delete_doc("File", file_name)
    except frappe.LinkExistsError:
        frappe.logger("ling_resources").warning("Obsolete resource File kept because another document references it")
    finally:
        frappe.set_user(original_user)
        _cleanup.reset(token)
