function ling_group_instructor_query(frm) {
    frm.set_query("instructor", "instructors", (doc, child_doctype, child_name) => {
        const other_instructors = (doc.instructors || [])
            .filter(row => row.name !== child_name && row.instructor)
            .map(row => row.instructor);

        return other_instructors.length
            ? { filters: { name: ["not in", other_instructors] } }
            : {};
    });
}

frappe.ui.form.on("Student Group", {
    setup: ling_group_instructor_query,
    refresh: ling_group_instructor_query
});

frappe.ui.form.on("Student Group Instructor", {
    instructors_add: ling_group_instructor_query
});

function ling_sync_weekly_course_query(frm) {
    if (frm.doc.program && frm.doc.group_based_on !== "Course" && !locals.Program?.[frm.doc.program]) {
        frappe.model.with_doc("Program", frm.doc.program);
    }
    frm.set_query("course", "custom_weekly_schedule", () => {
        if (frm.doc.group_based_on === "Course" && frm.doc.course) {
            return { filters: { name: frm.doc.course } };
        }
        const courses = (locals.Program?.[frm.doc.program]?.courses || [])
            .map(row => row.course)
            .filter(Boolean);
        return courses.length ? { filters: { name: ["in", courses] } } : {};
    });
}

frappe.ui.form.on("Student Group", {
    program: ling_sync_weekly_course_query,
    refresh(frm) {
        frm.toggle_display("student_category", false);
        frm.remove_custom_button(__("Student Attendance Tool"), __("Tools"));
        frm.remove_custom_button(__("Course Scheduling Tool"), __("Tools"));
        frm.fields_dict.students.grid.set_column_disp("group_roll_number", false);
        frm.set_query("instructor", "custom_weekly_schedule", () => {
            const assigned = (frm.doc.instructors || [])
                .map(row => row.instructor)
                .filter(Boolean);
            return { filters: { name: ["in", assigned] } };
        });
        ling_sync_weekly_course_query(frm);

        if (!frm.is_new() && !frm.doc.disabled && frappe.model.can_create("Course Schedule") &&
            frm.perm?.[0]?.write) {
            frm.add_custom_button(__("Sinh buổi học"), () => ling_generate_sessions(frm), __("Lịch học"));
        }

        if (!frm.is_new()) {
            frappe.call({
                method: "ling_ielts.ling_scheduling.get_group_session_summary",
                args: { student_group: frm.doc.name },
                callback(r) {
                    const s = r.message;
                    if (!s) return;
                    const courseEntries = Object.entries(s.by_course || {});
                    const courseInfo = courseEntries.length
                        ? " (" + courseEntries.map(([c, n]) => `${c}: ${n}/${s.required}`).join(", ") + ")"
                        : "";
                    const extra = (s.pending_makeup
                        ? ` (${s.pending_makeup} buổi đang 'Nghỉ - chờ bù')`
                        : "") + courseInfo;
                    if (s.total_valid === s.required) {
                        frm.dashboard.set_headline_alert(
                            __("Đã xếp đủ {0}/{1} ngày học hợp lệ (BR-TCH-04).{2}", [s.total_valid, s.required, extra]),
                            "green"
                        );
                    } else if (s.total_valid < s.required) {
                        frm.dashboard.set_headline_alert(
                            __("Lớp hiện mới xếp {0}/{1} ngày học hợp lệ — còn thiếu {2} ngày (BR-TCH-04).{3}", [
                                s.total_valid,
                                s.required,
                                s.required - s.total_valid,
                                extra
                            ]),
                            "orange"
                        );
                    } else {
                        frm.dashboard.set_headline_alert(
                            __("Lớp đang xếp {0}/{1} ngày học hợp lệ — vượt {2} ngày (BR-TCH-04).{3}", [
                                s.total_valid,
                                s.required,
                                s.total_valid - s.required,
                                extra
                            ]),
                            "red"
                        );
                    }
                }
            });
        }

        if (!frappe.model.can_read("Fees")) return;
        frm.add_custom_button(__("Kiểm tra học phí"), () => {
            const students = (frm.doc.students || [])
                .map(row => row.student)
                .filter(Boolean);

            if (!students.length) {
                frappe.msgprint("Chưa có học viên nào trong lớp.");
                return;
            }

            frappe.call({
                method: "ling_ielts.ling_fees.check_group_fees",
                args: { students: students, program: frm.doc.program },
                callback(r) {
                    const rows = (r.message || []).map(item => {
                        const outstanding = item.outstanding_amount == null
                            ? "Chưa có phiếu thu"
                            : item.outstanding_amount;
                        return frappe.utils.escape_html(item.student_name || item.student) + " - còn nợ " + frappe.utils.escape_html(String(outstanding)) + " - " +
                            (item.fully_paid ? "Đã đóng đủ" : "Chưa đóng đủ");
                    });

                    frappe.msgprint({
                        title: __("Kết quả kiểm tra học phí"),
                        message: rows.join("<br>") || "Không có dữ liệu.",
                        indicator: "blue"
                    });
                }
            });
        }).addClass("btn-primary");
    }
});

