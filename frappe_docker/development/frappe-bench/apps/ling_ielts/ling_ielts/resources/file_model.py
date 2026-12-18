"""Resource attachment metadata and publication invariants."""
import frappe
from frappe import _
from frappe.model.document import Document

from ling_ielts.resources.model import ResourceCatalog, enabled
from ling_ielts.resources.file_security import BINDING, _binding_write, binding_access


def lock_resource(name):
    return frappe.get_doc("Learning Resource", name, for_update=True)


def validate_publication(resource, exclude=None, replacement=None):
    if not frappe.db.exists(resource.resource_kind, {"resource": resource.name}):
        frappe.throw(_("Hãy tạo bản ghi Learning Material hoặc Assessment Resource phù hợp trước khi xuất bản."))
    rows = frappe.get_all(BINDING, filters={"resource": resource.name}, fields=["name", "file", "file_role"])
    rows = [r for r in rows if r.name != exclude]
    if replacement:
        rows.append(replacement)
    mains = 0
    for row in rows:
        role = frappe.get_doc("Learning Resource File Role", row.file_role)
        if not role.enabled:
            frappe.throw(_("Vai trò file đã bị vô hiệu hóa."))
        if not row.file:
            frappe.throw(_("Hãy tải file cho tất cả bản ghi đính kèm trước khi xuất bản."))
        file = frappe.get_doc("File", row.file)
        if (not file.is_private or file.attached_to_doctype != BINDING or
                file.attached_to_name != row.name or not file.exists_on_disk()):
            frappe.throw(_("File đính kèm không hợp lệ hoặc không còn trên ổ đĩa."))
        mains += int(bool(role.is_main_material))
    if not mains:
        frappe.throw(_("Tài liệu cần ít nhất một Main Material trước khi xuất bản."))


class ResourceFile(Document):
    def before_insert(self):
        resource = lock_resource(self.resource)
        resource.check_permission("write")
        self.owner = resource.owner

    def validate(self):
        from ling_ielts.resources.file_policy import policy
        resource = lock_resource(self.resource)
        resource.check_permission("write")
        self.owner = resource.owner
        if not binding_access(self, write=True):
            frappe.throw(_("Bạn không có quyền quản lý file của tài liệu này."), frappe.PermissionError)
        previous = self.get_doc_before_save()
        if previous and previous.resource != self.resource:
            frappe.throw(_("Không thể chuyển bản ghi file sang tài liệu khác."))
        if (self.file or (previous and previous.file)) and self.has_value_changed("file") and not _binding_write.get():
            frappe.throw(_("Hãy dùng chức năng Tải lên / Thay file."), frappe.PermissionError)
        enabled("Learning Resource File Role", self.file_role)
        if self.display_order is not None and self.display_order < 0:
            frappe.throw(_("Thứ tự file không được âm."))
        if self.is_new() and frappe.db.count(BINDING, {"resource": self.resource}) >= policy().max_attachments:
            frappe.throw(_("Đã đạt số file tối đa của tài liệu."))
        if self.file:
            file = frappe.get_doc("File", self.file)
            if not file.is_private or file.attached_to_doctype != BINDING or file.attached_to_name != self.name:
                frappe.throw(_("File không thuộc bản ghi đính kèm này."), frappe.PermissionError)
            self.file_name = file.file_name
        else:
            self.file_name = None
        if resource.status == "Published":
            validate_publication(resource, exclude=self.name, replacement=self)

    def on_trash(self):
        from ling_ielts.resources.deletion import deleting
        resource = lock_resource(self.resource)
        resource.check_permission("write")
        if resource.status == "Published" and not deleting.get():
            validate_publication(resource, exclude=self.name)
        if self.file:
            frappe.enqueue("ling_ielts.resources.file_security.cleanup_obsolete", file_name=self.file,
                enqueue_after_commit=True, queue="short")


class FileRole(ResourceCatalog):
    def validate(self):
        super().validate()
        if self.is_main_material and self.is_answer_key:
            frappe.throw(_("Một vai trò không thể vừa là Main Material vừa là Answer Key."))
        previous = self.get_doc_before_save()
        if previous and any(self.get(k) != previous.get(k) for k in ("enabled", "is_main_material", "is_answer_key")):
            if frappe.db.exists(BINDING, {"file_role": self.name}):
                frappe.throw(_("Không thể đổi ý nghĩa hoặc tắt vai trò file đang được sử dụng."))


class ResourceSettings(Document):
    def validate(self):
        from ling_ielts.resources.file_policy import MIME, lines
        if not self.max_file_size_mb or self.max_file_size_mb < 1 or not self.max_attachments or self.max_attachments < 1:
            frappe.throw(_("Giới hạn dung lượng và số file phải lớn hơn 0."))
        if not lines(self.allowed_extensions) or not lines(self.allowed_extensions) <= set(MIME):
            frappe.throw(_("Danh sách đuôi file chứa định dạng chưa được hỗ trợ an toàn."))
        if not lines(self.allowed_mime_types) or not lines(self.allowed_mime_types) <= set(MIME.values()):
            frappe.throw(_("Danh sách MIME chứa kiểu chưa được hỗ trợ."))
        if self.embedding_model and self.embedding_model != "gemini-embedding-001" or self.embedding_dimension and self.embedding_dimension != 768:
            frappe.throw("Model/dimension phải khớp migration vector; thay đổi cần migration và re-embed.")
        if not 1 <= (self.search_default_limit or 10) <= (self.search_max_limit or 50) <= 200:
            frappe.throw("Giới hạn tìm kiếm phải thỏa 1 ≤ mặc định ≤ tối đa ≤ 200.")
        distance = self.get("search_max_distance")
        if distance is not None and not 0 <= float(distance) <= 2:
            frappe.throw("Ngưỡng distance semantic phải trong khoảng 0–2.")


def has_permission(doc, user=None, ptype=None, **kwargs):
    if doc and ptype == "share" and doc.resource:
        from ling_ielts.resources.sharing import can_share_answer_key, is_answer_key_binding, root_document
        if is_answer_key_binding(doc) and can_share_answer_key(root_document(doc), user):
            return True
    return bool(doc and doc.resource and binding_access(doc, user, write=ptype not in ("read", "select", "print")))


def query_conditions(user=None):
    from ling_ielts.resources.sharing import condition_for
    return condition_for(BINDING, user or frappe.session.user)
