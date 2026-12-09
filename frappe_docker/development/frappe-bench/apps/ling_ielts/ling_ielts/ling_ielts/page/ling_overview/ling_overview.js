frappe.pages["ling-overview"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: "Tổng quan", single_column: true});
    wrapper.ling_dashboard = new lingUI.Dashboard(page);
};

frappe.pages["ling-overview"].on_page_show = function (wrapper) {
    wrapper.ling_dashboard?.show();
};
