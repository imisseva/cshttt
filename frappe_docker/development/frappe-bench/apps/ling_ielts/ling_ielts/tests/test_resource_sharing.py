"""Real native Share grants, rosters, guardian links and private filesystem tests."""
import io
import uuid

import frappe
from frappe.tests import IntegrationTestCase
from frappe.share import add, set_permission
from ling_ielts.api.resources import replace_content, list_resource_files, get_resource_file, browse_resources, set_resource_share, resource_sharing, answer_key_sharing, share_answer_key, answer_key_permission
from ling_ielts.resources.sharing import has_share


class TestResourceSharing(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.set_user("Administrator")
        frappe.db.savepoint("resource_sharing_test")
        self.files = []
        self.teacher = self.user("share-teacher", "Instructor")
        self.other_teacher = self.user("share-other-teacher", "Instructor")
        self.learner = self.user("share-learner", "Student")
        self.outsider = self.user("share-outsider", "Student")
        self.parent = self.user("share-parent", "Guardian")
        self.unlinked_parent = self.user("share-unlinked-parent", "Guardian")
        self.guardian = frappe.get_doc({"doctype": "Guardian", "guardian_name": "Share parent", "user": self.parent,
            "email_address": self.parent}).insert()
        self.student = self.student_record(self.learner, self.guardian.name)
        self.other_student = self.student_record(self.outsider)
        self.instructor = frappe.get_doc({"doctype": "Instructor", "instructor_name": "Share teacher",
            "custom_email": self.teacher}).insert()
        self.course = frappe.get_doc({"doctype": "Course", "course_name": "Share course " + uuid.uuid4().hex[:8]}).insert()
        self.program = frappe.get_doc({"doctype": "Program", "program_name": "Share program " + uuid.uuid4().hex[:8],
            "courses": [{"course": self.course.name}]}).insert()
        self.year = frappe.get_doc({"doctype": "Academic Year", "academic_year_name": "Share year " + uuid.uuid4().hex[:8],
            "year_start_date": "2026-01-01", "year_end_date": "2026-12-31"}).insert()
        self.group = frappe.get_doc({"doctype": "Student Group", "student_group_name": "Share group " + uuid.uuid4().hex[:8],
            "academic_year": self.year.name, "group_based_on": "Activity", "program": self.program.name,
            "course": self.course.name, "students": [{"student": self.student.name, "active": 1}],
            "instructors": [{"instructor": self.instructor.name}]} )
        # Authorization fixtures only: keep native Education validation, omit
        # unrelated tuition prerequisites using the existing explicit test hook.
        self.group.flags.skip_ling_fee_check = True
        self.group.insert()
        frappe.set_user(self.teacher)
        self.resource = frappe.get_doc({"doctype": "Learning Resource", "title": "Share material",
            "resource_type": "Learning Material", "sharing_scope": "Course-specific",
            "classes": [{"class": self.group.name}]}).insert()
        frappe.get_doc({"doctype": "Learning Material", "resource": self.resource.name, "material_type": "Lesson"}).insert()
        self.main, self.main_file = self.attachment("Main Material")
        self.answer, self.answer_file = self.attachment("Answer Key")
        self.resource.status = "Published"
        self.resource.save()

    def tearDown(self):
        frappe.set_user("Administrator")
        frappe.db.rollback(save_point="resource_sharing_test")
        for file in self.files:
            file.on_rollback()
        super().tearDown()

    def user(self, prefix, role):
        email = prefix + "@resource-tests.invalid"
        return frappe.get_doc({"doctype": "User", "email": email, "first_name": prefix,
            "send_welcome_email": 0, "roles": [{"role": role}]}).insert().name

    def student_record(self, user, guardian=None):
        return frappe.get_doc({"doctype": "Student", "first_name": user.split("@")[0], "user": user,
            "student_email_id": user, "date_of_birth": "2000-01-01", "enabled": 1,
            "guardians": [{"guardian": guardian, "guardian_name": "Share parent"}] if guardian else []}).insert()

    def attachment(self, role):
        from pypdf import PdfWriter
        row = frappe.get_doc({"doctype": "Learning Resource File", "resource": self.resource.name, "file_role": role}).insert()
        writer = PdfWriter(); writer.add_blank_page(width=100, height=100)
        writer.add_metadata({"/Title": uuid.uuid4().hex})
        stream = io.BytesIO(); writer.write(stream)
        result = replace_content(row.name, "share-test.pdf", stream.getvalue())
        file = frappe.get_doc("File", result["name"])
        file.flags.new_file = True
        self.files.append(file)
        row.reload()
        return row, file

    def grant(self, user=None):
        add("Learning Resource", self.resource.name, user=user or self.learner)

    def test_class_membership_grants_read_without_manual_share(self):
        # Thành viên lớp trong `classes` đọc được tài liệu Published mà không cần share tay.
        frappe.set_user(self.learner)
        self.assertTrue(frappe.has_permission("Learning Resource", "read", doc=self.resource))
        self.assertIn(self.resource.name, frappe.get_list("Learning Resource", pluck="name"))
        self.assertEqual(get_resource_file(self.main.name)["file_url"], self.main_file.file_url)
        # Answer Key vẫn cần share riêng trên bản ghi file.
        self.assertNotIn(self.answer.name, frappe.get_list("Learning Resource File", pluck="name"))
        self.assertFalse(self.answer_file.is_downloadable())
        # Phụ huynh của học viên trong lớp cũng đọc được.
        frappe.set_user(self.parent)
        self.assertTrue(self.main_file.is_downloadable())
        # Người ngoài lớp / GV không phân công thì không đọc được.
        frappe.set_user(self.outsider)
        self.assertFalse(frappe.has_permission("Learning Resource", "read", doc=self.resource))
        self.assertNotIn(self.resource.name, frappe.get_list("Learning Resource", pluck="name"))
        frappe.set_user(self.other_teacher)
        self.assertFalse(frappe.has_permission("Learning Resource", "read", doc=self.resource))

    def test_assigned_teacher_reads_via_class_scope_and_leaving_revokes(self):
        frappe.set_user("Administrator")
        second = frappe.get_doc({"doctype": "Instructor", "instructor_name": "Share second " + uuid.uuid4().hex[:8],
            "custom_email": self.other_teacher}).insert()
        self.group.append("instructors", {"instructor": second.name})
        self.group.flags.skip_ling_fee_check = True
        self.group.save()
        frappe.set_user(self.other_teacher)
        self.assertTrue(frappe.has_permission("Learning Resource", "read", doc=self.resource))
        self.assertTrue(self.main_file.is_downloadable())
        # Rời lớp -> mất quyền đọc động (không tạo DocShare rác).
        frappe.set_user("Administrator")
        self.group.reload()
        self.group.students[0].active = 0
        self.group.flags.skip_ling_fee_check = True
        self.group.save()
        frappe.set_user(self.learner)
        self.assertFalse(frappe.has_permission("Learning Resource", "read", doc=self.resource))
        self.assertNotIn(self.resource.name, frappe.get_list("Learning Resource", pluck="name"))

    def test_teacher_recipient_requires_class_assignment(self):
        frappe.set_user(self.teacher)
        with self.assertRaises(frappe.PermissionError):
            self.grant(self.other_teacher)
        frappe.set_user("Administrator")
        second = frappe.get_doc({"doctype": "Instructor", "instructor_name": "Share third " + uuid.uuid4().hex[:8],
            "custom_email": self.other_teacher}).insert()
        self.group.append("instructors", {"instructor": second.name})
        self.group.flags.skip_ling_fee_check = True
        self.group.save()
        frappe.set_user(self.teacher)
        self.grant(self.other_teacher)
        self.assertTrue(has_share("Learning Resource", self.resource.name, self.other_teacher))

    def test_student_parent_share_is_explicit_and_independent(self):
        self.grant()
        frappe.set_user(self.learner)
        self.assertTrue(frappe.has_permission("Learning Resource", "read", doc=self.resource))
        self.assertIn(self.resource.name, [r.name for r in browse_resources()["resources"]])
        self.assertEqual(get_resource_file(self.main.name)["file_url"], self.main_file.file_url)
        self.assertTrue(self.main_file.get_content())
        self.assertEqual([r.name for r in list_resource_files(self.resource.name)["files"]], [self.main.name])
        self.assertNotIn(self.answer.name, frappe.get_list("Learning Resource File", pluck="name"))
        self.assertFalse(self.answer_file.is_downloadable())
        frappe.set_user(self.parent)
        # Phụ huynh của học viên trong lớp đọc được Main Material nhờ tư cách lớp.
        self.assertTrue(self.main_file.is_downloadable())
        self.assertFalse(self.answer_file.is_downloadable())
        frappe.set_user(self.teacher); self.grant(self.parent)
        frappe.set_user(self.parent)
        self.assertTrue(self.main_file.is_downloadable())
        self.assertFalse(self.answer_file.is_downloadable())

    def test_answer_key_requires_parent_and_independent_share(self):
        with self.assertRaises(frappe.PermissionError):
            add("Learning Resource File", self.answer.name, user=self.outsider)
        self.grant()
        add("Learning Resource File", self.answer.name, user=self.learner)
        frappe.set_user(self.learner)
        self.assertTrue(self.answer_file.is_downloadable())
        self.assertEqual(get_resource_file(self.answer.name)["file_url"], self.answer_file.file_url)
        self.assertIn(self.answer.name, [r.name for r in list_resource_files(self.resource.name)["files"]])

    def test_parent_revocation_cascades_file_share(self):
        self.grant(); add("Learning Resource File", self.answer.name, user=self.learner)
        set_permission("Learning Resource", self.resource.name, self.learner, "read", 0)
        self.assertFalse(has_share("Learning Resource File", self.answer.name, self.learner))
        frappe.set_user(self.learner)
        # Vẫn đọc được Main Material nhờ tư cách thành viên lớp (động),
        # nhưng Answer Key đã bị thu hồi share riêng.
        self.assertTrue(self.main_file.is_downloadable())
        self.assertFalse(self.answer_file.is_downloadable())
        self.assertNotIn(self.answer.name, frappe.get_list("Learning Resource File", pluck="name"))

    def test_archive_and_draft_remove_grants_without_resurrection(self):
        self.grant(); add("Learning Resource File", self.answer.name, user=self.learner)
        self.resource.status = "Archived"; self.resource.save()
        self.assertFalse(has_share("Learning Resource", self.resource.name, self.learner))
        frappe.set_user(self.learner)
        self.assertFalse(frappe.has_permission("Learning Resource", "read", doc=self.resource))
        self.assertNotIn(self.resource.name, frappe.get_list("Learning Resource", pluck="name"))
        self.assertFalse(self.answer_file.is_downloadable())
        frappe.set_user(self.teacher)
        self.resource.status = "Published"; self.resource.save()
        self.assertFalse(has_share("Learning Resource", self.resource.name, self.learner))
        self.grant(); self.resource.status = "Draft"; self.resource.save()
        self.assertFalse(has_share("Learning Resource", self.resource.name, self.learner))

    def test_teacher_cannot_share_outside_assignment_or_to_unlinked_guardian(self):
        for user in [self.outsider, self.unlinked_parent]:
            with self.assertRaises(frappe.PermissionError):
                self.grant(user)
        frappe.set_user(self.other_teacher)
        with self.assertRaises(frappe.PermissionError):
            self.grant()

    def test_learner_cannot_write_reshare_or_upload(self):
        self.grant(); frappe.set_user(self.learner)
        for permission in ["write", "create", "delete", "share"]:
            self.assertFalse(frappe.has_permission("Learning Resource", permission, doc=self.resource))
        with self.assertRaises(frappe.PermissionError):
            add("Learning Resource", self.resource.name, user=self.outsider)
        with self.assertRaises(frappe.PermissionError):
            set_resource_share("Learning Resource", self.resource.name, self.outsider)
        with self.assertRaises(frappe.PermissionError):
            replace_content(self.main.name, "bad.pdf", b"%PDF-1.0")

    def test_native_share_rejects_everyone_and_escalation(self):
        for values in [{"everyone": 1}, {"write": 1}, {"share": 1}]:
            with self.assertRaises(frappe.PermissionError):
                add("Learning Resource", self.resource.name, user=self.learner, **values)

    def test_recipient_picker_and_api_are_scoped(self):
        result = resource_sharing("Learning Resource", self.resource.name)
        users = {u.name for u in result["users"]}
        self.assertIn(self.learner, users); self.assertIn(self.parent, users)
        self.assertNotIn(self.outsider, users); self.assertNotIn(self.unlinked_parent, users)
        set_resource_share("Learning Resource", self.resource.name, self.learner)
        set_resource_share("Learning Resource", self.resource.name, self.learner, 0)
        self.assertFalse(has_share("Learning Resource", self.resource.name, self.learner))

    def test_guardian_relationship_removal_revokes_shares(self):
        self.grant(self.parent); add("Learning Resource File", self.answer.name, user=self.parent)
        frappe.set_user("Administrator")
        self.student.reload()
        self.student.set("guardians", []); self.student.save()
        self.assertFalse(has_share("Learning Resource", self.resource.name, self.parent))
        self.assertFalse(has_share("Learning Resource File", self.answer.name, self.parent))
        frappe.set_user(self.parent)
        self.assertFalse(self.main_file.is_downloadable())

    def test_class_roster_changes_do_not_automatically_revoke_manual_share(self):
        self.grant()
        frappe.set_user("Administrator")
        self.group.students[0].active = 0
        self.group.flags.skip_ling_fee_check = True
        self.group.save()
        self.assertTrue(has_share("Learning Resource", self.resource.name, self.learner))
        frappe.set_user(self.learner)
        self.assertTrue(self.main_file.is_downloadable())

    def test_center_wide_grants_all_learners_and_teachers(self):
        self.resource.sharing_scope = "Center-wide"; self.resource.save()
        for user in (self.outsider, self.unlinked_parent, self.other_teacher):
            frappe.set_user(user)
            self.assertTrue(frappe.has_permission("Learning Resource", "read", doc=self.resource))
            self.assertIn(self.resource.name, frappe.get_list("Learning Resource", pluck="name"))
            self.assertTrue(self.main_file.is_downloadable())
        # Giáo viên vẫn chỉ share được trong phạm vi phân công của mình.
        frappe.set_user(self.teacher)
        with self.assertRaises(frappe.PermissionError):
            self.grant(self.outsider)

    def test_course_specific_without_class_uses_program_course_relationship(self):
        frappe.set_user("Administrator")
        self.group.course = None
        self.group.flags.skip_ling_fee_check = True
        self.group.save()
        frappe.set_user(self.teacher)
        self.resource.set("classes", [])
        self.resource.append("courses", {"course": self.course.name})
        self.resource.save()
        self.grant()
        with self.assertRaises(frappe.PermissionError):
            self.grant(self.outsider)

    def test_disabled_learner_revokes_share(self):
        self.grant(); frappe.set_user("Administrator")
        user = frappe.get_doc("User", self.learner); user.enabled = 0; user.save()
        self.assertFalse(has_share("Learning Resource", self.resource.name, self.learner))

    def test_cross_scope_class_assignment_rejected(self):
        frappe.set_user(self.other_teacher)
        with self.assertRaises(frappe.PermissionError):
            frappe.get_doc({"doctype": "Learning Resource", "title": "Not assigned",
                "resource_type": "Learning Material", "sharing_scope": "Course-specific",
                "classes": [{"class": self.group.name}]}).insert()

    def test_share_dispatcher_requires_post_and_uses_native_grant(self):
        from werkzeug.wrappers import Request
        from frappe.handler import execute_cmd
        previous_request = getattr(frappe.local, "request", None)
        previous_form = dict(frappe.form_dict)
        try:
            frappe.form_dict.clear()
            frappe.form_dict.update({"doctype": "Learning Resource", "name": self.resource.name, "user": self.learner})
            frappe.local.request = Request.from_values(method="GET")
            with self.assertRaises(frappe.PermissionError):
                execute_cmd("frappe.share.add")
            # Thu hồi cũng phải POST (kiểm tra ở DocShare on_trash, không override API core).
            frappe.local.request = Request.from_values(method="POST")
            execute_cmd("frappe.share.add")
            self.assertTrue(has_share("Learning Resource", self.resource.name, self.learner))
            frappe.local.request = Request.from_values(method="GET")
            with self.assertRaises(frappe.PermissionError):
                set_permission("Learning Resource", self.resource.name, self.learner, "read", 0)
            self.assertTrue(has_share("Learning Resource", self.resource.name, self.learner))
            frappe.local.request = Request.from_values(method="POST")
            set_permission("Learning Resource", self.resource.name, self.learner, "read", 0)
            self.assertFalse(has_share("Learning Resource", self.resource.name, self.learner))
        finally:
            frappe.local.request = previous_request
            frappe.form_dict.clear()
            frappe.form_dict.update(previous_form)

    def test_student_deletion_revokes_orphan_grant(self):
        self.grant(); frappe.set_user("Administrator")
        self.group.reload()
        self.group.set("students", [])
        self.group.save()
        self.student.reload()
        self.student.delete()
        self.assertFalse(has_share("Learning Resource", self.resource.name, self.learner))

    def test_center_wide_answer_key_opens_automatically(self):
        self.resource.sharing_scope = "Center-wide"; self.resource.save()
        for user in (self.learner, self.outsider, self.parent, self.other_teacher):
            frappe.set_user(user)
            self.assertTrue(self.answer_file.is_downloadable(), user)
            self.assertIn(self.answer.name, [r.name for r in list_resource_files(self.resource.name)["files"]], user)
            self.assertEqual(get_resource_file(self.answer.name)["file_url"], self.answer_file.file_url)

    def test_assigned_teacher_automatically_sees_answer_key(self):
        # GV không phân công: không thấy đáp án Course-specific.
        frappe.set_user(self.other_teacher)
        self.assertFalse(self.answer_file.is_downloadable())
        self.assertNotIn(self.answer.name, frappe.get_list("Learning Resource File", pluck="name"))
        # Phân công vào lớp -> tự thấy đáp án, không cần Share riêng.
        frappe.set_user("Administrator")
        second = frappe.get_doc({"doctype": "Instructor", "instructor_name": "Share answer " + uuid.uuid4().hex[:8],
            "custom_email": self.other_teacher}).insert()
        self.group.append("instructors", {"instructor": second.name})
        self.group.flags.skip_ling_fee_check = True
        self.group.save()
        frappe.set_user(self.other_teacher)
        self.assertTrue(self.answer_file.is_downloadable())
        self.assertIn(self.answer.name, [r.name for r in list_resource_files(self.resource.name)["files"]])
        # Học viên trong lớp vẫn cần cấp đáp án riêng.
        frappe.set_user(self.learner)
        self.assertFalse(self.answer_file.is_downloadable())

    def test_assigned_teacher_can_share_answer_key_but_not_resource(self):
        frappe.set_user("Administrator")
        second = frappe.get_doc({"doctype": "Instructor", "instructor_name": "Share answer key " + uuid.uuid4().hex[:8],
            "custom_email": self.other_teacher}).insert()
        self.group.append("instructors", {"instructor": second.name})
        self.group.flags.skip_ling_fee_check = True
        self.group.save()
        frappe.set_user(self.other_teacher)
        self.assertTrue(answer_key_permission(self.resource.name))
        # Không share được tài liệu chính.
        with self.assertRaises(frappe.PermissionError):
            set_resource_share("Learning Resource", self.resource.name, self.learner)
        # Nhưng share được đáp án cho học viên trong lớp.
        picker = answer_key_sharing(self.resource.name)
        self.assertEqual(picker["files"], [self.answer.name])
        self.assertIn(self.learner, {u.name for u in picker["users"]})
        self.assertNotIn(self.outsider, {u.name for u in picker["users"]})
        # Không tự chia sẻ cho chính mình.
        self.assertNotIn(self.other_teacher, {u.name for u in picker["users"]})
        with self.assertRaises(frappe.PermissionError):
            share_answer_key(self.resource.name, self.other_teacher)
        share_answer_key(self.resource.name, self.learner)
        frappe.set_user(self.learner)
        self.assertTrue(self.answer_file.is_downloadable())
        # Không share được đáp án ra ngoài lớp.
        frappe.set_user(self.other_teacher)
        with self.assertRaises(frappe.PermissionError):
            share_answer_key(self.resource.name, self.outsider)
        share_answer_key(self.resource.name, self.learner, 0)
        frappe.set_user(self.learner)
        self.assertFalse(self.answer_file.is_downloadable())

    def test_unassigned_teacher_cannot_share_answer_key(self):
        frappe.set_user(self.other_teacher)
        self.assertFalse(answer_key_permission(self.resource.name))
        with self.assertRaises(frappe.PermissionError):
            share_answer_key(self.resource.name, self.learner)
        with self.assertRaises(frappe.PermissionError):
            answer_key_sharing(self.resource.name)
        frappe.set_user(self.outsider)
        self.assertFalse(answer_key_permission(self.resource.name))

    def test_answer_key_sharing_api_respects_class_scope(self):
        frappe.set_user(self.teacher)
        with self.assertRaises(frappe.PermissionError):
            share_answer_key(self.resource.name, self.outsider)
        picker = answer_key_sharing(self.resource.name)
        self.assertEqual(picker["files"], [self.answer.name])
        names = {u.name for u in picker["users"]}
        self.assertIn(self.learner, names)
        self.assertNotIn(self.outsider, names)
        self.assertNotIn(self.teacher, names)
        self.assertTrue(all(not u.answer_shared for u in picker["users"]))
        share_answer_key(self.resource.name, self.learner)
        frappe.set_user(self.learner)
        self.assertTrue(self.answer_file.is_downloadable())
        frappe.set_user(self.teacher)
        self.assertTrue({u.name: u.answer_shared for u in answer_key_sharing(self.resource.name)["users"]}[self.learner])
        share_answer_key(self.resource.name, self.learner, 0)
        frappe.set_user(self.learner)
        self.assertFalse(self.answer_file.is_downloadable())
        self.assertNotIn(self.answer.name, frappe.get_list("Learning Resource File", pluck="name"))
