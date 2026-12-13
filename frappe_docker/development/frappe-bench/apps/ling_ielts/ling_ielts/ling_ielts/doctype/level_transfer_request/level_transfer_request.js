// Copyright (c) 2026, Frappe Technologies and contributors
// For license information, please see license.txt

frappe.ui.form.on("Level Transfer Request", {
    refresh(frm) {
        // Tự động tính khi mở form
        calculate_additional_fee(frm);
        if (frm.is_new() && frm.doc.student && !frm.doc.current_student_group && !frm.doc.current_program) {
            fetch_student_placement(frm);
        }
        if (frm.doc.docstatus === 0) {
            frm.add_custom_button(__("Kiểm tra điều kiện chuyển cấp"), () => {
                frm.call({doc: frm.doc, method: "refresh_checks", freeze: true, callback(r) {
                    if (r.message) {
                        frm.set_value("remaining_sessions", r.message.remaining_sessions);
                        frm.set_value("additional_fee", r.message.additional_fee);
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

    current_student_group(frm) {
        if (frm.doc.current_student_group) {
            frappe.db.get_value("Student Group", frm.doc.current_student_group, "program", (r) => {
                if (r && r.program) {
                    frm.set_value("current_program", r.program);
                }
            });
        }
    },

    new_student_group(frm) {
        if (frm.doc.new_student_group) {
            frappe.db.get_value("Student Group", frm.doc.new_student_group, "program", (r) => {
                if (r && r.program) {
                    frm.set_value("new_program", r.program);
                }
            });
        }
    },

    total_sessions(frm) {
        calculate_additional_fee(frm);
    },

    remaining_sessions(frm) {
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
    if (!frm.doc.student) {
        frm.set_value("current_student_group", "");
        frm.set_value("current_program", "");
        return;
    }
    frappe.call({
        method: "ling_ielts.ling_ielts.doctype.level_transfer_request.level_transfer_request.get_student_current_placement",
        args: { student: frm.doc.student },
        callback(r) {
            if (!r.message) return;
            frm.set_value("current_student_group", r.message.current_student_group || "");
            frm.set_value("current_program", r.message.current_program || "");
        }
    });
}

function calculate_additional_fee(frm) {
    let total = frm.doc.total_sessions || 24;
    let remaining = frm.doc.remaining_sessions || 0;
    let current_fee = frm.doc.current_fee || 0;
    let new_fee = frm.doc.new_fee || 0;

    if (total > 0 && remaining >= 0) {
        let diff = new_fee - current_fee;
        if (diff > 0) {
            let additional = Math.round((diff * remaining) / total);
            frm.set_value("additional_fee", additional);
        } else {
            frm.set_value("additional_fee", 0);
        }
    }
}
