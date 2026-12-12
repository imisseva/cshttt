function ling_group_instructor_query(frm) {
    frm.set_query("instructor", "instructors", (doc, child_doctype, child_name) => {
        const other_instructors = (doc.instructors || [])
            .filter(row => row.name !== child_name && row.instructor)
            .map(row => row.instructor);

        return other_instructors.length
            ? { filters: { name: ["not in", other_instructors] } }
            : {};
    });
}

frappe.ui.form.on("Student Group", {
    setup: ling_group_instructor_query,
    refresh: ling_group_instructor_query
});

frappe.ui.form.on("Student Group Instructor", {
    instructors_add: ling_group_instructor_query
});

frappe.ui.form.on("Student Group", {
    refresh(frm) {
        frm.set_query("instructor", "custom_weekly_schedule", () => {
            const assigned = (frm.doc.instructors || [])
                .map(row => row.instructor)
                .filter(Boolean);
            return { filters: { name: ["in", assigned] } };
        });

        if (!frm.is_new() && frm.doc.custom_start_date && (frm.doc.custom_weekly_schedule || []).length) {
            frm.add_custom_button(__("Sinh buổi học"), () => {
                if (frm.is_dirty()) {
                    frappe.msgprint(__("Hãy lưu lớp trước khi sinh buổi học."));
                    return;
                }
                frappe.confirm(
                    __("Sinh buổi học từ {0} cho đến khi đủ {1} buổi theo lịch tuần?", [
                        frm.doc.custom_start_date,
                        frm.doc.custom_total_sessions || 24
                    ]),
                    () => frappe.call({
                        method: "ling_ielts.ling_class.generate_sessions",
                        args: { student_group: frm.doc.name },
                        freeze: true,
                        freeze_message: __("Đang sinh buổi học..."),
                        callback(r) {
                            const s = r.message || {};
                            const failed = (s.failed || []).slice(0, 8).map(f =>
                                frappe.utils.escape_html(f.date) + " " +
                                frappe.utils.escape_html(f.day || "") + ": " +
                                frappe.utils.escape_html(f.reason || "")
                            );
                            const lines = [__("Đã tạo {0} buổi, bỏ qua {1} buổi đã có, {2} buổi lỗi.", [
                                s.created || 0,
                                s.skipped_existing || 0,
                                (s.failed || []).length
                            ])];
                            if (failed.length) lines.push(failed.join("<br>"));
                            frappe.msgprint({
                                title: __("Sinh buổi học"),
                                message: lines.join("<br>"),
                                indicator: failed.length ? "orange" : "green"
                            });
                            frm.reload_doc();
                        }
                    })
                );
            }, __("Lịch học"));
        }

        if (!frm.is_new()) {
            frappe.call({
                method: "ling_ielts.ling_scheduling.get_group_session_summary",
                args: { student_group: frm.doc.name },
                callback(r) {
                    const s = r.message;
                    if (!s) return;
                    const extra = s.pending_makeup
                        ? ` (${s.pending_makeup} buổi đang 'Nghỉ - chờ bù')`
                        : "";
                    if (s.total_valid === s.required) {
                        frm.dashboard.set_headline_alert(
                            __("Đã xếp đủ {0}/{1} buổi học hợp lệ (BR-TCH-04).{2}", [s.total_valid, s.required, extra]),
                            "green"
                        );
                    } else if (s.total_valid < s.required) {
                        frm.dashboard.set_headline_alert(
                            __("Lớp hiện mới xếp {0}/{1} buổi học hợp lệ — còn thiếu {2} buổi (BR-TCH-04).{3}", [
                                s.total_valid,
                                s.required,
                                s.required - s.total_valid,
                                extra
                            ]),
                            "orange"
                        );
                    } else {
                        frm.dashboard.set_headline_alert(
                            __("Lớp đang xếp {0}/{1} buổi học hợp lệ — vượt {2} buổi (BR-TCH-04).{3}", [
                                s.total_valid,
                                s.required,
                                s.total_valid - s.required,
                                extra
                            ]),
                            "red"
                        );
                    }
                }
            });
        }

        if (!frappe.model.can_read("Fees")) return;
        frm.add_custom_button(__("Kiểm tra học phí"), () => {
            const students = (frm.doc.students || [])
                .map(row => row.student)
                .filter(Boolean);

            if (!students.length) {
                frappe.msgprint("Chưa có học viên nào trong lớp.");
                return;
            }

            frappe.call({
                method: "ling_ielts.ling_fees.check_group_fees",
                args: { students: students, program: frm.doc.program },
                callback(r) {
                    const rows = (r.message || []).map(item => {
                        const outstanding = item.outstanding_amount == null
                            ? "Chưa có phiếu thu"
                            : item.outstanding_amount;
                        return frappe.utils.escape_html(item.student_name || item.student) + " - còn nợ " + frappe.utils.escape_html(String(outstanding)) + " - " +
                            (item.fully_paid ? "Đã đóng đủ" : "Chưa đóng đủ");
                    });

                    frappe.msgprint({
                        title: __("Kết quả kiểm tra học phí"),
                        message: rows.join("<br>") || "Không có dữ liệu.",
                        indicator: "blue"
                    });
                }
            });
        }).addClass("btn-primary");
    }
});

frappe.ui.form.on("Ling Class Slot", {
    from_time(frm, cdt, cdn) {
        ling_slot_time_check(frm, cdt, cdn);
    },
    to_time(frm, cdt, cdn) {
        ling_slot_time_check(frm, cdt, cdn);
    }
});

function ling_slot_time_check(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    if (row.from_time && row.to_time && row.from_time >= row.to_time) {
        frappe.msgprint(__("Giờ kết thúc phải sau giờ bắt đầu ({0}).", [row.day_of_week || ""]));
    }
}

