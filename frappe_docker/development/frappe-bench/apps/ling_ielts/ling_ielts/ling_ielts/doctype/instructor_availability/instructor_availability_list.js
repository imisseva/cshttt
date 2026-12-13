frappe.listview_settings["Instructor Availability"] = {
    add_fields: ["day_of_week", "available_date", "from_time", "to_time"],
    formatters: {
        slot_summary(value, df, doc) {
            const day = [doc.day_of_week, doc.available_date && frappe.datetime.str_to_user(doc.available_date)]
                .filter(Boolean).join(" / ");
            const range = [doc.from_time, doc.to_time].filter(Boolean).join(" – ");
            return frappe.utils.escape_html(value || [day, range].filter(Boolean).join(" "));
        },
    },
};
