frappe.ui.form.on("Assessment Result", {
    refresh(frm) {
        if (frm.doc.docstatus !== 1) return;
        if (!frappe.model.can_create("Level Transfer Request")) return;
        frm.add_custom_button(__("Đề xuất chuyển cấp"), () => {
            frappe.new_doc("Level Transfer Request", {
                student: frm.doc.student,
                current_student_group: frm.doc.student_group,
                current_program: frm.doc.program,
            });
        });
    },
});
