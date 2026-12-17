function ling_compute_placement_band(frm) {
    const fields = ["listening", "reading", "writing", "speaking"];
    const values = fields.map((field) => frm.doc[field]);

    if (values.some((v) => v === null || v === undefined || v === "")) {
        return null;
    }

    const scores = values.map((v) => Number(v));
    if (scores.some((score) => !Number.isFinite(score) || score < 0 || score > 9)) {
        return null;
    }

    const average = scores.reduce((total, score) => total + score, 0) / 4;
    return Math.round(average * 2) / 2;
}

function ling_update_placement_band(frm) {
    const band = ling_compute_placement_band(frm);
    if (band === null) {
        frm.set_value({overall_band: null, suggested_program: null});
        return;
    }
    frm.set_value("overall_band", band);
    frappe.call({
        method: "ling_ielts.ling_ielts.doctype.ielts_placement_test.ielts_placement_test.get_suggested_program",
        args: { overall_band: band },
        callback(r) {
            if (ling_compute_placement_band(frm) === band) {
                frm.set_value("suggested_program", r.message || null);
            }
        }
    });
}

function ling_open_assign_class_dialog(frm, status) {
    const escape = frappe.utils.escape_html;
    const groups = status.student_groups || [];
    const available = groups.filter((g) => !g.already_joined);
    const enrolled = status.program_enrollment;
    const fee = status.fees;

    const statusLines = [
        `<strong>${__("Cấp độ đề xuất")}:</strong> ${escape(frm.doc.suggested_program)}`,
        `<strong>${__("Ghi danh khóa học")}:</strong> ${
            enrolled
                ? escape(enrolled.name) + (enrolled.docstatus === 1 ? ` (${__("Đã xác nhận")})` : ` (${__("Bản nháp")})`)
                : __("Chưa ghi danh")
        }`,
        `<strong>${__("Học phí")}:</strong> ${
            fee
                ? (fee.fully_paid ? __("Đã đóng đủ") : __("Còn nợ {0}", [format_currency(fee.outstanding_amount)]))
                : __("Chưa lập phiếu")
        }`
    ];

    const fields = [
        { fieldtype: "HTML", fieldname: "summary", options: `<div class="mb-3">${statusLines.join("<br>")}</div>` }
    ];

    if (available.length) {
        fields.push({
            fieldtype: "Select",
            fieldname: "student_group",
            label: __("Chọn lớp học phù hợp ({0})", [frm.doc.suggested_program]),
            reqd: 1,
            options: available.map((g) => ({
                value: g.name,
                label: `${g.name}${g.academic_year ? " · " + g.academic_year : ""} (${g.student_count}${g.max_strength ? "/" + g.max_strength : ""} HV)`
            })),
            default: available[0].name
        });
    } else {
        fields.push({
            fieldtype: "HTML",
            fieldname: "no_group",
            options: `<p class="text-muted">${
                groups.length
                    ? __("Học viên đã có mặt trong tất cả các lớp đang mở của cấp độ này.")
                    : __("Chưa có lớp học nào đang hoạt động cho cấp độ {0}.", [escape(frm.doc.suggested_program)])
            }</p>`
        });
    }

    const dialog = new frappe.ui.Dialog({
        title: __("Xếp lớp từ kết quả đầu vào"),
        fields,
        primary_action_label: available.length ? __("Xếp vào lớp đã chọn") : __("Tạo lớp mới cấp độ này"),
        primary_action(values) {
            if (!available.length) {
                dialog.hide();
                frappe.new_doc("Student Group", {
                    program: frm.doc.suggested_program,
                    group_based_on: "Batch"
                });
                return;
            }
            dialog.disable_primary_action();
            frappe.call({
                method: "ling_ielts.ling_ielts.doctype.ielts_placement_test.ielts_placement_test.assign_student_to_group",
                args: {
                    placement_test: frm.doc.name,
                    student_group: values.student_group
                },
                freeze: true,
                callback(r) {
                    dialog.hide();
                    if (!r.exc) {
                        frappe.show_alert({
                            message: __("Đã xếp học viên vào lớp {0}.", [values.student_group]),
                            indicator: "green"
                        });
                        frm.reload_doc();
                    }
                },
                always() {
                    dialog.enable_primary_action();
                }
            });
        },
        secondary_action_label: __("Mở danh sách lớp cấp độ này"),
        secondary_action() {
            dialog.hide();
            frappe.set_route("List", "Student Group", { program: frm.doc.suggested_program });
        }
    });
    dialog.show();
}

