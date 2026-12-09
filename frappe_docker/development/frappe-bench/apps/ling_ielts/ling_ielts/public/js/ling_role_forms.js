/* UX reflects server permissions. Document hooks remain authoritative. */
(() => {
    const personal = new Set(["first_name", "middle_name", "last_name", "language", "time_zone", "user_image",
        "phone", "mobile_no", "bio", "location", "gender", "birth_date"]);
    const layout = new Set(["Section Break", "Column Break", "Tab Break", "HTML", "Button", "Fold"]);
    function apply(frm) {
        const kind = frappe.boot.ling_access?.persona;
        if (!kind) return;
        if (kind === "manager") {
            if (frm.doctype === "User") {
                if (frappe.session.user === "Administrator" || frappe.user_roles.includes("System Manager")) return;
                const profiles = frappe.boot.ling_access.assignable_profiles || [];
                frm.set_query("role_profile_name", () => ({filters:{name:["in", profiles]}}));
                frm.set_query("role_profile", "role_profiles", () => ({filters:{name:["in", profiles]}}));
            }
            return;
        }
        if (frm.doctype === "User") {
            for (const field of frm.meta.fields) {
                if (!layout.has(field.fieldtype) && !personal.has(field.fieldname)) frm.set_df_property(field.fieldname, "read_only", 1);
            }
        }
        if (frm.doctype === "Level Transfer Request") {
            if (kind !== "manager") frm.remove_custom_button(__("Tạo phiếu phụ thu"));
            if (kind === "teacher") frm.remove_custom_button(__("Mở phiếu phụ thu"));
            if (["student", "guardian"].includes(kind)) frm.remove_custom_button(__("Kiểm tra điều kiện chuyển cấp"));
            if (kind === "student") {
                for (const field of frm.meta.fields) {
                    if (!layout.has(field.fieldtype) && !["status", "rejection_reason"].includes(field.fieldname)) frm.set_df_property(field.fieldname, "read_only", 1);
                }
                if (frm.doc.docstatus === 0 && frm.doc.status === "Chờ duyệt") {
                    frm.set_df_property("status", "options", "Chờ duyệt\nHọc viên đồng ý\nHọc viên từ chối");
                }
            }
            if (kind === "teacher") frm.set_df_property("status", "read_only", 1);
        }
        if (frm.doctype === "Instructor Reschedule Request" && kind === "teacher") {
            frm.remove_custom_button(__("Gợi ý phương án (BR-TCH-03)"));
            for (const field of ["status", "approved_by", "thời_điểm_duyệt", "original_schedule_data", "applied_schedule_data", "cancelled_makeup_data", "cancellation_decision", "cancellation_review_reason", "cancellation_reviewed_by", "cancellation_reviewed_at", "cancellation_review_data"])
                if (frm.fields_dict[field]) frm.set_df_property(field, "read_only", 1);
        }
    }
    for (const doctype of ["User", "Level Transfer Request", "Instructor Reschedule Request"]) {
        frappe.ui.form.on(doctype, {refresh(frm) {queueMicrotask(() => apply(frm));}, onload_post_render: apply});
    }
})();