frappe.ui.form.on("Ling Class Slot", {
    from_time(frm, cdt, cdn) {
        ling_slot_time_check(frm, cdt, cdn);
    },
    to_time(frm, cdt, cdn) {
        ling_slot_time_check(frm, cdt, cdn);
    }
});

function ling_slot_time_check(frm, cdt, cdn) {
    const row = locals[cdt][cdn];
    if (row.from_time && row.to_time && row.from_time >= row.to_time) {
        frappe.msgprint(__("Giờ kết thúc phải sau giờ bắt đầu ({0}).", [row.day_of_week || ""]));
    }
}



async function ling_generate_sessions(frm) {
    if (frm.is_dirty()) return frappe.msgprint(__("Hãy lưu thay đổi trước khi sinh buổi học."));
    const group = frm.doc;
    const slots = group.custom_weekly_schedule || [];
    if (!slots.length) return frappe.msgprint(__("Hãy thêm và lưu ít nhất một dòng Lịch học tuần."));
    const { message: options } = await frappe.call({
        method: "ling_ielts.ling_class.generation_options",
        args: {student_group: group.name}, freeze: true
    });
    if (!options || frm.doc !== group) return;
    if (!options.courses.length) return frappe.msgprint(__("Chưa có môn học được phép chọn."));
    const courseExisting = c => (options.by_course && options.by_course[c]) || 0;
    const courseMissing = c => Math.max(0, options.required - courseExisting(c));
    const incomplete = options.courses.filter(c => courseMissing(c) > 0);
    if (!incomplete.length) {
        return frappe.msgprint(__("Tất cả môn học của lớp đều đã đủ {0} buổi hợp lệ. Không cần sinh thêm.",
            [options.required]));
    }
    const defaultCourse = incomplete[0];
    const slotsForCourse = c => {
        const specific = slots.filter(row => row.course === c);
        return specific.length ? specific : slots.filter(row => !row.course);
    };
    const escape = frappe.utils.escape_html;
    const renderPreview = c => {
        const existing = courseExisting(c);
        const missing = courseMissing(c);
        return "<strong>" + __("Lớp đã có {0}/{1} ngày học hợp lệ.", [options.total_valid, options.required]) +
            "</strong><br>" + (c
                ? __("Môn {0}: đã có {1}/{2} buổi — cần thêm {3} buổi.", [escape(c), existing, options.required, missing])
                : __("Chọn môn học để xem số buổi cần thêm."));
    };
    const renderPattern = c => {
        const matched = c ? slotsForCourse(c) : slots;
        const rowsHtml = matched.length
            ? matched.map(row => escape(row.day_of_week + " · " + row.from_time + " – " + row.to_time +
                (row.course ? " (" + row.course + ")" : ""))).join("<br>")
            : "<span class='text-danger'>" + __("Chưa có khung giờ cho môn này (hãy gắn môn vào Lịch học tuần hoặc để trống cột Môn học cho ca dùng chung).") + "</span>";
        return rowsHtml + "<p class='text-muted mt-2'>" +
            __("Chỉ xếp buổi chưa bắt đầu trong học kỳ, không vượt quá {0} ngày học của lớp. Bỏ qua ca trùng và ca giáo viên không rảnh.", [options.required]) +
            "</p>";
    };
    const fields = [
        {fieldtype: "HTML", fieldname: "preview", options: renderPreview(defaultCourse)},
        {fieldtype: "Select", fieldname: "course", label: __("Môn học"), reqd: 1,
            options: options.courses,
            default: defaultCourse,
            onchange: () => refreshDialogCourse(),
            description: __("Sinh đủ {0} buổi cho từng môn; có thể học cùng ngày nếu khác khung giờ.", [options.required])}
    ];
    if (!group.custom_start_date) {
        fields.push({fieldtype: "Date", fieldname: "start_date", label: __("Ngày khai giảng"),
            reqd: 1, default: frappe.datetime.get_today(), description: __("Ngày này sẽ được lưu vào lớp.")});
    }
    if (!group.custom_default_room && slots.some(row => !row.room)) {
        fields.push({fieldtype: "Link", fieldname: "room", options: "Room", label: __("Phòng học mặc định"),
            reqd: 1, description: __("Lưu vào lớp, chỉ dùng cho ca chưa chọn phòng riêng.")});
    }
    fields.push({fieldtype: "HTML", fieldname: "pattern", options: renderPattern(defaultCourse)});
    const dialog = new frappe.ui.Dialog({
        title: __("Sinh buổi học"), fields,
        primary_action_label: __("Sinh thêm {0} buổi", [courseMissing(defaultCourse)]),
        async primary_action(values) {
            if (frm.doc !== group || frm.is_dirty()) return frappe.msgprint(__("Hãy mở lại lớp trước khi sinh lịch."));
            if (courseMissing(values.course) <= 0) {
                return frappe.msgprint(__("Môn {0} đã đủ {1} buổi hợp lệ.", [values.course, options.required]));
            }
            if (!slotsForCourse(values.course).length) {
                return frappe.msgprint(__("Chưa có khung giờ phù hợp cho môn {0} trong Lịch học tuần.", [values.course]));
            }
            dialog.disable_primary_action();
            try {
                const {message: r} = await frappe.call({
                    method: "ling_ielts.ling_class.generate_sessions",
                    args: {student_group: group.name, ...values}, freeze: true,
                    freeze_message: __("Đang kiểm tra và xếp lịch...")
                });
                if (!r) return;
                dialog.hide();
                const lines = [
                    __("Đã tạo {0} buổi cho môn {1}. Môn này hiện có {2}/{3} buổi (còn thiếu {4}).",
                        [r.created, escape(r.course || values.course), r.existing, r.target, r.remaining]),
                    __("Tổng ngày học hợp lệ của lớp: {0}/{1} ngày.", [r.class_days, r.target]),
                    __("Bỏ qua {0} ca trùng lịch lớp và {1} ca giáo viên không rảnh.",
                        [r.skipped_existing, r.skipped_busy])
                ];
                if (r.skipped_day_limit) {
                    lines.push(__("Bỏ qua {0} ca do lớp đã đủ {1} ngày học.", [r.skipped_day_limit, r.target]));
                }
                if (r.remaining) lines.push(__("Kiểm tra lịch tuần, phòng, lịch rảnh, số ngày học và ngày kết thúc học kỳ."));
                if (r.failed.length) {
                    lines.push("<details><summary>" + __("Xem một số ca bị bỏ qua") + "</summary>" +
                        r.failed.slice(0, 8).map(row => escape(row.date + " · " + row.day + " · " +
                            row.time + " — " + row.reason)).join("<br>") + "</details>");
                }
                frappe.msgprint({title: __("Kết quả sinh buổi học"), message: lines.join("<br>"),
                    indicator: r.remaining ? "orange" : "green"});
                if (frm.doc === group) await frm.reload_doc();
            } finally {
                dialog.enable_primary_action();
            }
        }
    });
    const refreshDialogCourse = (forced) => {
        const c = forced || dialog.get_value("course") || dialog.fields_dict.course.$input?.val() || "";
        const missing = c ? courseMissing(c) : 0;
        const canRun = Boolean(c && missing > 0 && slotsForCourse(c).length);
        dialog.fields_dict.preview.$wrapper.html(renderPreview(c));
        dialog.fields_dict.pattern.$wrapper.html(renderPattern(c));
        dialog.get_primary_btn()
            .text(missing > 0 ? __("Sinh thêm {0} buổi", [missing]) : __("Môn đã đủ buổi"))
            .prop("disabled", !canRun);
    };
    dialog.show();
    await dialog.set_value("course", defaultCourse);
    refreshDialogCourse(defaultCourse);
}
