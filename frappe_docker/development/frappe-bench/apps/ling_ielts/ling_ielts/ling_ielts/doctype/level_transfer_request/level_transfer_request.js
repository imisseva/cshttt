// Copyright (c) 2026, Frappe Technologies and contributors
// For license information, please see license.txt

frappe.ui.form.on("Level Transfer Request", {
    setup(frm) {
        if (!frappe.model.can_read("Fee Structure")) {
            for (const key of ["current_fee_structure", "new_fee_structure"]) {
                frm.set_df_property(key, "hidden", 1);
            }
        }
        frm.set_query("current_student_group", () => {
            if (frm.doc.student && (frm._student_active_groups || []).length) {
                return { filters: { name: ["in", frm._student_active_groups], disabled: 0 } };
            }
            const filters = { disabled: 0 };
            if (frm.doc.current_program) filters.program = frm.doc.current_program;
            return { filters };
        });

        frm.set_query("new_program", () => {
            const filters = {};
            if (frm.doc.current_program) filters.name = ["!=", frm.doc.current_program];
            if ((frm._current_upper_band || 0) > 0) {
                filters.custom_ielts_upper_band = [">", frm._current_upper_band];
            }
            return { filters };
        });

        frm.set_query("new_student_group", () => {
            const filters = { disabled: 0 };
            if (frm.doc.current_student_group) filters.name = ["!=", frm.doc.current_student_group];
            if (frm.doc.new_program) {
                filters.program = frm.doc.new_program;
            } else if (frm.doc.current_program) {
                filters.program = ["!=", frm.doc.current_program];
            }
            return { filters };
        });
    },

    refresh(frm) {
        const canRespond = frappe.boot.ling_access?.persona === "student"
            && !frm.is_new() && frm.doc.status === "Chờ duyệt";
        for (const field of ["status", "rejection_reason"]) {
            frm.set_df_property(field, "read_only", !canRespond);
        }
        frm.set_df_property("current_fee", "description",
            __("Học phí theo biểu phí của lớp cũ, không phải số tiền đã đóng."));
        frm.set_df_property("new_fee", "description",
            __("Học phí tự lấy theo biểu phí của cấp độ/lớp mới."));

        if (frm.is_new() && frm.doc.student && !frm.doc.current_student_group && !frm.doc.current_program) {
            fetch_student_placement(frm);
        } else {
            hydrate_student_meta(frm);
            hydrate_program_band(frm);
        }

        if (frm.doc.docstatus === 0 && !frm.doc.fees_doc && !frm.is_dirty() && (
            (frm.doc.current_student_group && !frm.doc.current_fee) ||
            (frm.doc.new_student_group && !frm.doc.new_fee) ||
            (frm.doc.new_program && !frm.doc.new_fee) ||
            frm.doc.quote_note ||
            (frm.doc.current_student_group && frm.doc.new_student_group && !frm.doc.new_attend_sessions)
        )) {
            calculate_additional_fee(frm, true);
        }

        if (frm.doc.docstatus === 1 && frm.doc.surplus_credit > 0 &&
            frappe.model.can_read("Transfer Refund Request")) {
            frm.add_custom_button(__("Xem yêu cầu hoàn tiền"), () =>
                frappe.set_route("List", "Transfer Refund Request", {transfer_request: frm.doc.name}));
        }
        if (frm.doc.docstatus === 0) {
            frm.add_custom_button(__("Kiểm tra điều kiện chuyển cấp"), () => {
                if (!frm.doc.student) return frappe.msgprint(__("Hãy chọn học viên trước."));
                frm.call({doc: frm.doc, method: "refresh_checks", freeze: true, async callback(r) {
                    if (r.message) {
                        await apply_quote(frm, r.message);
                        if (!frm.is_new()) {
                            await frm.save();
                            frappe.show_alert({
                                message: __("Đã kiểm tra điều kiện và cập nhật yêu cầu."),
                                indicator: "green",
                            });
                        } else {
                            frappe.msgprint(__("Đã kiểm tra điểm và số buổi. Hãy bấm Lưu yêu cầu."));
                        }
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

    async company(frm) {
        if (frm._syncing_fields || frm.doc.docstatus || frm.doc.fees_doc) return;
        await set_fields_guarded(frm, {
            current_fee: 0,
            new_fee: 0,
            current_fee_structure: "",
            new_fee_structure: "",
        });
        calculate_additional_fee(frm, true);
    },

    async current_student_group(frm) {
        await handle_group_change(frm, "current");
    },

    async current_program(frm) {
        await handle_program_change(frm, "current");
    },

    async new_student_group(frm) {
        await handle_group_change(frm, "new");
    },

    async new_program(frm) {
        await handle_program_change(frm, "new");
    },

    current_fee(frm) {
        if (frm._syncing_fields || frm._applying_quote) return;
        calculate_additional_fee(frm, false);
    },

    new_fee(frm) {
        if (frm._syncing_fields || frm._applying_quote) return;
        calculate_additional_fee(frm, false);
    }
});

async function set_fields_guarded(frm, values) {
    frm._syncing_fields = true;
    try {
        await frm.set_value(values);
    } finally {
        frm._syncing_fields = false;
    }
}

async function handle_group_change(frm, side) {
    if (frm._syncing_fields || frm.doc.docstatus || frm.doc.fees_doc) return;
    const groupField = `${side}_student_group`;
    const programField = `${side}_program`;
    const name = frm.doc[groupField];
    await set_fields_guarded(frm, { [`${side}_fee`]: 0, [`${side}_fee_structure`]: "" });
    if (!name) return calculate_additional_fee(frm, true);

    frappe.db.get_value("Student Group", name, "program", async (r) => {
        if (name !== frm.doc[groupField]) return;
        if (r && r.program && r.program !== frm.doc[programField]) {
            await set_fields_guarded(frm, { [programField]: r.program });
        }
        if (side === "current") hydrate_program_band(frm);
        calculate_additional_fee(frm, true);
    });
}

async function handle_program_change(frm, side) {
    if (frm._syncing_fields || frm.doc.docstatus || frm.doc.fees_doc) return;
    if (side === "current") hydrate_program_band(frm);
    const groupField = `${side}_student_group`;
    const programField = `${side}_program`;
    const program = frm.doc[programField];
    await set_fields_guarded(frm, { [`${side}_fee`]: 0, [`${side}_fee_structure`]: "" });
    const group = frm.doc[groupField];
    if (!group) return calculate_additional_fee(frm, true);

    if (!program) {
        await set_fields_guarded(frm, { [groupField]: "" });
        return calculate_additional_fee(frm, true);
    }
    frappe.db.get_value("Student Group", group, "program", async (r) => {
        if (program === frm.doc[programField] && group === frm.doc[groupField] &&
            r && r.program !== program) {
            await set_fields_guarded(frm, { [groupField]: "" });
        }
        calculate_additional_fee(frm, true);
    });
}

function hydrate_student_meta(frm) {
    const student = frm.doc.student;
    if (!student) {
        frm._student_active_groups = [];
        return;
    }
    frappe.call({
        method: "ling_ielts.ling_ielts.doctype.level_transfer_request.level_transfer_request.get_student_current_placement",
        args: { student },
        callback(r) {
            if (r.message && student === frm.doc.student) {
                frm._student_active_groups = r.message.active_groups || [];
            }
        }
    });
}

function hydrate_program_band(frm) {
    const program = frm.doc.current_program;
    if (!program) {
        frm._current_upper_band = 0;
        return;
    }
    frappe.db.get_value("Program", program, "custom_ielts_upper_band", (r) => {
        if (program === frm.doc.current_program) {
            frm._current_upper_band = flt(r && r.custom_ielts_upper_band);
        }
    });
}

async function fetch_student_placement(frm) {
    const student = frm.doc.student;
    const seq = frm._placementSeq = (frm._placementSeq || 0) + 1;
    if (!student) {
        frm._student_active_groups = [];
        frm._current_upper_band = 0;
        frm.set_df_property("current_student_group", "description", "");
        await set_fields_guarded(frm, {
            current_student_group: "",
            current_program: "",
            current_fee: 0,
            current_fee_structure: "",
        });
        calculate_additional_fee(frm, true);
        return;
    }
    frappe.call({
        method: "ling_ielts.ling_ielts.doctype.level_transfer_request.level_transfer_request.get_student_current_placement",
        args: { student },
        async callback(r) {
            if (!r.message || seq !== frm._placementSeq || student !== frm.doc.student) return;
            frm._student_active_groups = r.message.active_groups || [];
            frm._current_upper_band = flt(r.message.current_upper_band || 0);
            const hasPlacement = Boolean(r.message.current_student_group || r.message.current_program);
            frm.set_df_property("current_student_group", "description",
                r.message.current_student_group
                    ? ""
                    : __("Học viên chưa được xếp vào lớp học nào đang hoạt động."));
            if (!hasPlacement) {
                frappe.show_alert({
                    message: __("Học viên này chưa có lớp học hoặc ghi danh cấp độ hiện tại."),
                    indicator: "orange",
                });
            }
            await set_fields_guarded(frm, {
                current_student_group: r.message.current_student_group || "",
                current_program: r.message.current_program || "",
                current_fee: 0,
                current_fee_structure: "",
            });
            calculate_additional_fee(frm, true);
        }
    });
}

async function apply_quote(frm, values) {
    const { evidence, ...fields } = values;
    frm._applying_quote = true;
    try {
        await frm.set_value(fields);
    } finally {
        frm._applying_quote = false;
    }
}

function calculate_additional_fee(frm, immediate = false) {
    clearTimeout(frm.quoteTimer);
    const seq = frm.quoteSeq = (frm.quoteSeq || 0) + 1;
    if (!frm.doc.student || frm.doc.docstatus || frm.doc.fees_doc ||
        !["System Manager", "Education Manager", "Instructor"].some(r => frappe.user.has_role(r))) return;
    const doc = frm.doc;
    frm.quoteTimer = setTimeout(() => {
        if (frm.doc !== doc || doc.docstatus || frm.is_saving) return;
        frm.call({doc, method: "preview_credit", callback(r) {
            if (r.message && frm.doc === doc && seq === frm.quoteSeq && !doc.docstatus) {
                apply_quote(frm, r.message);
            }
        }});
    }, immediate ? 0 : 350);
}
