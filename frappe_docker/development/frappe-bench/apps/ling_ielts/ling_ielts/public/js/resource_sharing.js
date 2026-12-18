// A scoped picker backed by native Share, not a second permission store.
for (const doctype of ["Learning Resource", "Learning Resource File"]) {
    frappe.ui.form.on(doctype, {
        refresh(frm) {
            if (frm.is_new() || !frm.has_perm("share")) return;
            frm.add_custom_button(__("Chia sẻ / Thu hồi quyền"), async () => {
                const args = {doctype: frm.doctype, name: frm.doc.name};
                const response = await frappe.call({method: "ling_ielts.api.resources.resource_sharing", args});
                const users = response.message.users;
                if (!users.length) {
                    frappe.msgprint(__("Không có tài khoản học viên/phụ huynh trong phạm vi được chia sẻ."));
                    return;
                }
                const dialog = new frappe.ui.Dialog({
                    title: __("Chia sẻ tài liệu"),
                    fields: [
                        {fieldname: "user", fieldtype: "Select", label: __("Người nhận"), reqd: 1,
                            options: users.map(u => ({value: u.name, label: `${u.full_name || u.name} — ${u.name}${u.shared ? " (đã Share)" : ""}`}))},
                        {fieldname: "action", fieldtype: "Select", label: __("Thao tác"),
                            options: ["Cấp quyền Read", "Thu hồi quyền"], default: "Cấp quyền Read", reqd: 1},
                        {fieldtype: "HTML", options: `<p class="text-muted">${__("Đáp án: Center-wide tự mở; giáo viên được phân công lớp tự xem. Học viên/phụ huynh cần cấp đáp án riêng (nút Chia sẻ đáp án trên tài liệu).")}</p>`},
                    ],
                    primary_action_label: __("Áp dụng"),
                    async primary_action(values) {
                        await frappe.call({method: "ling_ielts.api.resources.set_resource_share",
                            args: {...args, user: values.user, read: values.action === "Cấp quyền Read" ? 1 : 0},
                            freeze: true});
                        dialog.hide();
                        frappe.show_alert({message: __("Đã cập nhật Share"), indicator: "green"});
                        frm.reload_doc();
                    },
                });
                dialog.show();
            });
        },
    });
}
