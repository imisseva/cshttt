function ling_autofill_enrollment_program(frm, forceReplace = false) {
    const student = frm.doc.student;
    if (!student || frm.doc.docstatus !== 0) return;
    if (!forceReplace && frm.doc.program) return;

    frappe.call({
        method: "ling_ielts.ling_ielts.doctype.ielts_placement_test.ielts_placement_test.get_student_placement_defaults",
        args: { student },
        callback(r) {
            const info = r.message;
            if (!info || !info.suggested_program || frm.doc.student !== student || frm.doc.docstatus !== 0) {
                return;
            }
            if (!frm.doc.program || (forceReplace && frm.doc.program === frm._ling_auto_program)) {
                frm._ling_auto_program = info.suggested_program;
                frm.set_value("program", info.suggested_program);
                frm.set_df_property(
                    "program",
                    "description",
                    __("Tự động lấy từ kiểm tra đầu vào ({0}, Band {1}).", [info.placement_test, info.overall_band])
                );
            }
        }
    });
}

frappe.ui.form.on("Program Enrollment", {
    onload(frm) {
        frm._ling_last_student = frm.doc.student || "";
        frm._ling_auto_program = "";
    },

    refresh(frm) {
        if (frm.is_new() && frm.doc.student && !frm.doc.program) {
            ling_autofill_enrollment_program(frm, false);
        }
    },

    student(frm) {
        const current = frm.doc.student || "";
        if (!current) {
            frm._ling_last_student = "";
            return;
        }
        const changedByUser = frm._ling_last_student !== current;
        frm._ling_last_student = current;
        ling_autofill_enrollment_program(frm, changedByUser);
    }
});
