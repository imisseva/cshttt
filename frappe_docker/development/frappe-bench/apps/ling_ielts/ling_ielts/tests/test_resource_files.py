"""Real private File/DocShare/download lifecycle tests; no provider mocks."""
import uuid
import io
from pathlib import Path

import frappe
from frappe.tests import IntegrationTestCase
from ling_ielts.api.resources import replace_content, list_resource_files
from ling_ielts.resources.file_security import accessible, cleanup_obsolete, zip_files
from ling_ielts.resources.file_policy import validate_upload
from ling_ielts.patches.resource_file_catalogs import execute


class TestResourceFiles(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.savepoint("resource_file_test")
        self.files = []
        execute()
        self.resource = frappe.get_doc({"doctype": "Learning Resource", "title": "Attachment test",
            "resource_type": "Learning Material", "sharing_scope": "Center-wide"}).insert()
        self.material = frappe.get_doc({"doctype": "Learning Material", "resource": self.resource.name,
            "material_type": "Lesson"}).insert()

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="resource_file_test")
        for file in self.files:
            file.on_rollback()  # native disk cleanup after DB rollback; no raw unlink
        super().tearDown()

    def pdf(self):
        from pypdf import PdfWriter  # Already installed by Frappe; real PDF fixture.
        writer = PdfWriter()
        writer.add_blank_page(width=100, height=100)
        writer.add_metadata({"/Title": uuid.uuid4().hex})
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    def binding(self, role="Main Material", resource=None):
        return frappe.get_doc({"doctype": "Learning Resource File", "resource": resource or self.resource.name,
            "file_role": role}).insert()

    def upload(self, row, data=None):
        out = replace_content(row.name, "resource-test.pdf", data or self.pdf())
        file = frappe.get_doc("File", out["name"])
        file.flags.new_file = True
        self.files.append(file)
        return file

    def user(self, role):
        email = "resource-file-" + role.lower().replace(" ", "-") + "@resource-tests.invalid"
        if not frappe.db.exists("User", email):
            frappe.get_doc({"doctype": "User", "email": email, "first_name": "File test",
                "send_welcome_email": 0, "roles": [{"role": role}]}).insert()
        return email

    def test_private_main_material_publication_and_multiple_main(self):
        first = self.upload(self.binding())
        self.upload(self.binding())
        self.resource.status = "Published"
        self.resource.save()
        self.assertTrue(first.is_private)
        self.assertTrue(first.file_url.startswith("/private/files/"))
        self.assertTrue(accessible(first))
        self.assertEqual(len(list_resource_files(self.resource.name)["files"]), 2)

    def test_no_main_no_publish_and_last_main_no_delete(self):
        with self.assertRaises(frappe.ValidationError):
            self.resource.status = "Published"
            self.resource.save()
        self.resource.reload()
        row = self.binding()
        self.upload(row)
        self.resource.status = "Published"
        self.resource.save()
        row.reload()
        with self.assertRaises(frappe.ValidationError):
            row.delete()
        with self.assertRaises(frappe.ValidationError):
            self.material.delete()

    def test_empty_attachment_and_role_mutation_blocked(self):
        self.upload(self.binding())
        self.binding("Answer Key")
        self.resource.status = "Published"
        with self.assertRaises(frappe.ValidationError):
            self.resource.save()
        role = frappe.get_doc("Learning Resource File Role", "Main Material")
        role.is_answer_key = 1
        with self.assertRaises(frappe.ValidationError):
            role.save()

    def test_replace_revokes_old_file_and_preserves_current(self):
        from frappe.core.doctype.file.utils import find_file_by_url
        row = self.binding()
        old = self.upload(row)
        new = self.upload(row)
        self.assertNotEqual(old.name, new.name)
        self.assertFalse(accessible(old))
        self.assertIsNone(find_file_by_url(old.file_url))
        self.assertEqual(find_file_by_url(new.file_url).name, new.name)
        cleanup_obsolete(new.name)
        self.assertTrue(frappe.db.exists("File", new.name))
        cleanup_obsolete(old.name)
        self.assertFalse(frappe.db.exists("File", old.name))
        self.assertTrue(Path(new.get_full_path()).exists())

    def test_same_content_is_idempotent(self):
        row = self.binding()
        content = self.pdf()
        first = self.upload(row, content)
        second = replace_content(row.name, "same.pdf", content)
        self.assertEqual(first.name, second["name"])

    def test_public_and_detached_mutations_and_direct_delete_blocked(self):
        file = self.upload(self.binding())
        file.is_private = 0
        with self.assertRaises(frappe.PermissionError):
            file.save()
        file.reload()
        file.attached_to_doctype = None
        file.attached_to_name = None
        with self.assertRaises(frappe.PermissionError):
            file.save()
        file.reload()
        with self.assertRaises(frappe.PermissionError):
            file.delete()

    def test_file_share_cannot_bypass_answer_key(self):
        from frappe.share import add_docshare
        file = self.upload(self.binding("Answer Key"))
        learner = self.user("Student")
        with self.assertRaises(frappe.PermissionError):
            add_docshare("File", file.name, user=learner)
        with self.assertRaises(frappe.PermissionError):
            add_docshare("Learning Resource File", file.attached_to_name, user=learner)
        frappe.set_user(learner)
        self.assertFalse(file.is_downloadable())
        with self.assertRaises(frappe.PermissionError):
            file.get_content()
        with self.assertRaises(frappe.PermissionError):
            zip_files([file.name])

    def test_download_route_and_zip_guard(self):
        from frappe.core.doctype.file.utils import find_file_by_url
        from frappe.utils.response import download_private_file
        from werkzeug.exceptions import Forbidden
        file = self.upload(self.binding("Answer Key"))
        learner = self.user("Student")
        frappe.set_user(learner)
        self.assertIsNone(find_file_by_url(file.file_url))
        with self.assertRaises(Forbidden):
            download_private_file(file.file_url)
        from frappe.core.doctype.file.file import File
        import zipfile
        with zipfile.ZipFile(io.BytesIO(File.zip_files([file.name]))) as archive:
            self.assertEqual(archive.namelist(), [])  # native ZIP skips unreadable files

    def test_duplicate_blob_cannot_create_public_or_other_resource_alias(self):
        content = self.pdf()
        file = self.upload(self.binding("Answer Key"), content)
        for values in ({"content": content, "is_private": 0}, {"file_url": file.file_url, "is_private": 1}):
            with self.assertRaises(frappe.PermissionError):
                frappe.get_doc({"doctype": "File", "file_name": "alias.pdf", **values}).insert()
        row = self.binding()
        with self.assertRaises(frappe.PermissionError):
            self.upload(row, content)

    def test_fake_file_and_unsupported_formats(self):
        for filename, content in (("fake.pdf", b"<script>evil</script>"), ("evil.exe", b"MZ"),
                ("unsafe.zip", b"PK"), ("macro.docm", b"PK"), ("../escape.pdf", self.pdf())):
            with self.assertRaises(frappe.ValidationError):
                validate_upload(filename, content)

    def test_size_and_count_limits(self):
        settings = frappe.get_single("Learning Resource Settings")
        settings.max_file_size_mb = 1
        settings.max_attachments = 1
        settings.save()
        self.binding()
        with self.assertRaises(frappe.ValidationError):
            self.binding()
        with self.assertRaises(frappe.ValidationError):
            validate_upload("large.pdf", b"%PDF-" + b"x" * 1048576)

    def test_unrelated_file_keeps_native_behavior(self):
        from frappe.core.doctype.file.utils import find_file_by_url
        file = frappe.get_doc({"doctype": "File", "file_name": "normal-test.pdf", "content": self.pdf(), "is_private": 1}).insert()
        self.files.append(file)
        self.assertEqual(find_file_by_url(file.file_url).name, file.name)

    def test_untrusted_binding_and_cross_owner_replacement(self):
        row = self.binding()
        file = self.upload(row)
        other = self.binding("Answer Key")
        other.file = file.name
        with self.assertRaises(frappe.PermissionError):
            other.save()
        teacher = self.user("Instructor")
        frappe.set_user(teacher)
        with self.assertRaises(frappe.PermissionError):
            replace_content(row.name, "unauthorized.pdf", self.pdf())

    def test_teacher_can_upload_and_replace_own_attachment(self):
        teacher = self.user("Instructor")
        frappe.set_user(teacher)
        own = frappe.get_doc({"doctype": "Learning Resource", "title": "Teacher material",
            "resource_type": "Learning Material", "sharing_scope": "Center-wide"}).insert()
        row = self.binding(resource=own.name)
        first = self.upload(row)
        second = self.upload(row)
        self.assertFalse(first.is_downloadable())
        self.assertTrue(second.is_downloadable())
        self.assertEqual(len(list_resource_files(own.name)["files"]), 1)

    def test_failed_replacement_preserves_current_file(self):
        row = self.binding()
        original = self.upload(row)
        with self.assertRaises(frappe.ValidationError):
            replace_content(row.name, "bad.pdf", b"not a PDF")
        row.reload()
        self.assertEqual(row.file, original.name)
        self.assertTrue(original.is_downloadable())

    def test_office_macro_container_is_rejected(self):
        import zipfile
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", "<document/>")
            archive.writestr("word/vbaProject.bin", b"macro")
        with self.assertRaises(frappe.ValidationError):
            validate_upload("macro-disguised.docx", out.getvalue())

    def test_draft_binding_delete_uses_native_file_cleanup(self):
        row = self.binding()
        file = self.upload(row)
        row.reload()
        row.delete()
        self.assertFalse(frappe.db.exists("Learning Resource File", row.name))
        self.assertFalse(frappe.db.exists("File", file.name))

    def test_native_multipart_upload_and_private_guard(self):
        from werkzeug.test import EnvironBuilder
        from werkzeug.wrappers import Request
        from frappe.handler import execute_cmd
        row = self.binding()
        data = self.pdf()
        original_form = dict(frappe.form_dict)
        original_request = getattr(frappe.local, "request", None)
        builder = EnvironBuilder(method="POST", data={"file": (io.BytesIO(data), "multipart.pdf")})
        try:
            frappe.local.request = Request(builder.get_environ())
            frappe.form_dict.clear()
            frappe.form_dict.update({"doctype": row.doctype, "docname": row.name,
                "method": "ling_ielts.api.resources.upload_resource_file", "is_private": "0",
                "total_file_size": str(len(data))})
            with self.assertRaises(frappe.PermissionError):
                execute_cmd("upload_file")
            frappe.form_dict.is_private = "1"
            result = execute_cmd("upload_file")
            file = frappe.get_doc("File", result["name"])
            file.flags.new_file = True
            self.files.append(file)
            self.assertTrue(file.is_private)
            row.reload()
            self.assertEqual(row.file, file.name)
        finally:
            frappe.form_dict.clear()
            frappe.form_dict.update(original_form)
            frappe.local.request = original_request
            builder.close()

    def test_ordinary_shared_blob_is_not_deleted(self):
        # Native File deletion safety on ordinary aliases must remain intact.
        original = frappe.get_doc({"doctype": "File", "file_name": "shared-original.pdf", "content": self.pdf(), "is_private": 1}).insert()
        self.files.append(original)
        alias = original.create_attachment_copy("User", "Administrator")
        self.files.append(alias)
        self.assertEqual(original.file_url, alias.file_url)
        original.delete()
        original._delete_file_on_disk()  # same native callback as after_commit
        self.assertTrue(Path(alias.get_full_path()).exists())
