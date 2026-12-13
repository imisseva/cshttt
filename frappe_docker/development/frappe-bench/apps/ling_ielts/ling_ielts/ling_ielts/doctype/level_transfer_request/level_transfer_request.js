// Copyright (c) 2026, Frappe Technologies and contributors
// For license information, please see license.txt

frappe.ui.form.on("Level Transfer Request", {
    refresh(frm) {
        frm.set_df_property("current_fee", "description",
            __("Học phí theo biểu phí của lớp cũ, không phải số tiền đã đóng."));
        if ((frm.doc.current_student_group && !frm.doc.current_fee) ||
            (frm.doc.new_student_group && !frm.doc.new_fee)) {
            calculate_additional_fee(frm);
        }
        if (frm.doc.docstatus === 1 && frm.doc.surplus_credit > 0 &&
            frappe.model.can_read("Transfer Refund Request")) {
            frm.add_custom_button(__("Xem yêu cầu hoàn tiền"), () =>
                frappe.set_route("List", "Transfer Refund Request", {transfer_request: frm.doc.name}));
        }
        if (frm.is_new() && frm.doc.student && !frm.doc.current_student_group && !frm.doc.current_program) {
            fetch_student_placement(frm);
        }
        if (frm.doc.docstatus === 0) {
            frm.add_custom_button(__("Kiểm tra điều kiện chuyển cấp"), () => {
                frm.call({doc: frm.doc, method: "refresh_checks", freeze: true, callback(r) {
                    if (r.message) {
                        apply_quote(frm, r.message);
                        frappe.msgprint(__("Đã kiểm tra điểm và số buổi. Hãy lưu yêu cầu."));
                    }
                }});
            });
        }
        if (!frm.is_new() && frm.doc.fees_doc) {
            frm.add_custom_button(__("Mở phiếu phụ thu"), () => frappe.set_route("Form", "Fees", frm.doc.fees_doc));
        } else if (!frm.is_new() && frm.doc.docstatus === 0 && frm.doc.additional_fee > 0 && frm.doc.status === "Học viên đồng ý") {
            frm.add_custom_button(__("Tạo phiếu phụ thu"), () => {
                if (frm.is_dirty()) {
                    frappe.msgprint(__("Hãy lưu thay đổi trước khi tạo phụ thu."));
                    return;
                }
                frm.call({doc: frm.doc, method: "create_surcharge_invoice", freeze: true, callback: () => frm.reload_doc()});
            });
        }
    },

    student(frm) {
        fetch_student_placement(frm);
    },

    company(frm) {
        if (!frm.doc.docstatus && !frm.doc.fees_doc) {
            frm.set_value({current_fee: 0, new_fee: 0}).then(() => calculate_additional_fee(frm));
        }
    },

    current_student_group(frm) {
        if (frm.doc.docstatus || frm.doc.fees_doc) return;
        frm.set_value("current_fee", 0);
        const name = frm.doc.current_student_group;
        if (!name) return calculate_additional_fee(frm);
        if (name) {
            frappe.db.get_value("Student Group", frm.doc.current_student_group, "program", (r) => {
                if (r && r.program && name === frm.doc.current_student_group) {
                    frm.set_value("current_program", r.program).then(() => calculate_additional_fee(frm));
                }
            });
        }
    },

    new_student_group(frm) {
        if (frm.doc.docstatus || frm.doc.fees_doc) return;
        frm.set_value("new_fee", 0);
        const name = frm.doc.new_student_group;
        if (!name) return calculate_additional_fee(frm);
        if (name) {
            frappe.db.get_value("Student Group", frm.doc.new_student_group, "program", (r) => {
                if (r && r.program && name === frm.doc.new_student_group) {
                    frm.set_value("new_program", r.program).then(() => calculate_additional_fee(frm));
                }
            });
        }
    },

    current_program(frm) {
        calculate_additional_fee(frm);
    },

    new_program(frm) {
        calculate_additional_fee(frm);
    },

    current_fee(frm) {
        calculate_additional_fee(frm);
    },

    new_fee(frm) {
        calculate_additional_fee(frm);
    }
});

function fetch_student_placement(frm) {
    const student = frm.doc.student;
    if (!frm.doc.student) {
        frm.set_value("current_student_group", "");
        frm.set_value("current_program", "");
        return;
    }
    frappe.call({
        method: "ling_ielts.ling_ielts.doctype.level_transfer_request.level_transfer_request.get_student_current_placement",
        args: { student: frm.doc.student },
        callback(r) {
            if (!r.message || student !== frm.doc.student) return;
            frm.set_value("current_student_group", r.message.current_student_group || "");
            frm.set_value("current_program", r.message.current_program || "");
        }
    });
}

function apply_quote(frm, values) {
    const { evidence, ...fields } = values;
    return frm.set_value(fields);
}

function calculate_additional_fee(frm) {
    clearTimeout(frm.quoteTimer);
    const seq = frm.quoteSeq = (frm.quoteSeq || 0) + 1;
    if (frm.doc.docstatus || frm.doc.fees_doc || !frm.doc.student ||
        !["System Manager", "Education Manager", "Instructor"].some(r => frappe.user.has_role(r))) return;
    const doc = frm.doc;
    frm.quoteTimer = setTimeout(() => {
        if (frm.doc !== doc || doc.docstatus || frm.is_saving) return;
        frm.call({doc, method: "preview_credit", callback(r) {
            if (r.message && frm.doc === doc && seq === frm.quoteSeq && !doc.docstatus) {
                apply_quote(frm, r.message);
            }
        }});
    }, 350);
}
