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
    },
});
