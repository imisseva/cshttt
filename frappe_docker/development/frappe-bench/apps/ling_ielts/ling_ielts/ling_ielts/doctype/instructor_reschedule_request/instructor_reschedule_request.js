// Copyright (c) 2026, Ling IELTS and contributors
// For license information, please see license.txt

function ling_apply_reschedule_option(frm, option) {
    frm.set_value("status", "Chấp thuận");
    frm.set_value("resolution_type", option.resolution_type);

    if (option.resolution_type === "Đổi giáo viên") {
        frm.set_value("replacement_instructor", option.instructor);
        frm.set_value("new_schedule_date", "");
        frm.set_value("new_from_time", "");
        frm.set_value("new_to_time", "");
        frm.set_value("new_room", "");
    } else {
        frm.set_value("makeup_mode", option.makeup_mode || "Trực tiếp");
        frm.set_value("replacement_instructor", "");
        frm.set_value("new_schedule_date", option.schedule_date || "");
        frm.set_value("new_from_time", option.from_time || "");
        frm.set_value("new_to_time", option.to_time || "");
        frm.set_value("new_room", option.makeup_mode === "Trực tiếp" ? option.room || "" : "");
    }
}

function ling_show_suggestions_dialog(frm, data) {
    const priorities = data.priorities || [];
    let html = `<div style="margin-bottom: 10px;">
        <strong>${__("Đề xuất ưu tiên (BR-TCH-03)")}:</strong>
        <span class="indicator-pill blue">${frappe.utils.escape_html(data.recommended_type || "")}</span>
        <div class="text-muted small" style="margin-top:4px;">
            ${__("Tuần buổi học")}: ${frappe.utils.escape_html(data.week_start)} → ${frappe.utils.escape_html(data.week_end)} |
            ${__("Trong khóa")}: ${frappe.utils.escape_html(data.term_start)} → ${frappe.utils.escape_html(data.term_end)}
        </div>
    </div>`;

    const all_options = [];
    priorities.forEach((tier) => {
        html += `<div style="margin-top: 12px; border: 1px solid var(--border-color); border-radius: 6px; padding: 10px;">
            <div style="font-weight: 600; margin-bottom: 6px;">${frappe.utils.escape_html(tier.label)}</div>`;
        if (!tier.options || !tier.options.length) {
            html += `<div class="text-muted small">${__("Không có phương án khả dụng.")}</div>`;
        } else {
            html += `<div class="list-group">`;
            tier.options.slice(0, 5).forEach((opt) => {
                const idx = all_options.length;
                all_options.push(opt);
                let desc = "";
                if (opt.resolution_type === "Đổi giáo viên") {
                    desc = `${frappe.utils.escape_html(opt.instructor_name)} (${frappe.utils.escape_html(opt.instructor)})`;
                } else {
                    desc = `${frappe.utils.escape_html(opt.schedule_date)} | ${frappe.utils.escape_html(opt.from_time)} - ${frappe.utils.escape_html(opt.to_time)}`;
                    if (opt.room) {
                        desc += ` | ${__("Phòng")}: ${frappe.utils.escape_html(opt.room_name || opt.room)}`;
                    } else if (opt.makeup_mode === "Online") {
                        desc += ` | Online`;
                    }
                }
                html += `<div class="list-group-item d-flex justify-content-between align-items-center" style="padding: 6px 10px;">
                    <span>${desc}</span>
                    <button type="button" class="btn btn-xs btn-primary ling-pick-opt" data-idx="${idx}">
                        ${__("Áp dụng")}
                    </button>
                </div>`;
            });
            html += `</div>`;
        }
        html += `</div>`;
    });

    const dialog = new frappe.ui.Dialog({
        title: __("Gợi ý 2 phương án xử lý (BR-TCH-03)"),
        size: "large",
        fields: [{ fieldtype: "HTML", fieldname: "suggestions_html" }],
        primary_action_label: __("Đóng"),
        primary_action() {
            dialog.hide();
        }
    });

    dialog.fields_dict.suggestions_html.$wrapper.html(html);
    dialog.fields_dict.suggestions_html.$wrapper.find(".ling-pick-opt").on("click", function () {
        const idx = Number($(this).attr("data-idx"));
        const picked = all_options[idx];
        if (picked) {
            ling_apply_reschedule_option(frm, picked);
            dialog.hide();
        }
    });
    dialog.show();
}

function ling_set_reschedule_course_query(frm) {
    frm.set_query("course_schedule", () => {
        if (frm.doc.instructor) {
            return {
                filters: {
                    instructor: frm.doc.instructor,
                    docstatus: ["<", 2]
                }
            };
        }
        return {
            filters: {
                docstatus: ["<", 2]
            }
        };
    });
}

function ling_request_meet(frm) {
    const doc = frm.doc;
    const host = frm.fields_dict.meet_preview.$wrapper.empty();
    if (doc.status !== "Chấp thuận" || doc.resolution_type !== "Dạy bù" ||
        doc.makeup_mode !== "Online" || doc.docstatus === 2) return;
    const box = $("<div>").appendTo(host);
    frappe.require("/assets/ling_ielts/js/ling_meet.js", () => {
        if (host[0].contains(box[0])) {
            window.lingMeetPreview(frm, box, doc.makeup_course_schedule);
        }
    });
}

