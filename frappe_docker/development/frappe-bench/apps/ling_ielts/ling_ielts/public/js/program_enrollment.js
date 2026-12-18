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
        frm.toggle_display("school_house", false);
        ling_enrollment_actions(frm);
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

async function ling_enrollment_actions(frm) {
    if (frm.is_new() || frm.doc.docstatus === 2 || !frappe.model.can_read("Fee Structure")) return;
    const doc = frm.doc;
    const seq = frm._billing_seq = (frm._billing_seq || 0) + 1;
    const {message} = await frappe.call({
        method: "ling_ielts.enrollment_fees.billing_options",
        args: {enrollment: doc.name}
    });
    if (!message || frm.doc !== doc || seq !== frm._billing_seq) return;
    const {structures, fees} = message;
    function button(label, callback) {
        frm.add_custom_button(__(label), () => {
            if (frm.is_dirty()) return frappe.msgprint(__("Hãy lưu ghi danh trước khi tiếp tục."));
            callback();
        });
    }
    function choose(rows, action) {
        if (rows.length === 1) return action(rows[0].name);
        frappe.prompt({
            fieldname: "structure", label: __("Biểu phí"), fieldtype: "Select", reqd: 1,
            options: ["", ...rows.map(row => ({
                value: row.name,
                label: [row.company, format_currency(row.total_amount), row.name,
                    row.docstatus ? __("Đã xác nhận") : __("Nháp")].join(" · ")
            }))]
        }, values => action(values.structure), __("Chọn biểu phí"));
    }
    if (structures.length) {
        button("Xem biểu phí", () => choose(structures, name => frappe.set_route("Form", "Fee Structure", name)));
    } else if (frappe.model.can_create("Fee Structure")) {
        button("Tạo biểu phí", () => frappe.new_doc("Fee Structure", {
            program: doc.program, academic_year: doc.academic_year,
            academic_term: doc.academic_term, student_category: doc.student_category
        }));
    }
    if (fees.length) {
        const tuition = fees.some(row => !row.custom_ling_transfer_request);
        button(tuition ? "Xem phiếu học phí" : "Xem phiếu phụ thu", () => {
            if (fees.length === 1) return frappe.set_route("Form", "Fees", fees[0].name);
            frappe.set_route("List", "Fees", {program_enrollment: doc.name, docstatus: ["<", 2]});
        });
        return;
    }
    const approved = structures.filter(row => row.docstatus === 1);
    if (doc.docstatus === 1 && approved.length && frappe.model.can_create("Fees") && frappe.model.can_read("Fees")) {
        button("Tạo phiếu học phí", () => choose(approved, structure => {
            frappe.model.open_mapped_doc({
                method: "ling_ielts.enrollment_fees.make_tuition", frm, args: {structure}
            });
        }));
    }
}
