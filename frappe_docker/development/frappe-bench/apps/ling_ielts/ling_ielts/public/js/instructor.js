;(() => {
    const LEVEL_PICKER_STYLE_ID = "ling-level-picker-style";

    function ensureLevelPickerStyle() {
        if (document.getElementById(LEVEL_PICKER_STYLE_ID)) return;
        $("<style>")
            .attr("id", LEVEL_PICKER_STYLE_ID)
            .text(`
                .ling-level-menu {
                    width: 100%;
                    max-height: 240px;
                    overflow-y: auto;
                    margin-top: 4px;
                }
                .ling-level-option {
                    display: flex;
                    align-items: center;
                    gap: 8px;
                    width: 100%;
                    text-align: left;
                    white-space: normal;
                }
                .ling-level-option input[type="checkbox"] {
                    margin: 0;
                    pointer-events: none;
                    flex: none;
                }
                .ling-level-option.is-selected {
                    font-weight: 600;
                }
                .ling-level-empty {
                    padding: 8px 12px;
                    font-size: 12px;
                    color: var(--text-muted, #6b7280);
                }
            `)
            .appendTo(document.head);
    }

    function parseLevels(raw) {
        const seen = new Set();
        const out = [];
        for (const part of String(raw || "").split(/[,;]/)) {
            const val = part.trim();
            if (val && !seen.has(val)) {
                seen.add(val);
                out.push(val);
            }
        }
        return out;
    }

    function splitTypingState(raw, programs) {
        const parts = String(raw || "").split(/[,;]/);
        const tail = (parts.pop() || "").trim();
        const known = new Set(programs.map(p => (p.name || "").toLowerCase()));
        const isFiltering = Boolean(tail) && !known.has(tail.toLowerCase());
        const baseParts = isFiltering ? parts.join(",") : String(raw || "");
        return {
            selected: parseLevels(baseParts),
            filterText: isFiltering ? tail.toLowerCase() : "",
        };
    }

    function setupLevelDropdown(frm) {
        const field = frm.fields_dict.custom_teaching_levels;
        if (!field || !field.$input || !field.input_area) return;

        const editable = frm.perm.some(p => p.write || p.create) && !frm.is_read_only && !field.df.read_only;
        const $area = $(field.input_area);
        let state = $area.data("lingLevelPicker");

        if (!editable) {
            state?.close();
            return;
        }

        ensureLevelPickerStyle();
        field.$input.attr("placeholder", "Bấm để chọn cấp độ giảng dạy...");

        if (!state) {
            $area.css("position", "relative");
            const $menu = $('<div class="dropdown-menu ling-level-menu" role="listbox" aria-multiselectable="true"></div>').appendTo($area);
            const pickerId = frappe.utils.get_random(6);

            state = {
                frm,
                lastDocname: frm.doc?.name,
                programs: [],
                loading: false,
                loadError: false,
                filterMode: false,
                open(overrideVal) {
                    $menu.show();
                    this.render(overrideVal);
                    if (!this.programs.length && !this.loading) {
                        this.fetchPrograms();
                    }
                },
                close() {
                    this.filterMode = false;
                    $menu.hide();
                },
                fetchPrograms() {
                    this.loading = true;
                    this.loadError = false;
                    if ($menu.is(":visible")) this.render();
                    frappe.db.get_list("Program", {
                        fields: ["name", "program_name"],
                        order_by: "name asc",
                        limit: 500,
                    }).then(rows => {
                        this.programs = rows || [];
                    }).catch(() => {
                        this.loadError = true;
                    }).finally(() => {
                        this.loading = false;
                        if ($menu.is(":visible")) this.render();
                    });
                },
                render(overrideVal) {
                    if (this.loading && !this.programs.length) {
                        $menu.html('<div class="ling-level-empty">Đang tải danh sách cấp độ...</div>');
                        return;
                    }
                    if (this.loadError && !this.programs.length) {
                        $menu.html('<div class="ling-level-empty">Không tải được danh sách cấp độ.</div>');
                        return;
                    }
                    if (!this.programs.length) {
                        $menu.html('<div class="ling-level-empty">Chưa có cấp độ (Program) nào.</div>');
                        return;
                    }

                    const rawVal = overrideVal !== undefined
                        ? overrideVal
                        : (field.$input.val() ?? this.frm.doc.custom_teaching_levels);
                    const { selected, filterText } = this.filterMode
                        ? splitTypingState(rawVal, this.programs)
                        : { selected: parseLevels(rawVal), filterText: "" };
                    const selectedSet = new Set(selected);

                    const visible = filterText
                        ? this.programs.filter(p =>
                            (p.name || "").toLowerCase().includes(filterText) ||
                            (p.program_name || "").toLowerCase().includes(filterText)
                        )
                        : this.programs;

                    if (!visible.length) {
                        $menu.html('<div class="ling-level-empty">Không tìm thấy cấp độ phù hợp.</div>');
                        return;
                    }

                    const escape = frappe.utils.escape_html;
                    $menu.html(visible.map(p => {
                        const checked = selectedSet.has(p.name);
                        const label = p.program_name && p.program_name !== p.name
                            ? `${escape(p.program_name)} <span class="text-muted small">(${escape(p.name)})</span>`
                            : escape(p.name);
                        return `
                            <button type="button" class="dropdown-item ling-level-option${checked ? " is-selected" : ""}" data-value="${escape(p.name)}">
                                <input type="checkbox" tabindex="-1" ${checked ? "checked" : ""}>
                                <span>${label}</span>
                            </button>
                        `;
                    }).join(""));
                },
            };

            $area.data("lingLevelPicker", state);

            // Keep focus on the input when toggling options so multiple levels can be picked at once.
            $menu.on("mousedown", e => e.preventDefault());
            $menu.on("click", ".ling-level-option", e => {
                const levelName = $(e.currentTarget).attr("data-value");
                if (!levelName) return;
                const rawVal = field.$input.val() ?? state.frm.doc.custom_teaching_levels;
                const { selected } = state.filterMode
                    ? splitTypingState(rawVal, state.programs)
                    : { selected: parseLevels(rawVal) };
                const next = selected.includes(levelName)
                    ? selected.filter(item => item !== levelName)
                    : [...selected, levelName];
                const nextVal = next.join(", ");
                state.filterMode = false;
                state.frm.set_value("custom_teaching_levels", nextVal);
                state.render(nextVal);
            });

            field.$input.on("focus click", () => {
                state.filterMode = false;
                state.open();
            });
            field.$input.on("input", () => {
                state.filterMode = true;
                state.open(field.$input.val());
            });
            field.$input.on("keydown", e => {
                if (e.key === "Escape") state.close();
            });

            const docEvent = `mousedown.lingLevelPicker_${pickerId}`;
            $(document).off(docEvent).on(docEvent, e => {
                if (!document.body.contains(field.input_area)) {
                    $(document).off(docEvent);
                    return;
                }
                if (!field.input_area.contains(e.target)) {
                    state.close();
                }
            });
        }

        if (state.lastDocname !== frm.doc?.name) {
            state.lastDocname = frm.doc?.name;
            state.close();
        }
        state.frm = frm;
        state.fetchPrograms();
        if ($area.find(".ling-level-menu").is(":visible")) {
            state.render();
        }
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
                "Các cấp độ IELTS giáo viên có thể dạy. Bấm vào ô để chọn một hoặc nhiều cấp độ; dùng để gợi ý giáo viên thay thế.");
            frm.set_df_property("custom_email", "description", "Dùng email trùng tài khoản đăng nhập để liên kết giáo viên và phân quyền lịch dạy.");
            setupLevelDropdown(frm);
            setupAccountButton(frm);
        }
    });
})();
