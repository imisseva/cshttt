const IELTS_4_SKILLS = ["Listening", "Reading", "Writing", "Speaking"];

function ensureDefaultGradingScale(frm) {
    const fallback = frappe.boot.ling_access?.default_grading_scale;
    if (frm.doc.docstatus === 0 && !frm.doc.grading_scale && fallback) {
        frm.set_value("grading_scale", fallback);
    }
}

function computeIeltsBandFromDetails(frm) {
    const bySkill = {};
    for (const row of frm.doc.details || []) {
        if (row.assessment_criteria) {
            bySkill[row.assessment_criteria] = row.score;
        }
    }
    const values = IELTS_4_SKILLS.map((skill) => bySkill[skill]);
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

function applyIelts4SkillsMode(frm, enabled) {
    frm._ling_is_4_skills = Boolean(enabled);
    frm.set_df_property("course", "hidden", frm._ling_is_4_skills ? 1 : 0);
    frm.set_df_property(
        "total_score",
        "label",
        frm._ling_is_4_skills ? __("Overall Band (IELTS)") : __("Total Score")
    );
    if (!frm._ling_is_4_skills) return;

    if (frm.doc.docstatus === 0 && Number(frm.doc.maximum_score) !== 9) {
        frm.set_value("maximum_score", 9);
    }
    if (frm.doc.docstatus === 0) {
        updateOverallBand(frm);
    }
}

function syncPlanMode(frm) {
    if (!frm.doc.assessment_plan) {
        applyIelts4SkillsMode(frm, false);
        return;
    }
    frappe.db.get_value(
        "Assessment Plan",
        frm.doc.assessment_plan,
        "custom_is_ielts_4_skills",
        (r) => {
            applyIelts4SkillsMode(frm, Boolean(r && Number(r.custom_is_ielts_4_skills)));
        }
    );
}

function updateOverallBand(frm) {
    if (!frm._ling_is_4_skills) return;
    const band = computeIeltsBandFromDetails(frm);
    if (band === null) {
        if (frm.doc.total_score !== null && frm.doc.total_score !== undefined) {
            frm.set_value("total_score", null);
        }
        return;
    }
    if (Number(frm.doc.maximum_score) !== 9) {
        frm.set_value("maximum_score", 9);
    }
    if (Number(frm.doc.total_score) !== band) {
        frm.set_value("total_score", band);
    }
}

frappe.ui.form.on("Assessment Result", {
    refresh(frm) {
        frm.toggle_display("assessment_group", false);
        ensureDefaultGradingScale(frm);
        syncPlanMode(frm);
        if (frm.doc.docstatus !== 1) return;
        if (!frappe.model.can_create("Level Transfer Request")) return;
        frm.add_custom_button(__("Đề xuất chuyển cấp"), () => {
            frappe.new_doc("Level Transfer Request", {
                student: frm.doc.student,
                current_student_group: frm.doc.student_group,
                current_program: frm.doc.program,
            });
        });
    },

    assessment_plan(frm) {
        ensureDefaultGradingScale(frm);
        syncPlanMode(frm);
        frappe.after_ajax(() => {
            if (frm._ling_is_4_skills && frm.doc.docstatus === 0) {
                updateOverallBand(frm);
            }
        });
    },

    validate(frm) {
        if (frm._ling_is_4_skills) {
            updateOverallBand(frm);
        }
    },
});

frappe.ui.form.on("Assessment Result Detail", {
    score(frm, cdt, cdn) {
        if (!frm._ling_is_4_skills) return;
        const row = locals[cdt][cdn];
        if (row.score !== null && row.score !== undefined && row.score !== "") {
            const val = Number(row.score);
            if (!Number.isFinite(val) || val < 0 || val > 9) {
                frappe.msgprint({
                    message: __("Điểm kỹ năng {0} phải nằm trong thang 0–9.", [row.assessment_criteria || ""]),
                    indicator: "red",
                });
                frappe.model.set_value(cdt, cdn, "score", null);
                updateOverallBand(frm);
                return;
            }
        }
        updateOverallBand(frm);
    },
});