function ling_reject_teaching_request(frm) {
    const dialog = new frappe.ui.Dialog({
        title: __("Từ chối đơn xin nghỉ dạy"),
        fields: [{
            fieldname: "rejection_reason", fieldtype: "Small Text", reqd: 1,
            label: __("Lý do từ chối"), default: frm.doc.rejection_reason || "",
            description: __("Giáo viên sẽ nhận lý do này trong thông báo. Lịch dạy giữ nguyên.")
        }],
        primary_action_label: __("Xác nhận từ chối và gửi"),
        async primary_action(values) {
            const reason = values.rejection_reason.trim();
            if (!reason) return frappe.msgprint(__("Vui lòng nhập lý do từ chối."));
            dialog.disable_primary_action();
            try {
                await frm.set_value({status: "Từ chối", rejection_reason: reason});
                await frm.save("Submit");
                if (frm.doc.docstatus === 1) {
                    dialog.hide();
                    frappe.show_alert({message: __("Đã gửi lý do từ chối cho giáo viên."), indicator: "green"});
                }
            } finally {
                dialog.enable_primary_action();
            }
        }
    });
    dialog.show();
}

frappe.ui.form.on("Instructor Reschedule Request", {
    status(frm) {
        ling_request_meet(frm);
        if (!frm.doc.docstatus && frm.doc.status !== "Từ chối" && frm.doc.rejection_reason) {
            return frm.set_value("rejection_reason", "");
        }
    },
    makeup_mode(frm) {
        ling_request_meet(frm);
        if (!frm.doc.docstatus && frm.doc.makeup_mode === "Online" && frm.doc.new_room) {
            return frm.set_value("new_room", "");
        }
    },
    resolution_type(frm) {
        ling_request_meet(frm);
        if (!frm.doc.docstatus && frm.doc.resolution_type !== "Dạy bù" && frm.doc.new_room) {
            return frm.set_value("new_room", "");
        }
    },
    onload(frm) {
        if (!frm.doc.docstatus && frm.doc.resolution_type === "Lùi lịch") {
            frm.set_value("resolution_type", "");
            frappe.show_alert(__("Hãy chọn lại phương án xử lý cho đơn cũ."));
        }
    },
    setup(frm) {
        ling_set_reschedule_course_query(frm);
    },

    instructor(frm) {
        ling_set_reschedule_course_query(frm);
    },

    course_schedule(frm) {
        const name = frm.doc.course_schedule;
        if (name && !frm.doc.docstatus) {
            frappe.db.get_value("Course Schedule", name, ["instructor", "schedule_date", "from_time", "to_time"], (r) => {
                if (!r || frm.doc.course_schedule !== name || frm.doc.docstatus) return;
                frm.set_value({...r, instructor: frm.doc.instructor || r.instructor});
            });
        }
    },

    refresh(frm) {
        ling_request_meet(frm);
        ling_set_reschedule_course_query(frm);
        const manager = frappe.boot.ling_access?.persona === "manager";
        frm.set_df_property("rejection_reason", "read_only", !manager || frm.doc.docstatus !== 0);
        if (manager && !frm.is_new() && frm.doc.docstatus === 0) {
            frm.add_custom_button(__("Từ chối đơn"), () => ling_reject_teaching_request(frm));
        }
        if (frm.doc.docstatus === 2 && frm.doc.cancellation_decision === "Giữ nguyên lịch và điểm danh") {
            frm.dashboard.set_headline_alert(__("Đơn đã hủy theo đối chiếu. Lịch, buổi bù và điểm danh vẫn được giữ nguyên."), "yellow");
        }
        if (frm.doc.docstatus === 1 && frm.doc.status === "Chấp thuận" &&
            ["Education Manager", "System Manager"].some(role => frappe.user.has_role(role))) {
            frm.add_custom_button(__("Đối chiếu và hủy đơn"), () => ling_review_cancellation(frm));
        }
        if (frm.doc.docstatus === 0) {
            frm.add_custom_button(__("Gợi ý phương án (BR-TCH-03)"), () => {
                if (!frm.doc.course_schedule) {
                    frappe.msgprint(__("Vui lòng chọn 'Buổi học cần nghỉ' trước khi xem gợi ý."));
                    return;
                }
                frappe.call({
                    method: "ling_ielts.ling_ielts.doctype.instructor_reschedule_request.instructor_reschedule_request.get_reschedule_suggestions",
                    args: {
                        course_schedule: frm.doc.course_schedule,
                        instructor: frm.doc.instructor,
                        request_name: frm.is_new() ? null : frm.doc.name
                    },
                    callback(r) {
                        if (r.message) {
                            ling_show_suggestions_dialog(frm, r.message);
                        }
                    }
                });
            });
        }
    }
});

