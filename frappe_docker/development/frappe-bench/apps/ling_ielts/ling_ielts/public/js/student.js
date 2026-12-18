function ling_update_guardian_requirement(frm) {
    let required = true;
    if (frm.doc.date_of_birth) {
        const birth = frm.doc.date_of_birth.split("-").map(Number);
        const current = frappe.datetime.get_today().split("-").map(Number);
        const birthdayPending = current[1] < birth[1] ||
            (current[1] === birth[1] && current[2] < birth[2]);
        const age = current[0] - birth[0] - Number(birthdayPending);
        required = age <= 18;
    }
    frm.set_df_property("date_of_birth", "reqd", 1);
    frm.set_df_property("guardians", "reqd", required ? 1 : 0);
    frm.set_df_property("guardians", "description",
        "Học viên 18 tuổi trở xuống cần người giám hộ. Từ đủ 19 tuổi có thể để trống.");
}

frappe.ui.form.on("Student", {
    refresh(frm) {
        frm.toggle_display("user", false);
        ling_update_guardian_requirement(frm);
    },
    date_of_birth: ling_update_guardian_requirement
});
