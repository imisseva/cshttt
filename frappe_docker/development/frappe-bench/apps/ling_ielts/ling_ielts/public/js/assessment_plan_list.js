(() => {
    const settings = frappe.listview_settings["Assessment Plan"] || {};
    const previous = settings.refresh;
    settings.refresh = function(list) {
        if (previous) previous.call(this, list);
        if (frappe.model.can_create("Assessment Plan")) {
            list.page.set_primary_action("Thêm kế hoạch kiểm tra", () => frappe.new_doc("Assessment Plan"), "add");
        }
    };
    frappe.listview_settings["Assessment Plan"] = settings;
})();
