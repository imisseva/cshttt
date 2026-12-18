# Copyright (c) 2026, Frappe Technologies and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, today
from ling_ielts.transfer_checks import refresh_transfer_checks
from ling_ielts.transfer_credit import quote, QUOTE_FIELDS
from ling_ielts.role_access import persona
from ling_ielts.ling_ielts.doctype.transfer_refund_request.transfer_refund_request import request_refund, void_refund


class LevelTransferRequest(Document):
    def _validate_decision(self):
        previous = self.get_doc_before_save()
        if not previous:
            if self.status != "Chờ duyệt" or self.rejection_reason:
                frappe.throw(_("Đề xuất mới phải chờ học viên phản hồi."))
            return
        if previous.status != "Chờ duyệt":
            locked = ("student", "current_program", "new_program", "current_student_group",
                      "new_student_group", "current_fee", "new_fee", "status", "rejection_reason")
            if any(self.has_value_changed(field) for field in locked):
                frappe.throw(_("Học viên đã phản hồi. Hãy lập đề xuất mới nếu cần thay đổi."), frappe.PermissionError)
            return
        if self.status == "Chờ duyệt" and not self.rejection_reason:
            return
        # role_access also restricts student writes to their own pending proposal.
        if persona() != "student" or self.status not in ("Học viên đồng ý", "Học viên từ chối"):
            frappe.throw(_("Chỉ học viên được phản hồi đề xuất chuyển cấp."), frappe.PermissionError)
        if self.status == "Học viên từ chối" and not (self.rejection_reason or "").strip():
            frappe.throw(_("Vui lòng nhập lý do từ chối."))
        if self.status == "Học viên đồng ý" and self.rejection_reason:
            frappe.throw(_("Không thể đồng ý khi có lý do từ chối."))

    @frappe.whitelist()
    def preview_credit(self):
        self.check_permission("create" if self.is_new() else "write")
        if persona() not in ("teacher", "manager") or self.docstatus:
            frappe.throw("Không có quyền tính lại học phí.", frappe.PermissionError)
        if persona() == "teacher" and not self.student:
            frappe.throw(_("Hãy chọn học viên trước khi tính học phí."))
        values = quote(self, autofill=not self.fees_doc)
        if persona() == "teacher":
            for side in ("current", "new"):
                values.pop(f"{side}_fee_structure", None)
        return values

    @frappe.whitelist()
    def refresh_checks(self):
        self.check_permission("create" if self.is_new() else "write")
        if persona() not in ("teacher", "manager") or not self.student:
            frappe.throw(_("Chỉ giáo viên hoặc quản lý được kiểm tra học viên đã chọn."))
        if self.docstatus != 0:
            frappe.throw(_("Chỉ kiểm tra lại yêu cầu nháp."))
        return refresh_transfer_checks(self)

    @frappe.whitelist()
    def create_surcharge_invoice(self):
        if self.is_new():
            frappe.throw(_("Hãy lưu yêu cầu trước khi tạo phụ thu."))
        self.check_permission("write")
        if not frappe.has_permission("Fees", "create"):
            frappe.throw(_("Bạn chưa có quyền lập phiếu học phí."), frappe.PermissionError)
        frappe.db.sql("SELECT name FROM `tabLevel Transfer Request` WHERE name=%s FOR UPDATE", self.name)
        self.reload()
        if self.docstatus != 0 or self.rejection_reason or self.status not in ("Học viên đồng ý", "Đã thanh toán phụ thu"):
            frappe.throw(_("Chỉ lập phụ thu cho yêu cầu nháp đã được học viên đồng ý."))
        refresh_transfer_checks(self)
        if self.fees_doc:
            fee = frappe.get_doc("Fees", self.fees_doc)
            if fee.docstatus == 2:
                frappe.throw(_("Phiếu phụ thu đã hủy. Hãy xử lý yêu cầu trước khi lập lại."))
            if not self.additional_fee or flt(fee.grand_total) != self.additional_fee:
                frappe.throw("Chênh lệch đã thay đổi. Hãy đối chiếu phiếu phụ thu trước khi tiếp tục.")
            return fee.name
        if flt(self.additional_fee) <= 0:
            frappe.throw(_("Yêu cầu này không phát sinh phụ thu."))
        fee_name = self._create_additional_fee_doc()
        self.db_set({**{k: self.get(k) for k in QUOTE_FIELDS}, "fees_doc": fee_name})
        return fee_name

    def before_validate(self):
        if self.current_student_group and not self.current_program:
            self.current_program = frappe.db.get_value("Student Group", self.current_student_group, "program")
        if self.new_student_group and not self.new_program:
            self.new_program = frappe.db.get_value("Student Group", self.new_student_group, "program")

    def validate(self):
        self._validate_decision()
        if flt(self.current_fee) < 0 or flt(self.new_fee) < flt(self.current_fee):
            frappe.throw("Học phí không được âm và học phí cấp mới không được thấp hơn cấp cũ (BR-TR-08).")
        # A student can only accept/reject the saved proposal, never reprice it.
        if persona() == "student" or self.status == "Học viên từ chối":
            return
        if self.fees_doc and self.has_value_changed("fees_doc"):
            frappe.throw("Chỉ được lập phiếu qua nút Tạo phiếu phụ thu.")
        previous = self.get_doc_before_save()
        if previous and previous.fees_doc and any(self.has_value_changed(k) for k in
                ("student", "current_student_group", "new_student_group", "current_fee", "new_fee", "company", "fees_doc")):
            frappe.throw("Không thể đổi lớp, học phí hoặc phiếu sau khi lập phụ thu.")
        values = quote(self, strict=bool(self.fees_doc), autofill=persona() == "teacher" and not self.fees_doc)
        self.update(values)
        if self.fees_doc:
            fee = frappe.get_doc("Fees", self.fees_doc)
            if fee.docstatus == 2 or not self.additional_fee or flt(fee.grand_total) != self.additional_fee:
                frappe.throw("Phụ thu đã thay đổi hoặc phiếu đã hủy. Cần đối chiếu phiếu trước khi tiếp tục.")

    def before_submit(self):
        if not set(frappe.get_roles()).intersection({"System Manager", "Education Manager"}):
            frappe.throw(_("Quản lý giáo dục mới được xác nhận chuyển lớp."), frappe.PermissionError)
        refresh_transfer_checks(self)
        if self.status == "Học viên từ chối":
            frappe.throw(
                _("Không thể Submit đề xuất khi học viên đã từ chối chuyển cấp (BR-TR-04).")
            )
        if self.rejection_reason or self.status not in ("Học viên đồng ý", "Đã thanh toán phụ thu"):
            frappe.throw(_("Cần học viên đồng ý trước khi xác nhận chuyển lớp."))
        if self.current_student_group and self.new_student_group and self.current_student_group == self.new_student_group:
            frappe.throw(_("Lớp mới dự kiến phải khác lớp hiện tại."))
        if self.new_student_group and self.new_program:
            group_program = frappe.db.get_value("Student Group", self.new_student_group, "program")
            if group_program and group_program != self.new_program:
                frappe.throw(
                    _("Lớp mới {0} đang thuộc Program '{1}', không khớp với cấp độ mới '{2}'.").format(
                        self.new_student_group, group_program, self.new_program
                    )
                )

    def after_insert(self):
        if self.status == "Chờ duyệt":
            from ling_ielts.class_notices import transfer
            transfer(self)

    def on_submit(self):
        # Never move a student merely because a surcharge invoice was created.
        if flt(self.additional_fee) > 0:
            if not self.fees_doc:
                frappe.throw(_("Hãy lập và thanh toán phiếu phụ thu trước khi chuyển lớp (BR-TR-07)."))
            fee = frappe.get_doc("Fees", self.fees_doc)
            if (fee.docstatus != 1 or fee.student != self.student
                    or fee.program != self.new_program
                    or fee.company != self._get_company()
                    or getattr(fee, "custom_ling_transfer_request", None) != self.name
                    or flt(fee.grand_total) != flt(self.additional_fee)
                    or flt(fee.outstanding_amount) > 0):
                frappe.throw(_("Phiếu phụ thu phải đúng học viên, cấp mới, đủ số tiền và đã thanh toán hết (BR-TR-07)."))
        self._transfer_student_groups()
        self.db_set("status", "Hoàn tất chuyển lớp")
        from ling_ielts.class_notices import transfer
        transfer(self, completed=True)
        if flt(getattr(self, "surplus_credit", 0)) > 0:
            request_refund(self)

    def on_cancel(self):
        void_refund(self.name)
        if self.fees_doc and frappe.db.exists("Fees", self.fees_doc):
            fee = frappe.get_doc("Fees", self.fees_doc)
            if fee.docstatus == 1 and flt(fee.outstanding_amount) == flt(fee.grand_total):
                fee.flags.ignore_permissions = True
                fee.cancel()

        self._revert_student_groups()

    def _get_company(self):
        company = (
            self.get("company")
            or frappe.defaults.get_defaults().get("company")
            or frappe.db.get_single_value("Global Defaults", "default_company")
        )
        if not company:
            companies = frappe.get_all("Company", pluck="name", limit_page_length=2)
            if len(companies) > 1:
                frappe.throw(_("Có nhiều Company. Hãy chọn Company thu phụ thu trên yêu cầu chuyển cấp."))
            company = companies[0] if companies else None
        if not company:
            frappe.throw(_("Chưa cấu hình Company mặc định trong hệ thống để tạo phiếu Fees."))
        return company

    def _get_academic_context(self):
        academic_year = None
        academic_term = None
        for group_name in (self.new_student_group, self.current_student_group):
            if group_name and frappe.db.exists("Student Group", group_name):
                grp = frappe.db.get_value(
                    "Student Group", group_name, ["academic_year", "academic_term"], as_dict=True
                )
                if grp:
                    academic_year = academic_year or grp.academic_year
                    academic_term = academic_term or grp.academic_term

        if not academic_year:
            enrollments = frappe.get_all(
                "Program Enrollment",
                filters={"student": self.student, "docstatus": 1},
                fields=["academic_year", "academic_term"],
                order_by="creation desc",
                limit_page_length=1,
            )
            if enrollments:
                academic_year = enrollments[0].academic_year
                academic_term = academic_term or enrollments[0].academic_term

        if not academic_year:
            years = frappe.get_all("Academic Year", pluck="name", order_by="creation desc", limit_page_length=1)
            academic_year = years[0] if years else None

        return academic_year, academic_term

    def _get_or_create_program_enrollment(self, academic_year, academic_term):
        existing = frappe.get_all(
            "Program Enrollment",
            filters={"student": self.student, "program": self.new_program, "docstatus": 1},
            pluck="name",
            order_by="creation desc",
            limit_page_length=1,
        )
        if existing:
            return existing[0]

        if not academic_year:
            any_enr = frappe.get_all(
                "Program Enrollment",
                filters={"student": self.student, "docstatus": 1},
                pluck="name",
                order_by="creation desc",
                limit_page_length=1,
            )
            if any_enr:
                return any_enr[0]
            frappe.throw(_("Không tìm thấy Academic Year để tạo Program Enrollment cho học viên."))

        enrollment = frappe.get_doc(
            {
                "doctype": "Program Enrollment",
                "student": self.student,
                "program": self.new_program,
                "academic_year": academic_year,
                "academic_term": academic_term,
                "enrollment_date": today(),
            }
        )
        enrollment.insert(ignore_permissions=True)
        enrollment.submit()
        return enrollment.name

    def _get_fee_category(self):
        if frappe.db.exists("Fee Category", "Phụ thu chuyển cấp"):
            return "Phụ thu chuyển cấp"
        if frappe.db.exists("Fee Category", "Học phí"):
            return "Học phí"
        categories = frappe.get_all("Fee Category", pluck="name", limit_page_length=1)
        if categories:
            return categories[0]
        cat = frappe.get_doc({"doctype": "Fee Category", "category_name": "Phụ thu chuyển cấp"})
        cat.insert(ignore_permissions=True)
        return cat.name

    def _get_fee_structure(self):
        receivable = frappe.db.get_value("Company", self._get_company(), "default_receivable_account")
        if self.get("new_fee_structure"):
            fs = frappe.db.get_value(
                "Fee Structure",
                self.new_fee_structure,
                ["name", "docstatus", "program", "receivable_account"],
                as_dict=True,
            )
            if fs and fs.docstatus == 1 and fs.program == self.new_program and fs.receivable_account == receivable:
                return fs.name
        for filters in (
            {"program": self.new_program, "docstatus": 1},
            {"program": self.current_program, "docstatus": 1},
            {"docstatus": 1},
        ):
            structures = frappe.get_all("Fee Structure", filters={**filters, "receivable_account": receivable}, pluck="name", limit_page_length=1)
            if structures:
                return structures[0]
        return None

    def _create_additional_fee_doc(self):
        company = self._get_company()
        academic_year, academic_term = self._get_academic_context()
        program_enrollment = self._get_or_create_program_enrollment(academic_year, academic_term)
        fee_category = self._get_fee_category()
        fee_structure = self._get_fee_structure()

        fee = frappe.get_doc(
            {
                "doctype": "Fees",
                "custom_ling_transfer_request": self.name,
                "student": self.student,
                "company": company,
                "posting_date": today(),
                "due_date": today(),
                "program_enrollment": program_enrollment,
                "program": self.new_program,
                "academic_year": academic_year,
                "academic_term": academic_term,
                "fee_structure": fee_structure,
                "components": [
                    {
                        "fees_category": fee_category,
                        "amount": flt(self.additional_fee),
                        "description": _("Phụ thu chuyển cấp từ {0} sang {1} ({2})").format(
                            self.current_program, self.new_program, self.name
                        ),
                    }
                ],
            }
        )
        if not fee_structure:
            fee.flags.ignore_mandatory = True
        fee.insert(ignore_permissions=True)
        fee.submit()
        return fee.name

    def _transfer_student_groups(self):
        if self.current_student_group and frappe.db.exists("Student Group", self.current_student_group):
            old_group = frappe.get_doc("Student Group", self.current_student_group)
            kept_rows = [row for row in old_group.students if row.student != self.student]
            if len(kept_rows) != len(old_group.students):
                old_group.students = kept_rows
                for idx, row in enumerate(old_group.students, start=1):
                    row.idx = idx
                old_group.flags.skip_ling_fee_check = True
                old_group.save(ignore_permissions=True)

        if self.new_student_group and frappe.db.exists("Student Group", self.new_student_group):
            new_group = frappe.get_doc("Student Group", self.new_student_group)
            existing_students = {row.student for row in new_group.students if row.student}
            if self.student not in existing_students:
                new_group.append(
                    "students",
                    {
                        "student": self.student,
                        "student_name": self.student_name
                        or frappe.db.get_value("Student", self.student, "student_name"),
                        "active": 1,
                    },
                )
                new_group.flags.skip_ling_fee_check = True
                new_group.save(ignore_permissions=True)

    def _revert_student_groups(self):
        if self.new_student_group and frappe.db.exists("Student Group", self.new_student_group):
            new_group = frappe.get_doc("Student Group", self.new_student_group)
            kept_rows = [row for row in new_group.students if row.student != self.student]
            if len(kept_rows) != len(new_group.students):
                new_group.students = kept_rows
                for idx, row in enumerate(new_group.students, start=1):
                    row.idx = idx
                new_group.flags.skip_ling_fee_check = True
                new_group.save(ignore_permissions=True)

        if self.current_student_group and frappe.db.exists("Student Group", self.current_student_group):
            old_group = frappe.get_doc("Student Group", self.current_student_group)
            existing_students = {row.student for row in old_group.students if row.student}
            if self.student not in existing_students:
                old_group.append(
                    "students",
                    {
                        "student": self.student,
                        "student_name": self.student_name
                        or frappe.db.get_value("Student", self.student, "student_name"),
                        "active": 1,
                    },
                )
                old_group.flags.skip_ling_fee_check = True
                old_group.save(ignore_permissions=True)


