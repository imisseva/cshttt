(() => {
    function openFullAssessmentForm(startDate, endDate, allDay) {
        if (!frappe.model.can_create("Assessment Plan")) return;
        const start = moment(startDate);
        const defaults = { schedule_date: start.format("YYYY-MM-DD") };
        if (!allDay) {
            defaults.from_time = start.format("HH:mm:ss");
            defaults.to_time = endDate
                ? moment(endDate).format("HH:mm:ss")
                : start.clone().add(1, "hour").format("HH:mm:ss");
        }
        frappe.model.with_doctype("Assessment Plan", () => {
            const doc = frappe.model.get_new_doc("Assessment Plan");
            Object.assign(doc, defaults);
            frappe.set_route("Form", "Assessment Plan", doc.name);
        });
    }

    frappe.views.calendar["Assessment Plan"] = {
        field_map: {
            start: "from_time",
            end: "to_time",
            id: "name",
            title: "title",
            allDay: "allDay",
        },
        gantt: false,
        order_by: "schedule_date",
        filters: [
            {
                fieldtype: "Link",
                fieldname: "student_group",
                options: "Student Group",
                label: __("Student Group"),
            },
            {
                fieldtype: "Link",
                fieldname: "course",
                options: "Course",
                label: __("Course"),
            },
            {
                fieldtype: "Link",
                fieldname: "examiner",
                options: "Instructor",
                label: __("Examiner"),
            },
            {
                fieldtype: "Select",
                fieldname: "custom_ling_assessment_kind",
                options: "\nTuần\nCuối tháng\nĐịnh kỳ\nGiữa kỳ\nCuối kỳ",
                label: __("Loại đánh giá Ling IELTS"),
            },
        ],
        get_events_method: "ling_ielts.ling_scheduling.get_assessment_plan_events",
        options: {
            dateClick(info) {
                openFullAssessmentForm(info.date, null, info.allDay);
            },
            select(info) {
                const allDay = info.end - info.start >= 86400000;
                openFullAssessmentForm(info.start, allDay ? null : info.end, allDay);
            },
        },
    };
})();
