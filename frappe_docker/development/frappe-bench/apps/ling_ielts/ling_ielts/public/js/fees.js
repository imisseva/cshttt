function ling_apply_fees_student_defaults(frm) {
    if (frm.doc.docstatus !== 0 || !frm.doc.student) return;
    const student = frm.doc.student;
    const routeDefaults = frm._ling_route_defaults;
    frm._ling_route_defaults = null;
    frappe.call({
        method: "ling_ielts.ling_ielts.doctype.ielts_placement_test.ielts_placement_test.get_student_placement_defaults",
        args: { student },
        async callback(r) {
            const info = r.message || {};
            if (frm.doc.docstatus !== 0 || frm.doc.student !== student) return;

            const targetEnrollment = (routeDefaults && routeDefaults.program_enrollment) ||
                (!routeDefaults?.program || info.enrolled_program === routeDefaults.program
                    ? info.program_enrollment
                    : "");
            if (targetEnrollment && !frm.doc.program_enrollment) {
                await frm.set_value("program_enrollment", targetEnrollment);
            }

            const targetProgram = (routeDefaults && routeDefaults.program) || info.enrolled_program || info.suggested_program;
            if (targetProgram && !frm.doc.program) {
                await frm.set_value("program", targetProgram);
            }
            if (!frm.doc.academic_year && info.academic_year) {
                await frm.set_value("academic_year", info.academic_year);
            }
            if (!frm.doc.academic_term && info.academic_term) {
                await frm.set_value("academic_term", info.academic_term);
            }
            if (!frm.doc.program_enrollment && info.suggested_program && info.placement_test) {
                frm.set_df_property(
                    "program_enrollment",
                    "description",
                    __("Học viên đã test đầu vào cấp {0} ({1}). Cần tạo & xác nhận Ghi danh khóa học trước.", [
                        info.suggested_program,
                        info.placement_test
                    ])
                );
            }
        }
    });
}

frappe.ui.form.on("Fees", {
    onload(frm) {
        if (frm.is_new() && (frappe.route_options?.program || frappe.route_options?.program_enrollment ||
            frm.doc.program || frm.doc.program_enrollment)) {
            frm._ling_route_defaults = {
                program: frappe.route_options?.program || frm.doc.program || "",
                program_enrollment: frappe.route_options?.program_enrollment || frm.doc.program_enrollment || ""
            };
        }
    },
    setup(frm) {
        frm.set_query("fee_structure", () => ({
            filters: {docstatus: 1, ...(frm.doc.company ? {company: frm.doc.company} : {})}
        }));
    },
    student(frm) {
        if (frm.doc.docstatus !== 0 || !frm.doc.student) return;
        frm._ling_fees_checked = true;
        // Run after Education's student() handler clears program_enrollment/program.
        setTimeout(() => ling_apply_fees_student_defaults(frm), 50);
    },
    refresh(frm) {
        frm.toggle_display("fee_schedule", false);
        if (frm.is_new() && frm.doc.student && !frm.doc.program_enrollment && !frm._ling_fees_checked) {
            frm._ling_fees_checked = true;
            ling_apply_fees_student_defaults(frm);
        }
        if (frm.doc.docstatus === 1 && frm.doc.outstanding_amount > 0) {
            frm.add_custom_button(__("Lập phiếu thu (Student)"), () => {
                frappe.call({method: "ling_ielts.fees_payment.make_fee_payment",
                    args: {fee_name: frm.doc.name}, freeze: true,
                    callback(r) {
                        if (r.message) {
                            const docs = frappe.model.sync(r.message);
                            frappe.set_route("Form", "Payment Entry", docs[0].name);
                        }
                    }
                });
            });
        }
    }
});
