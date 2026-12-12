frappe.ui.form.on("Learning Resource File", {
    refresh(frm) {
        if (frm.is_new()) {
            frm.set_intro(__("Lưu bản ghi với tài liệu và vai trò file, sau đó bấm Tải lên / Thay file."));
            return;
        }
        if (frm.has_perm("write")) {
            frm.add_custom_button(__("Tải lên / Thay file"), () => {
                new frappe.ui.FileUploader({
                    doctype: frm.doctype,
                    docname: frm.doc.name,
                    method: "ling_ielts.api.resources.upload_resource_file",
                    make_attachments_public: false,
                    allow_toggle_private: false,
                    allow_web_link: false,
                    allow_toggle_optimize: false,
                    allow_multiple: false,
                    on_success() { frm.reload_doc(); },
                });
            });
        }
        if (frm.doc.file) {
            frm.add_custom_button(__("Tải file hiện tại"), async () => {
                const result = await frappe.call({
                    method: "ling_ielts.api.resources.get_resource_file",
                    args: {name: frm.doc.name},
                });
                window.open(result.message.file_url, "_blank", "noopener");
            });
        }
    },
});
