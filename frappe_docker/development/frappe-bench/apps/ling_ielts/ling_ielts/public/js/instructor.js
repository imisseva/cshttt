;(() => {
    function setupLevelDropdown(frm) {
        const field = frm.fields_dict.custom_teaching_levels;
        if (!field?.$input || !field.input_area) return;
        const area = $(field.input_area);
        area.find(".ling-level-list").remove();
        field.$input.show();
        if (field.df.read_only || !frm.perm.some(p => frm.is_new() ? p.create : p.write)) return;
        const doc = frm.doc;
        const panel = $('<div class="ling-level-list"></div>').prependTo(area);
        frappe.db.get_list("Program", {fields:["name"], order_by:"name asc", limit_page_length:0}).then(rows => {
            if (frm.doc !== doc || !panel.parent().length || !rows.length) return;
            const levels = [...new Set((doc.custom_teaching_levels || "").split(/[;,]/).map(x => x.trim()).filter(Boolean))];
            field.$input.hide();
            function update() {
                frm.set_value("custom_teaching_levels", levels.join("; "));
                draw();
            }
            function draw() {
                panel.empty();
                levels.forEach((name, i) => {
                    const row = $('<div class="d-flex align-items-center justify-content-between border-bottom py-2"></div>').appendTo(panel);
                    $("<span>").text(name).appendTo(row);
                    $('<button type="button" class="btn btn-xs btn-default">Bỏ</button>')
                        .attr("aria-label", "Bỏ " + name).appendTo(row).on("click", () => {
                            levels.splice(i, 1);
                            update();
                        });
                });
                const choices = rows.filter(row => !levels.includes(row.name));
                if (!choices.length) return;
                const select = $('<select class="form-control mt-2" aria-label="Thêm cấp độ có thể dạy"></select>').appendTo(panel);
                select.append(new Option("+ Thêm cấp độ", ""));
                choices.forEach(row => select.append(new Option(row.name, row.name)));
                select.on("change", () => {
                    if (!select.val()) return;
                    levels.push(select.val());
                    update();
                });
            }
            draw();
        });
    }

    const CREATE_ACCOUNT_LABEL = __("Tạo tài khoản giáo viên");
    const DEFAULT_TEACHER_PASSWORD = "Teacher2026";

    function isManagerActor() {
        return frappe.boot.ling_access?.persona === "manager"
            || frappe.user_roles.includes("System Manager")
            || frappe.user_roles.includes("Education Manager");
    }

    function submitCreateAccount(frm, email) {
        frappe.call({
            method: "ling_ielts.api.instructor.create_account",
            args: { instructor: frm.doc.name, email },
            freeze: true,
            freeze_message: __("Đang tạo tài khoản giáo viên..."),
            callback(r) {
                const res = r.message;
                if (!res) return;
                frappe.show_alert({
                    message: __("Đã tạo tài khoản {0} (mật khẩu: {1})", [
                        frappe.utils.escape_html(res.user),
                        frappe.utils.escape_html(res.default_password),
                    ]),
                    indicator: "green",
                });
                frm.reload_doc();
            },
        });
    }

    function openCreateAccountDialog(frm) {
        const existingEmail = (frm.doc.custom_email || "").trim();
        if (!existingEmail) {
            frappe.prompt(
                [
                    {
                        fieldname: "email",
                        label: __("Email tài khoản giáo viên"),
                        fieldtype: "Data",
                        options: "Email",
                        reqd: 1,
                        description: __("Mật khẩu mặc định: {0}", [DEFAULT_TEACHER_PASSWORD]),
                    },
                ],
                values => submitCreateAccount(frm, values.email),
                CREATE_ACCOUNT_LABEL,
                __("Tạo tài khoản")
            );
            return;
        }

        const escape = frappe.utils.escape_html;
        frappe.confirm(
            __("Tạo tài khoản đăng nhập cho giáo viên <b>{0}</b>?<br>Email: <b>{1}</b><br>Mật khẩu mặc định: <code>{2}</code>", [
                escape(frm.doc.instructor_name || frm.doc.name),
                escape(existingEmail),
                DEFAULT_TEACHER_PASSWORD,
            ]),
            () => submitCreateAccount(frm, existingEmail)
        );
    }

    function handleCreateAccount(frm) {
        if (frm.is_dirty()) {
            frm.save("Save", r => {
                if (!r?.exc) openCreateAccountDialog(frm);
            });
            return;
        }
        openCreateAccountDialog(frm);
    }

    function setupAccountButton(frm) {
        frm.remove_custom_button(CREATE_ACCOUNT_LABEL);
        frm.set_intro(null);
        if (!isManagerActor() || !frappe.model.can_create("User")) return;

        if (frm.is_new()) {
            frm.set_intro(
                __("Lưu hồ sơ giáo viên trước, sau đó bấm nút \"Tạo tài khoản giáo viên\" để cấp tài khoản đăng nhập (mật khẩu mặc định: {0}).", [
                    DEFAULT_TEACHER_PASSWORD,
                ]),
                "blue"
            );
            return;
        }

        if (!frm.perm.some(p => p.write)) return;

        const docname = frm.doc.name;
        const email = (frm.doc.custom_email || "").trim().toLowerCase();
        const addBtn = () => {
            if (frm.doc.name !== docname) return;
            frm.dashboard.clear_headline();
            frm.remove_custom_button(CREATE_ACCOUNT_LABEL);
            frm.add_custom_button(CREATE_ACCOUNT_LABEL, () => handleCreateAccount(frm));
        };

        if (!email) {
            addBtn();
            return;
        }

        frappe.db.exists("User", email).then(exists => {
            if (frm.doc.name !== docname || (frm.doc.custom_email || "").trim().toLowerCase() !== email) return;
            if (exists) {
                frm.remove_custom_button(CREATE_ACCOUNT_LABEL);
                frm.dashboard.set_headline_alert(
                    __("Tài khoản giáo viên đã tồn tại: {0}", [frappe.utils.escape_html(email)]),
                    "green"
                );
            } else {
                addBtn();
            }
        });
    }

    frappe.ui.form.on("Instructor", {
        refresh(frm) {
            frm.fields_dict.status?.$input?.find('option[value="Left"]').text("Đã nghỉ dạy");
            frm.set_df_property("custom_teaching_levels", "description",
                "Thêm từng cấp độ được phép dạy. Lưu hồ sơ để áp dụng khi xếp lịch.");
            frm.set_df_property("custom_email", "description", "Dùng email trùng tài khoản đăng nhập để liên kết giáo viên và phân quyền lịch dạy.");
            setupLevelDropdown(frm);
            setupAccountButton(frm);
        }
    });
})();
