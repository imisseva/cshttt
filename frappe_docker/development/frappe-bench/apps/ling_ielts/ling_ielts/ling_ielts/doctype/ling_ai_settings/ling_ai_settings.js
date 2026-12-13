function preview_monthly_schedule(frm) {
    const { monthly_day, monthly_hour, monthly_minute } = frm.doc;
    const zone = frappe.boot.time_zone.system;
    const summary = `Gửi lúc ${monthly_hour || "08"}:${monthly_minute || "00"} ngày ${monthly_day || 1} hằng tháng (${zone}).`;
    frm.fields_dict.monthly_preview.$wrapper.empty()
        .append($("<strong>").text(summary))
        .append($("<p class='text-muted'>").text("Nếu tháng thiếu ngày đã chọn, hệ thống gửi vào ngày cuối tháng. Nhấn Lưu để áp dụng."));
}

frappe.ui.form.on("Ling AI Settings", {
    refresh: preview_monthly_schedule,
    monthly_reports_enabled: preview_monthly_schedule,
    monthly_day: preview_monthly_schedule,
    monthly_hour: preview_monthly_schedule,
    monthly_minute: preview_monthly_schedule,
});
