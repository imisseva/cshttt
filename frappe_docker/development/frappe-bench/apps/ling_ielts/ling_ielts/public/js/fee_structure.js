frappe.ui.form.on("Fee Structure", {
    refresh(frm) {
        frm.remove_custom_button(__("Create Fee Schedule"));
    }
});
