frappe.ui.form.on("Learning Resource Settings", {
    refresh(frm) {
        frm.add_custom_button(__("Thống kê embedding"), async () => {
            const r = await frappe.call("ling_ielts.api.resources.embedding_overview");
            frappe.msgprint(Object.entries(r.message.counts).map(([k,v])=>`${frappe.utils.escape_html(k)}: ${v}`).join("<br>") + "<br>Gemini: " + (r.message.configured ? "Đã cấu hình" : "Chưa cấu hình"));
        });
    },
});