@frappe.whitelist()
def get_student_current_placement(student=None):
    """Return active Student Group and Program for a student when creating a transfer request."""
    if not frappe.has_permission("Level Transfer Request", "read"):
        frappe.throw(_("Bạn không có quyền đọc đề xuất chuyển cấp."), frappe.PermissionError)
    if not student:
        return {"current_student_group": "", "current_program": "", "current_upper_band": 0, "active_groups": []}
    if not frappe.has_permission("Student", "read", student):
        frappe.throw(_("Bạn không có quyền xem thông tin học viên này."), frappe.PermissionError)

    return _student_placement(student)


def _student_placement(student):
    """Internal lookup. Callers must authorize the student first."""
    group_names = frappe.get_all(
        "Student Group Student",
        filters={"parenttype": "Student Group", "student": student, "active": 1},
        pluck="parent",
        order_by="modified desc",
        limit_page_length=20,
    )
    current_student_group = ""
    current_program = ""
    active_groups = []
    if group_names:
        groups = frappe.get_all(
            "Student Group",
            filters={"name": ["in", group_names], "disabled": 0},
            fields=["name", "program"],
            order_by="modified desc",
            limit_page_length=20,
        )
        active_groups = [g.name for g in groups]
        if groups:
            chosen = next((g for g in groups if g.program), groups[0])
            current_student_group = chosen.name
            current_program = chosen.program or ""

    if not current_program:
        current_program = (
            frappe.db.get_value(
                "Program Enrollment",
                {"student": student, "docstatus": 1},
                "program",
                order_by="enrollment_date desc, creation desc",
            )
            or ""
        )

    current_upper_band = (
        flt(frappe.db.get_value("Program", current_program, "custom_ielts_upper_band"))
        if current_program
        else 0
    )

    return {
        "current_student_group": current_student_group,
        "current_program": current_program,
        "current_upper_band": current_upper_band,
        "active_groups": active_groups,
    }
