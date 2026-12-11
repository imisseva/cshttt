frappe.ui.form.on("Instructor", {
    refresh(frm) {
        frm.fields_dict.status?.$input?.find('option[value="Left"]').text("Đã nghỉ dạy");
        frm.set_df_property("custom_teaching_levels", "description",
            "Các cấp độ IELTS giáo viên có thể dạy. Chọn từ danh sách cấp độ; dùng để gợi ý giáo viên thay thế.");
        frm.set_df_property("custom_email", "description", "Dùng email trùng tài khoản đăng nhập để liên kết giáo viên và phân quyền lịch dạy.");
        if (!frm.perm.some(p => p.write || p.create)) return;
        frm.add_custom_button("Chọn cấp độ giảng dạy", () => {
            const dialog = new frappe.ui.form.MultiSelectDialog({
                doctype: "Program", target: frm, setters: {}, add_filters_group: 1,
                action(names) {
                    frm.set_value("custom_teaching_levels", names.join(", "));
                    dialog.dialog.hide();
                }
            });
        });
    }
});