async function ling_review_cancellation(frm) {
    const method = "ling_ielts.reschedule_reconciliation.";
    const { message: report } = await frappe.call({method: method + "inspect_cancellation", args: {name: frm.doc.name}});
    const esc = value => frappe.utils.escape_html(String(value ?? ""));
    const warning = report.blockers.length ? report.blockers.map(esc).join("<br>") : __("Chưa phát hiện trở ngại hoàn nguyên tự động.");
    const schedules = report.schedules.map(s => `<tr><td>${esc(s.name)}</td><td>${esc(s.schedule_date)}</td><td>${esc(s.from_time)}–${esc(s.to_time)}</td><td>${esc(s.instructor)}</td><td>${esc(s.custom_session_status)}</td></tr>`).join("");
    const attendance = report.attendance.map(a => `${esc(a.name)} — ${esc(a.student)} — ${esc(a.status)} (${esc(a.docstatus)})`).join("<br>") || __("Chưa có điểm danh.");
    const original = report.original ? `<p><strong>${__("Lịch gốc đã lưu:")}</strong> ${esc(report.original.schedule_date)} | ${esc(report.original.from_time)}–${esc(report.original.to_time)} | ${esc(report.original.instructor)} | ${esc(report.original.room || "Không có phòng")} | ${esc(report.original.custom_session_status)}</p>` : `<p>${__("Chưa có bản sao lịch gốc. Không lấy lịch hiện tại làm lịch gốc; hãy xác minh với hồ sơ và giáo viên.")}</p>`;
    const fields = [
        {fieldtype: "HTML", fieldname: "evidence", options: `<div class="alert alert-warning">${warning}</div>${original}
            <p>${__("Lịch hiện tại (hãy đối chiếu với hồ sơ/giáo viên):")}</p>
            <div class="table-responsive"><table class="table table-bordered"><thead><tr><th>ID</th><th>Ngày</th><th>Giờ</th><th>Giáo viên</th><th>Trạng thái</th></tr></thead><tbody>${schedules}</tbody></table></div><p>${attendance}</p>
            <p>${__("Giữ nguyên: chỉ hủy hiệu lực đơn; mọi lịch, buổi bù và điểm danh vẫn được giữ. Khôi phục: chỉ thực hiện khi lịch còn ở tương lai, chưa có điểm danh và không bị thay đổi tiếp.")}</p>`},
        {fieldtype: "Select", fieldname: "decision", label: __("Cách xử lý"), options: "\nKhôi phục lịch gốc\nGiữ nguyên lịch và điểm danh", reqd: 1},
        {fieldtype: "Small Text", fieldname: "reason", label: __("Lý do và căn cứ đối chiếu (hồ sơ, người xác nhận...)"), reqd: 1},
    ];
    if (report.missing_original) {
        fields.push({fieldtype: "Section Break", label: __("Lịch gốc đã xác minh — chỉ nhập khi chọn khôi phục"), depends_on: "eval:doc.decision=='Khôi phục lịch gốc'"});
        for (const [fieldname, fieldtype, label, options] of [
            ["schedule_date", "Date", "Ngày gốc"], ["from_time", "Time", "Từ giờ gốc"], ["to_time", "Time", "Đến giờ gốc"],
            ["instructor", "Link", "Giáo viên gốc", "Instructor"], ["room", "Link", "Phòng gốc", "Room"],
            ["custom_is_online", "Check", "Học online"], ["custom_session_status", "Select", "Trạng thái gốc", "\nĐã xếp\nĐã dạy\nNghỉ - chờ bù\nĐã dời lịch\nDạy bù"]]) {
            fields.push({fieldname, fieldtype, label: __(label), options,
                depends_on: "eval:doc.decision=='Khôi phục lịch gốc'"});
        }
    }
    fields.push({fieldtype: "Section Break"}, {fieldtype: "Check", fieldname: "confirmed", label: __("Tôi đã đối chiếu và chịu trách nhiệm về cách xử lý đã chọn"), reqd: 1});
    const dialog = new frappe.ui.Dialog({title: __("Đối chiếu trước khi hủy đơn"), size: "extra-large", fields,
        primary_action_label: __("Xác nhận hủy đơn"),
        async primary_action(data) {
            const original = {};
            if (report.missing_original && data.decision === "Khôi phục lịch gốc") {
                for (const key of ["schedule_date", "from_time", "to_time", "instructor", "room", "custom_is_online", "custom_session_status"]) original[key] = data[key] ?? null;
            }
            dialog.disable_primary_action();
            try {
                await frappe.call({method: method + "reconcile_and_cancel", args: {name: frm.doc.name, fingerprint: report.fingerprint,
                    decision: data.decision, reason: data.reason, confirmed: data.confirmed, original: JSON.stringify(original)}, freeze: true});
                dialog.hide();
                await frm.reload_doc();
                frappe.show_alert({message: __("Đã hủy đơn và lưu hồ sơ đối chiếu."), indicator: "green"});
            } finally { dialog.enable_primary_action(); }
        }
    });
    dialog.show();
}
