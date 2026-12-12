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

frappe.ui.form.on("IELTS Placement Test", {
    refresh(frm) {
        frm.add_custom_button(__("Tính band"), () => {
            const band = ling_compute_placement_band(frm);
            if (band === null) {
                frappe.throw(__("Vui lòng nhập đủ 4 kỹ năng trong thang điểm 0–9."));
            }
            frm.set_value("overall_band", band);
        });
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
