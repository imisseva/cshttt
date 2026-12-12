"""Resource metadata and native sharing restrictions for the current phase."""
import frappe
from frappe import _
from frappe.model.document import Document


def manager(user=None):
    user = user or frappe.session.user
    return user == "Administrator" or bool(
        {"System Manager", "Education Manager"} & set(frappe.get_roles(user))
    )


def enabled(doctype, name):
    if not frappe.db.get_value(doctype, name, "enabled"):
        frappe.throw(_("Category {0} is disabled or missing.").format(name))


class ResourceCatalog(Document):
    def validate(self):
        self.type_name = (self.type_name or "").strip()
        if not self.type_name:
            frappe.throw(_("Category name is required."))
        if self.doctype == "Learning Resource Type" and not self.is_new():
            previous = self.get_doc_before_save()
            if previous and previous.resource_kind != self.resource_kind and frappe.db.exists(
                "Learning Resource", {"resource_type": self.name}
            ):
                frappe.throw(_("Cannot change the kind of a category that is in use."))


class ResourceDocument(Document):
    def on_trash(self):
        from ling_ielts.resources.deletion import deleting
        if frappe.db.exists("DocType", "Plan Resource Item") and frappe.db.exists("Plan Resource Item", {"resource": self.name}):
            frappe.throw("Tài liệu đang được kế hoạch học tham chiếu. Hãy Archive thay vì xóa.", frappe.LinkExistsError)
        token = deleting.set(True)
        try:
            for doctype in ("Learning Resource File", "Learning Material", "Assessment Resource"):
                for name in frappe.get_all(doctype, filters={"resource": self.name}, pluck="name"):
                    frappe.delete_doc(doctype, name)
        finally:
            deleting.reset(token)

    def before_insert(self):
        if not manager():
            self.owner = frappe.session.user

    def validate(self):
        previous = self.get_doc_before_save()
        if previous and previous.owner != self.owner:
            frappe.throw(_("Không đổi chủ sở hữu tài liệu qua form/API thông thường."), frappe.PermissionError)
        if not self.is_new():
            from ling_ielts.resources.file_model import lock_resource
            lock_resource(self.name)
        self.title = (self.title or "").strip()
        if not self.title:
            frappe.throw(_("Resource title is required."))
        enabled("Learning Resource Type", self.resource_type)
        self.resource_kind = frappe.db.get_value("Learning Resource Type", self.resource_type, "resource_kind")
        if self.status == "Published":
            from ling_ielts.resources.file_model import lock_resource, validate_publication
            if not self.is_new():
                lock_resource(self.name)
            validate_publication(self)
        other = "Assessment Resource" if self.resource_kind == "Learning Material" else "Learning Material"
        if not self.is_new() and frappe.db.exists(other, {"resource": self.name}):
            frappe.throw(_("Resource kind conflicts with its existing specialized record."))
        for table, column, target in (
            ("skills", "skill", "Learning Skill"), ("levels", "level", "Program"),
            ("courses", "course", "Course"), ("classes", "class", "Student Group"),
        ):
            values = [row.get(column) for row in self.get(table, [])]
            if len(set(values)) != len(values):
                frappe.throw(_("Duplicate values in {0}.").format(table))
            for value in values:
                if not value or not frappe.db.exists(target, value):
                    frappe.throw(_("Invalid reference in {0}.").format(table))
                if target == "Learning Skill":
                    enabled(target, value)
                elif "Instructor" in frappe.get_roles() and not manager():
                    frappe.get_doc(target, value).check_permission("read")
        if self.sharing_scope == "Course-specific" and not (self.courses or self.classes):
            frappe.throw(_("Select at least one course or class for Course-specific resources."))
        from ling_ielts.resources.sharing import validate_management_scope
        validate_management_scope(self)

    def on_update(self):
        from ling_ielts.resources.sharing import sync_lifecycle
        sync_lifecycle(self)


class ResourceSubtype(Document):
    def before_insert(self):
        self.owner = frappe.get_doc("Learning Resource", self.resource).owner

    def on_trash(self):
        from ling_ielts.resources.deletion import deleting
        from ling_ielts.resources.file_model import lock_resource
        resource = lock_resource(self.resource)
        resource.check_permission("write")
        self.owner = resource.owner
        if resource.status == "Published" and not deleting.get():
            frappe.throw(_("Hãy chuyển tài liệu về Draft trước khi xóa bản ghi chuyên biệt."))

    def validate(self):
        from ling_ielts.resources.file_model import lock_resource
        resource = lock_resource(self.resource)
        resource.check_permission("write")
        self.owner = resource.owner
        if resource.resource_kind != self.doctype:
            frappe.throw(_("The specialized record does not match the resource kind."))
        if not manager() and resource.owner != frappe.session.user:
            frappe.throw(_("Only the resource owner or a manager may manage its specialized record."), frappe.PermissionError)
        field, target = ("material_type", "Learning Material Type") if self.doctype == "Learning Material" else ("assessment_type", "Assessment Type")
        enabled(target, self.get(field))


def has_permission(doc, user=None, ptype=None, **kwargs):
    """Native grants are restricted; invalid DocShare rows are also prevented/pruned."""
    from ling_ielts.resources.sharing import READ, resource_readable, root_document
    user = user or frappe.session.user
    if user == "Guest":
        return False
    if manager(user):
        return True
    if not doc or doc.is_new():
        return "Instructor" in frappe.get_roles(user)
    parent = root_document(doc)
    if "Instructor" in frappe.get_roles(user) and parent.owner == user:
        return True
    return ptype in READ and resource_readable(parent, user)


def query_conditions(user=None, doctype=None):
    from ling_ielts.resources.sharing import condition_for
    return condition_for(doctype or "Learning Resource", user or frappe.session.user)


def validate_share(doc, method=None):
    from ling_ielts.resources.sharing import validate_share as validate_native_share
    validate_native_share(doc, method)
