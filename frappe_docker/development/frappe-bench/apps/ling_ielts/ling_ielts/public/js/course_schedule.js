function ling_set_instructor_query(frm) {
    frm.set_query("instructor", () => ({
        query: "ling_ielts.ling_scheduling.instructor_query",
        filters: {
            student_group: frm.doc.student_group,
            schedule_date: frm.doc.schedule_date,
            from_time: frm.doc.from_time,
            to_time: frm.doc.to_time,
            current_schedule: frm.is_new() ? "" : frm.doc.name
        }
    }));
}

function ling_schedule_meet(frm) {
    const field = frm.fields_dict.custom_online_meeting_link;
    if (!field) return;
    const end = frm.fields_dict.to_time?.$wrapper;
    if (end?.length && !field.$wrapper.prev().is(end)) field.$wrapper.insertAfter(end);
    field.$wrapper.find(".ling-meet-preview").remove();
    if (!frm.doc.custom_is_online || frm.doc.docstatus === 2) return;
    const box = $('<div class="ling-meet-preview">').appendTo(field.$wrapper);
    frappe.require("/assets/ling_ielts/js/ling_meet.js", () => {
        if (field.$wrapper[0].contains(box[0])) {
            window.lingMeetPreview(frm, box, frm.is_new() ? null : frm.doc.name);
        }
    });
}

frappe.ui.form.on("Course Schedule", {
    setup(frm) {
        // The standard Education onload handler also reads this array.
        frm.instructors = frm.instructors || [];
    },
    onload_post_render: ling_set_instructor_query,
    refresh: ling_set_instructor_query,
    student_group: ling_set_instructor_query,
    schedule_date: ling_set_instructor_query,
    from_time: ling_set_instructor_query,
    to_time: ling_set_instructor_query
});

function ling_set_room_query(frm) {
    frm.set_query("room", () => ({
        query: "ling_ielts.ling_room.room_query",
        filters: {
            course: frm.doc.course
        }
    }));
}

function ling_add_online_sync_button(frm) {
    if (frm.is_new() || !frm.doc.custom_is_online || !frappe.model.can_write("Course Schedule")) {
        return;
    }
    const status = frm.doc.custom_session_status || "Đã xếp";
    if (status === "Nghỉ - chờ bù" || status === "Đã dạy") {
        return;
    }
    frm.add_custom_button(__("Tạo Meet & Gửi thông báo"), () => {
        frappe.call({
            method: "ling_ielts.ling_online.sync_online_session_now",
            args: {
                course_schedule: frm.doc.name,
                force_notify: 1
            },
            freeze: true,
            freeze_message: __("Đang đồng bộ Google Meet và gửi thông báo..."),
            always() {
                frappe.dom.unfreeze();
            },
            callback(r) {
                const res = r.message || {};
                const linkText = res.meet_link
                    ? `<br>Link: <a href="${frappe.utils.escape_html(res.meet_link)}" target="_blank">${frappe.utils.escape_html(res.meet_link)}</a>`
                    : "";
                const mailNote = res.skipped_no_email_account
                    ? __("Đã tạo link Meet & thông báo trên web (chưa cấu hình Email Account nên bỏ qua gửi email).")
                    : __("Email giáo viên: {0}, học viên: {1}.", [res.teacher_sent || 0, res.student_count || 0]);
                frappe.msgprint({
                    title: __("Đồng bộ học Online"),
                    indicator: "green",
                    message: `${mailNote}${linkText}`
                });
                frm.reload_doc();
            }
        });
    }, __("Học Online"));
}

function ling_schedule_meet(frm) {
    const field = frm.fields_dict.custom_online_meeting_link;
    if (!field) return;
    field.$wrapper.find(".ling-meet-preview").remove();
    if (!frm.doc.custom_is_online || frm.doc.docstatus === 2) return;
    const box = $('<div class="ling-meet-preview">').appendTo(field.$wrapper);
    frappe.require("/assets/ling_ielts/js/ling_meet.js", () => {
        if (field.$wrapper[0].contains(box[0])) {
            window.lingMeetPreview(frm, box, frm.is_new() ? null : frm.doc.name);
        }
    });
}

frappe.ui.form.on("Course Schedule", {
    onload_post_render: ling_set_room_query,
    refresh(frm) {
        ling_set_room_query(frm);
        ling_add_online_sync_button(frm);
        ling_schedule_meet(frm);
    },
    course: ling_set_room_query,
    custom_is_online(frm) {
        ling_schedule_meet(frm);
        if (frm.doc.custom_is_online) {
            frm.set_value("room", "");
        }
    }
});
