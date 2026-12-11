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

