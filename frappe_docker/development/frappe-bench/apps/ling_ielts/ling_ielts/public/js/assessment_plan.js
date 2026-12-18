const IELTS_4_SKILLS = ["Listening", "Reading", "Writing", "Speaking"];

function hasExactIelts4Skills(frm) {
    const rows = frm.doc.assessment_criteria || [];
    if (rows.length !== IELTS_4_SKILLS.length) return false;
    return IELTS_4_SKILLS.every(
        (skill, idx) =>
            rows[idx].assessment_criteria === skill && Number(rows[idx].maximum_score) === 9
    );
}

function toggleCourseField(frm, is4) {
    frm.set_df_property("course", "hidden", is4 ? 1 : 0);
    frm.set_df_property("course", "reqd", is4 ? 0 : 1);
    if (is4 && frm.doc.docstatus === 0 && frm.doc.course) {
        frm.set_value("course", null);
    }
}

function fillIelts4SkillsRows(frm) {
    frappe.model.clear_table(frm.doc, "assessment_criteria");
    for (const skill of IELTS_4_SKILLS) {
        const row = frm.add_child("assessment_criteria");
        row.assessment_criteria = skill;
        row.maximum_score = 9;
    }
    frm.refresh_field("assessment_criteria");
}

function applyIelts4Skills(frm) {
    toggleCourseField(frm, true);
    if (frm.doc.docstatus !== 0) return;
    frm.set_df_property("maximum_assessment_score", "read_only", 1);
    if (Number(frm.doc.maximum_assessment_score) !== 9) {
        frm.set_value("maximum_assessment_score", 9);
    }
    if (!hasExactIelts4Skills(frm)) {
        fillIelts4SkillsRows(frm);
        frappe.call({
            method: "ling_ielts.ling_assessment.ensure_ielts_skill_criteria",
        });
    }
}

frappe.ui.form.on("Assessment Plan", {
    onload(frm) {
        if (
            frm.is_new() &&
            !frm._ling_initialized_4_skills &&
            !frm.doc.custom_is_ielts_4_skills &&
            !frm.doc.course &&
            !(frm.doc.assessment_criteria || []).length
        ) {
            frm._ling_initialized_4_skills = true;
            frm.set_value("custom_is_ielts_4_skills", 1);
        }
    },

    refresh(frm) {
        frm.toggle_reqd("assessment_group", false);
        frm.toggle_display("assessment_group", false);
        const is4 = Boolean(frm.doc.custom_is_ielts_4_skills);
        toggleCourseField(frm, is4);
        frm.set_df_property("maximum_assessment_score", "read_only", is4 ? 1 : 0);
        if (is4 && frm.doc.docstatus === 0) {
            applyIelts4Skills(frm);
        }
    },

    custom_is_ielts_4_skills(frm) {
        if (frm.doc.custom_is_ielts_4_skills) {
            applyIelts4Skills(frm);
        } else {
            toggleCourseField(frm, false);
            frm.set_df_property("maximum_assessment_score", "read_only", 0);
        }
    },

    course(frm) {
        if (frm.doc.custom_is_ielts_4_skills && frm.doc.docstatus === 0) {
            frappe.after_ajax(() => {
                if (frm.doc.custom_is_ielts_4_skills && frm.doc.docstatus === 0) {
                    applyIelts4Skills(frm);
                }
            });
        }
    },

    maximum_assessment_score(frm) {
        if (frm.doc.custom_is_ielts_4_skills && frm.doc.docstatus === 0) {
            frappe.after_ajax(() => {
                if (frm.doc.custom_is_ielts_4_skills && frm.doc.docstatus === 0) {
                    applyIelts4Skills(frm);
                }
            });
        }
    },
});
