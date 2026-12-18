/* Session identity comes from the server; do not trust client class filters. */
frappe.ui.form.on("Student Attendance Tool", {
    refresh(frm) {
        for (const field of ["based_on", "group_based_on", "student_group", "course_schedule", "date"])
            if (frm.fields_dict[field]) frm.set_df_property(field, "hidden", 1);
        frm.students_area?.hide();
        if (frm.ling_attendance_area) return;
        // The native students_html section hides itself until legacy filters
        // are filled. Mount our independent flow outside that section.
        const root = $('<div class="ling-att"></div>').appendTo(frm.layout.wrapper);
        frm.ling_attendance_area = root;
        const escape = value => frappe.utils.escape_html(String(value ?? ""));
        const header = $('<div class="ling-att-header"></div>').appendTo(root);
        header.append(
            '<div><h3>Điểm danh lớp học</h3>' +
            '<p>Chọn ngày và buổi dạy bên dưới, sau đó đánh dấu có mặt hoặc vắng. Bản ghi đã có được giữ nguyên.</p></div>'
        );
        const dateArea = $('<div class="ling-att-date"></div>').appendTo(header);
        const sessions = $('<div class="ling-att-grid"></div>').appendTo(root);
        const details = $('<div></div>').appendTo(root);
        let generation = 0;
        let selected;
        const call = (method, args) => frappe.call({method: `ling_ielts.api.attendance.${method}`, args}).then(r => r.message);

        async function openSession(session) {
            selected = session.name;
            details.html('<div class="ling-att-empty">Đang tải danh sách học viên…</div>');
            const rows = await call("roster", {course_schedule: session.name});
            if (selected !== session.name) return;
            const labels = {Present: "Có mặt", Absent: "Vắng", Leave: "Nghỉ có phép"};
            const pillClass = {Present: "is-present", Absent: "is-absent", Leave: "is-leave"};
            const panel = $('<div class="ling-att-panel"></div>');
            details.empty().append(panel);

            const timeRange = `${String(session.from_time).slice(0, 5)}–${String(session.to_time).slice(0, 5)}`;
            const recorded = rows.filter(r => r.status).length;
            const head = $('<div class="ling-att-panel-head"></div>').appendTo(panel);
            head.append(
                `<h4>${escape(session.student_group)} · ${escape(session.course)} · ${escape(timeRange)}</h4>` +
                `<span class="ling-att-badge">Đã điểm danh ${recorded}/${rows.length} học viên</span>`
            );
            if (!rows.length) {
                panel.append('<div class="ling-att-empty">Lớp chưa có học viên đang theo học.</div>');
                return;
            }

            const table = $('<table class="ling-att-table"><thead><tr><th style="width:52px">#</th><th>Học viên</th><th style="width:260px">Điểm danh</th></tr></thead><tbody></tbody></table>').appendTo(panel);
            const pendingState = new Map();
            rows.forEach((row, idx) => {
                const tr = $('<tr></tr>').appendTo(table.find('tbody'));
                $('<td class="text-muted"></td>').text(idx + 1).appendTo(tr);
                $('<td><strong></strong></td>').find('strong').text(row.student_name || row.student).end().appendTo(tr);
                const td = $('<td></td>').appendTo(tr);
                if (row.status) {
                    const cls = pillClass[row.status] || "";
                    td.html(`<span class="ling-att-pill ${cls}">${escape(labels[row.status] || row.status)}</span> <span class="ling-att-badge" style="margin-left:6px">Đã ghi nhận</span>`);
                } else {
                    pendingState.set(row.student, "");
                    const wrap = $('<div class="ling-att-choices"></div>').appendTo(td);
                    for (const [val, text] of [["Present", "Có mặt"], ["Absent", "Vắng"]]) {
                        const choice = $(`<button type="button" class="ling-att-choice" data-choice="${val}" aria-pressed="false"></button>`).text(text).appendTo(wrap);
                        choice.on('click', () => {
                            pendingState.set(row.student, val);
                            wrap.find('.ling-att-choice').removeClass('is-active').attr('aria-pressed', 'false');
                            choice.addClass('is-active').attr('aria-pressed', 'true');
                        });
                    }
                }
            });
            if (!pendingState.size) return;

            const toolbar = $('<div class="ling-att-actions"></div>').appendTo(panel);
            $('<button type="button" class="btn btn-default">Tất cả chưa điểm danh: Có mặt</button>').appendTo(toolbar).on('click', () => {
                for (const student of pendingState.keys()) pendingState.set(student, 'Present');
                panel.find('.ling-att-choices').each((_, el) => {
                    $(el).find('.ling-att-choice').removeClass('is-active').attr('aria-pressed', 'false');
                    $(el).find('[data-choice="Present"]').addClass('is-active').attr('aria-pressed', 'true');
                });
            });
            const save = $('<button type="button" class="btn btn-primary">Lưu điểm danh</button>').appendTo(toolbar);
            save.on('click', () => {
                const students = Array.from(pendingState.entries()).map(([student, status]) => ({student, status}));
                if (students.some(row => !row.status)) {
                    frappe.msgprint('Hãy chọn Có mặt hoặc Vắng cho các học viên chưa điểm danh.');
                    return;
                }
                const present = students.filter(row => row.status === 'Present').length;
                frappe.confirm(`Lưu điểm danh: ${present} có mặt, ${students.length - present} vắng?`, async () => {
                    save.prop('disabled', true);
                    try {
                        await call('save', {course_schedule: session.name, students: JSON.stringify(students)});
                        frappe.show_alert({message: 'Đã lưu điểm danh', indicator: 'green'});
                        await openSession(session);
                    } finally { save.prop('disabled', false); }
                });
            });
        }

        async function load() {
            const version = ++generation;
            selected = null;
            details.empty();
            sessions.html('<div class="ling-att-empty">Đang tải lớp dạy…</div>');
            const rows = await call('classes', {date: date.get_value()});
            if (version !== generation) return;
            sessions.empty();
            if (!rows.length) {
                sessions.append('<div class="ling-att-empty">Không có buổi dạy được phân công trong ngày này. Hãy chọn ngày khác hoặc kiểm tra Lịch buổi học.</div>');
                return;
            }
            for (const session of rows) {
                const timeRange = `${String(session.from_time).slice(0, 5)}–${String(session.to_time).slice(0, 5)}`;
                const card = $('<button type="button" class="ling-att-card"></button>').appendTo(sessions);
                card.html(
                    `<div class="ling-att-card-top">` +
                        `<span class="ling-att-time">${escape(timeRange)}</span>` +
                        `<span class="ling-att-badge">${escape(session.custom_session_status || "Đã xếp")}</span>` +
                    `</div>` +
                    `<div class="ling-att-class">${escape(session.student_group)}</div>` +
                    `<div class="ling-att-course">${escape(session.course)}</div>` +
                    `<div class="ling-att-teacher">${escape(session.instructor_name || "")}</div>`
                );
                card.on('click', () => {
                    sessions.find('.ling-att-card').removeClass('is-selected');
                    card.addClass('is-selected');
                    openSession(session).catch(() => details.html('<div class="ling-att-empty">Không tải được học viên. Vui lòng chọn lại buổi học.</div>'));
                });
            }
            details.html('<div class="ling-att-empty">Chọn một buổi học phía trên để xem danh sách học viên và điểm danh.</div>');
        }

        let date;
        date = frappe.ui.form.make_control({
            parent: dateArea,
            df: {
                fieldtype: 'Date',
                fieldname: 'ling_date',
                label: 'Ngày dạy',
                change: () => { if (date) load().catch(() => sessions.html('<div class="ling-att-empty">Không tải được lịch dạy.</div>')); }
            },
            render_input: true
        });
        date.set_value(frappe.datetime.get_today());
    }
});
