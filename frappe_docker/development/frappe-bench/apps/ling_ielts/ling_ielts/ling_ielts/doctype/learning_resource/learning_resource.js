frappe.ui.form.on("Learning Resource", {
    refresh(frm) {
        if (frm.is_new()) return;
        frm.add_custom_button(__("Mở thư viện"), () => window.open("/learning-resources", "_blank", "noopener"));
        if (frappe.user.has_role("System Manager") || frappe.user.has_role("Education Manager")) {
            frm.add_custom_button(__("Tạo lại embedding"), async () => {
                await frappe.call({method: "ling_ielts.api.resources.retry_embedding", args: {resource: frm.doc.name}});
                frm.reload_doc();
            });
        }
        frm.add_custom_button(__("Các file đính kèm"), () => {
            frappe.set_route("List", "Learning Resource File", {resource: frm.doc.name});
        });
        if (frm.has_perm("write")) {
            frm.add_custom_button(__("Thêm file tài liệu"), () => {
                frappe.new_doc("Learning Resource File", {resource: frm.doc.name});
            });
        }
        if (frappe.user.has_role("Instructor") || frappe.user.has_role("System Manager")
                || frappe.user.has_role("Education Manager")) {
            frappe.call({method: "ling_ielts.api.resources.answer_key_permission",
                args: {resource: frm.doc.name}}).then(r => {
                if (r.message) frm.add_custom_button(__("Chia sẻ đáp án"), () => share_answer_key_dialog(frm));
            });
        }
    },
});

async function share_answer_key_dialog(frm) {
    const response = await frappe.call({
        method: "ling_ielts.api.resources.answer_key_sharing",
        args: {resource: frm.doc.name},
    });
    const data = response.message || {};
    if (!data.files || !data.files.length) {
        frappe.msgprint(__("Tài liệu chưa có file đáp án (Answer Key)."));
        return;
    }
    const users = data.users || [];
    if (!users.length) {
        frappe.msgprint(__("Không có tài khoản trong phạm vi được chia sẻ."));
        return;
    }
    const dialog = new frappe.ui.Dialog({
        title: __("Chia sẻ đáp án"),
        fields: [
            {fieldname: "user", fieldtype: "Select", label: __("Người nhận"), reqd: 1,
                options: users.map(u => ({value: u.name,
                    label: `${u.full_name || u.name} — ${u.name}${u.answer_shared ? " (đã có đáp án)" : ""}`}))},
            {fieldname: "action", fieldtype: "Select", label: __("Thao tác"),
                options: ["Cấp quyền đáp án", "Thu hồi đáp án"], default: "Cấp quyền đáp án", reqd: 1},
            {fieldtype: "HTML", options: `<p class="text-muted">${__("Áp dụng cho tất cả file Answer Key của tài liệu. Course-specific chỉ chia sẻ được cho người trong lớp/phân công; Center-wide đáp án tự mở cho mọi người đọc tài liệu.")}</p>`},
        ],
        primary_action_label: __("Áp dụng"),
        async primary_action(values) {
            await frappe.call({
                method: "ling_ielts.api.resources.share_answer_key",
                args: {resource: frm.doc.name, user: values.user,
                    read: values.action === "Cấp quyền đáp án" ? 1 : 0},
                freeze: true,
            });
            dialog.hide();
            frappe.show_alert({message: __("Đã cập nhật quyền đáp án"), indicator: "green"});
        },
    });
    dialog.show();
}
