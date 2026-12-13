frappe.ui.form.on("Instructor Availability", {
    onload(frm) {
        const { day_of_week, available_date, from_time, to_time } = frm.doc;
        if (!frm.doc.slots?.length && (day_of_week || available_date)) {
            // Existing records remain readable until their first edit.
            for (const choice of [{ day_of_week }, { available_date }]) {
                if (choice.day_of_week || choice.available_date) {
                    const row = frm.add_child("slots");
                    Object.assign(row, choice, { from_time, to_time });
                }
            }
            frm.refresh_field("slots");
        }
    },
    validate(frm) {
        if (!frm.doc.slots?.length) frappe.throw(__("Hãy thêm ít nhất một khung giờ rảnh."));
    },
});

frappe.ui.form.on("Instructor Availability Slot", {
    all_day(frm, cdt, cdn) {
        if (locals[cdt][cdn].all_day) {
            return frappe.model.set_value(cdt, cdn, { from_time: null, to_time: null });
        }
    },
});