function ling_setup_placement_actions(frm) {
    if (frm.is_new() || !frm.doc.suggested_program) return;

    if (!frm.doc.student) {
        if (frappe.model.can_read("Student Group")) {
            frm.add_custom_button(__("Xem lớp theo cấp độ"), () => {
                frappe.set_route("List", "Student Group", { program: frm.doc.suggested_program });
            });
        }
        return;
    }

    const doc = frm.doc;
    frappe.call({
        method: "ling_ielts.ling_ielts.doctype.ielts_placement_test.ielts_placement_test.get_placement_enrollment_status",
        args: { placement_test: doc.name },
        callback(r) {
            const status = r.message;
            if (!status || frm.doc !== doc) return;

            const joined = (status.student_groups || []).filter((g) => g.already_joined).map((g) => g.name);
            const enrText = status.program_enrollment
                ? (status.program_enrollment.docstatus === 1 ? __("Đã ghi danh") : __("Ghi danh nháp"))
                : __("Chưa ghi danh");
            const feeText = status.fees
                ? (status.fees.fully_paid ? __("Đã đóng đủ học phí") : __("Chưa đóng đủ học phí"))
                : __("Chưa lập phiếu học phí");
            const classText = joined.length ? __("Đã xếp lớp: {0}", [joined.join(", ")]) : __("Chưa xếp lớp");

            frm.dashboard.set_headline_alert(
                __("Cấp độ {0}: {1} · {2} · {3}", [
                    frappe.utils.escape_html(status.program),
                    enrText,
                    feeText,
                    frappe.utils.escape_html(classText)
                ]),
                joined.length ? "green" : "blue"
            );

            if (frappe.model.can_read("Program Enrollment") &&
                (status.program_enrollment || frappe.model.can_create("Program Enrollment"))) {
                frm.add_custom_button(
                    status.program_enrollment ? __("Mở ghi danh khóa học") : __("Ghi danh khóa học"),
                    () => {
                        if (status.program_enrollment) {
                            frappe.set_route("Form", "Program Enrollment", status.program_enrollment.name);
                        } else {
                            frappe.new_doc("Program Enrollment", {
                                student: doc.student,
                                program: doc.suggested_program
                            });
                        }
                    },
                    __("Xếp lớp")
                );
            }

            if (frappe.model.can_read("Fees") && (status.fees || frappe.model.can_create("Fees"))) {
                frm.add_custom_button(
                    status.fees ? __("Mở phiếu học phí") : __("Lập phiếu học phí"),
                    () => {
                        if (status.fees) {
                            frappe.set_route("Form", "Fees", status.fees.name);
                        } else {
                            const opts = {
                                student: doc.student,
                                program: doc.suggested_program
                            };
                            if (status.program_enrollment && status.program_enrollment.docstatus === 1) {
                                opts.program_enrollment = status.program_enrollment.name;
                            }
                            frappe.new_doc("Fees", opts);
                        }
                    },
                    __("Xếp lớp")
                );
            }

            if (frappe.model.can_write("Student Group") || frappe.model.can_create("Student Group")) {
                frm.add_custom_button(__("Xếp vào lớp"), () => ling_open_assign_class_dialog(frm, status))
                    .addClass("btn-primary");
            } else if (frappe.model.can_read("Student Group")) {
                frm.add_custom_button(__("Xem lớp theo cấp độ"), () => {
                    frappe.set_route("List", "Student Group", { program: doc.suggested_program });
                });
            }
        }
    });
}

frappe.ui.form.on("IELTS Placement Test", {
    refresh(frm) {
        ling_setup_placement_actions(frm);
    },

    student(frm) {
        if (frm.doc.student) {
            frappe.db.get_value("Student", frm.doc.student, "student_name", (r) => {
                if (r && r.student_name) {
                    frm.set_value("candidate_name", r.student_name);
                }
            });
        }
    },

    listening(frm) {
        ling_update_placement_band(frm);
    },

    reading(frm) {
        ling_update_placement_band(frm);
    },

    writing(frm) {
        ling_update_placement_band(frm);
    },

    speaking(frm) {
        ling_update_placement_band(frm);
    },

    validate(frm) {
        const band = ling_compute_placement_band(frm);
        if (band !== null) {
            frm.set_value("overall_band", band);
        }
    }
});
