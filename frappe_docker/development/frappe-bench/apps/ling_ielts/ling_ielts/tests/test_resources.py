"""Resource model tests run against real Frappe documents and native DocShare."""
import frappe
from frappe.tests import IntegrationTestCase
from ling_ielts.patches.resource_catalogs import execute


class TestResources(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.savepoint("resource_model_test")
        execute()

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="resource_model_test")
        super().tearDown()

    def resource(self, **values):
        return frappe.get_doc(dict(doctype="Learning Resource", title="Resource test",
            resource_type="Learning Material", sharing_scope="Center-wide", **values))

    def test_composition_and_idempotent_catalogs(self):
        execute()
        resource = self.resource().insert()
        self.assertEqual(resource.resource_kind, "Learning Material")
        material = frappe.get_doc(dict(doctype="Learning Material", resource=resource.name,
            material_type="Lesson")).insert()
        self.assertEqual(material.resource, resource.name)
        wrong = frappe.get_doc(dict(doctype="Assessment Resource", resource=resource.name,
            assessment_type="Mock Test"))
        with self.assertRaises(frappe.ValidationError):
            wrong.insert()

    def test_publication_is_fail_closed(self):
        with self.assertRaises(frappe.ValidationError):
            self.resource(status="Published").insert()

    def test_course_scope_requires_relationship(self):
        resource = self.resource()
        resource.sharing_scope = "Course-specific"
        with self.assertRaises(frappe.ValidationError):
            resource.insert()

    def test_duplicate_skills_rejected(self):
        resource = self.resource()
        for _ in range(2):
            resource.append("skills", {"skill": "Listening"})
        with self.assertRaises(frappe.ValidationError):
            resource.insert()

    def test_disabled_category_rejected(self):
        catalog = frappe.get_doc(dict(doctype="Learning Material Type", type_name="Disabled test", enabled=0)).insert()
        resource = self.resource().insert()
        with self.assertRaises(frappe.ValidationError):
            frappe.get_doc(dict(doctype="Learning Material", resource=resource.name,
                material_type=catalog.name)).insert()

    def test_kind_cannot_change_after_composition(self):
        resource = self.resource().insert()
        frappe.get_doc(dict(doctype="Learning Material", resource=resource.name, material_type="Lesson")).insert()
        resource.resource_type = "Assessment Resource"
        with self.assertRaises(frappe.ValidationError):
            resource.save()

    def user(self, prefix, role):
        name = prefix + "@resource-tests.invalid"
        if not frappe.db.exists("User", name):
            frappe.get_doc(dict(doctype="User", email=name, first_name=prefix,
                send_welcome_email=0, roles=[{"role": role}])).insert()
        return name

    def test_teacher_ownership_and_native_share(self):
        from frappe.share import add_docshare
        first = self.user("resource-teacher-a", "Instructor")
        second = self.user("resource-teacher-b", "Instructor")
        frappe.set_user(first)
        resource = self.resource().insert()
        self.assertTrue(frappe.has_permission(resource.doctype, "share", doc=resource))
        frappe.set_user(second)
        self.assertFalse(frappe.has_permission(resource.doctype, "write", doc=resource))
        with self.assertRaises(frappe.PermissionError):
            add_docshare(resource.doctype, resource.name, user=first)
        self.assertNotIn(resource.name, frappe.get_list(resource.doctype, pluck="name"))

    def test_native_share_cannot_expose_draft_to_learner(self):
        from frappe.share import add_docshare
        learner = self.user("resource-learner", "Student")
        resource = self.resource().insert()
        with self.assertRaises(frappe.PermissionError):
            add_docshare(resource.doctype, resource.name, user=learner)
        frappe.set_user(learner)
        self.assertFalse(frappe.has_permission(resource.doctype, "read", doc=resource))
        self.assertNotIn(resource.name, frappe.get_list(resource.doctype, pluck="name"))

    def test_native_share_manager_read_and_revoke(self):
        from frappe.share import add_docshare, set_docshare_permission
        recipient = self.user("resource-manager", "Education Manager")
        teacher = self.user("resource-owner", "Instructor")
        frappe.set_user(teacher)
        resource = self.resource().insert()
        share = add_docshare(resource.doctype, resource.name, user=recipient)
        self.assertEqual(share.read, 1)
        self.assertEqual(share.write, 0)
        set_docshare_permission(resource.doctype, resource.name, recipient, "read", 0)
        self.assertFalse(frappe.db.exists("DocShare", share.name))

    def test_native_share_no_everyone_or_elevated_grants(self):
        from frappe.share import add_docshare
        recipient = self.user("resource-manager", "Education Manager")
        resource = self.resource().insert()
        with self.assertRaises(frappe.PermissionError):
            add_docshare(resource.doctype, resource.name, user=recipient, everyone=1)
        with self.assertRaises(frappe.PermissionError):
            add_docshare(resource.doctype, resource.name, user=recipient, write=1)
