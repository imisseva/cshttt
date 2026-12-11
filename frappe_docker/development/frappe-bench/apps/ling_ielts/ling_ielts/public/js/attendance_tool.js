/* Session identity comes from the server; do not trust client class filters. */
frappe.ui.form.on("Student Attendance Tool", {
    refresh(frm) {
        for (const field of ["based_on", "group_based_on", "student_group", "course_schedule", "date"])
            if (frm.fields_dict[field]) frm.set_df_property(field, "hidden", 1);
        frm.students_area?.hide();
        if (frm.ling_attendance_area) return;
        // The native students_html section hides itself until legacy filters
        // are filled. Mount our independent flow outside that section.
        const root = $('<div class="ling-attendance" style="padding:24px"></div>').appendTo(frm.layout.wrapper);
        frm.ling_attendance_area = root;
        const escape = value => frappe.utils.escape_html(String(value ?? ""));
        root.append('<h3>Điểm danh lớp học</h3><p class="text-muted">Chọn ngày và lớp/buổi dạy, sau đó đánh dấu có mặt hoặc vắng. Bản ghi đã có được giữ nguyên.</p>');
        const dateArea = $('<div style="max-width:280px"></div>').appendTo(root);
        const sessions = $('<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px;margin:20px 0"></div>').appendTo(root);
        const details = $('<div></div>').appendTo(root);
        let generation = 0;
        let selected;
        const call = (method, args) => frappe.call({method: `ling_ielts.api.attendance.${method}`, args}).then(r => r.message);
        async function openSession(session) {
            selected = session.name;
            details.html('<p>Đang tải học viên…</p>');
            const rows = await call("roster", {course_schedule: session.name});
            if (selected !== session.name) return;
            const labels = {Present: "Có mặt", Absent: "Vắng", Leave: "Nghỉ có phép"};
            details.html(`<h4>${escape(session.student_group)} · ${escape(String(session.from_time).slice(0,5))}–${escape(String(session.to_time).slice(0,5))}</h4>`);
            if (!rows.length) { details.append('<p class="text-muted">Lớp chưa có học viên đang theo học.</p>'); return; }
            const table = $('<table class="table table-bordered"><thead><tr><th>Học viên</th><th>Điểm danh</th></tr></thead><tbody></tbody></table>').appendTo(details);
            for (const row of rows) {
                const tr = $('<tr></tr>').appendTo(table.find('tbody'));
                $('<td></td>').text(row.student_name || row.student).appendTo(tr);
                const td = $('<td></td>').appendTo(tr);
                if (row.status) td.text(`${labels[row.status] || row.status} · Đã ghi nhận`);
                else {
                    const select = $('<select class="form-control"><option value="">Chưa chọn</option><option value="Present">Có mặt</option><option value="Absent">Vắng</option></select>').appendTo(td);
                    select.data('student', row.student);
                }
            }
            if (!rows.some(row => !row.status)) return;
            const toolbar = $('<div style="display:flex;gap:12px;flex-wrap:wrap"></div>').appendTo(details);
            $('<button class="btn btn-default">Tất cả chưa điểm danh: Có mặt</button>').appendTo(toolbar).on('click', () => details.find('select').val('Present'));
            const save = $('<button class="btn btn-primary">Lưu điểm danh</button>').appendTo(toolbar);
            save.on('click', () => {
                const students = details.find('select').toArray().map(el => ({student: $(el).data('student'), status: el.value}));
                if (students.some(row => !row.status)) { frappe.msgprint('Hãy chọn Có mặt hoặc Vắng cho các học viên chưa điểm danh.'); return; }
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
            details.empty(); sessions.html('<p>Đang tải lớp dạy…</p>');
            const rows = await call('classes', {date: date.get_value()});
            if (version !== generation) return;
            sessions.empty();
            if (!rows.length) { sessions.append('<p class="text-muted">Không có buổi dạy được phân công trong ngày này. Hãy chọn ngày khác hoặc kiểm tra Lịch buổi học.</p>'); return; }
            for (const session of rows) {
                const button = $('<button type="button" class="btn btn-default" style="text-align:left;white-space:normal;padding:20px"></button>').appendTo(sessions);
                button.html(`<strong>${escape(session.student_group)}</strong><br>${escape(session.course)}<br>${escape(String(session.from_time).slice(0,5))}–${escape(String(session.to_time).slice(0,5))}<br><small>${escape(session.instructor_name)}</small>`);
                button.on('click', () => {
                    sessions.find('button').removeClass('btn-primary'); button.addClass('btn-primary');
                    openSession(session).catch(() => details.html('<p>Không tải được học viên. Vui lòng chọn lại buổi học.</p>'));
                });
            }
        }
        let date;
        date = frappe.ui.form.make_control({parent: dateArea, df: {fieldtype: 'Date', fieldname: 'ling_date', label: 'Ngày dạy', change: () => { if (date) load().catch(() => sessions.html('<p>Không tải được lịch dạy.</p>')); }}, render_input: true});
        date.set_value(frappe.datetime.get_today());
    }
});
