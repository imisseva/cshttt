/* Native Desk page, using existing business forms and a permission-filtered read API. */
(() => {
    const e = (value) => lingUI.escape(value);
    const i = (name) => lingUI.icon(name);
    const prettyDate = (value, options = {}) => new Intl.DateTimeFormat("vi-VN", {day: "numeric", month: "long", ...options}).format(new Date(value + "T12:00:00"));
    const shiftDate = (value, days) => {
        const date = new Date(value + "T12:00:00");
        date.setDate(date.getDate() + days);
        return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
    };
    const time = (value) => value ? String(value).slice(0, 5) : "Chưa có giờ";
    const empty = (title, message, icon = "calendar") => `<div class="ling-empty"><span class="ling-empty-icon">${i(icon)}</span><strong>${e(title)}</strong><p>${e(message)}</p></div>`;
    const link = (doctype, label, className = "ling-link", name) => `<a class="${className}" href="${e(lingUI.href(doctype, name))}">${e(label)}${i("arrow")}</a>`;
    const count = (metric) => metric.available ? `<span data-ling-counter="${metric.value}">${metric.value}</span>${metric.limited ? "+" : ""}` : "—";
    const metric = (title, data, icon, color, doctype, subtitle) => `<article class="ling-card ling-metric ${color}">
        <div class="ling-card-top"><span class="ling-icon-tile">${i(icon)}</span><span class="ling-kicker">${e(title)}</span>${data.available ? `<a class="ling-circle" href="${e(lingUI.href(doctype))}" aria-label="Mở ${e(title)}">${i("arrow")}</a>` : ""}</div>
        <div class="ling-metric-value">${count(data)}</div><p class="ling-caption">${data.available ? e(subtitle) : "Không có quyền đọc dữ liệu"}</p></article>`;

    lingUI.Dashboard = class {
        constructor(page) {
            this.page = page;
            this.root = $('<main class="ling-dashboard" aria-label="Trang tổng quan Ling IELTS"></main>').appendTo(page.main)[0];
            this.request = 0;
            this.filter = "";
            this.page.set_title("Tổng quan");
            this.root.addEventListener("click", (event) => {
                const button = event.target.closest("[data-ling-action]");
                if (!button) return;
                const action = button.dataset.lingAction;
                if (action === "refresh") this.load(this.date);
                if (action === "previous") this.load(shiftDate(this.date, -7));
                if (action === "next") this.load(shiftDate(this.date, 7));
                if (action === "today") this.load(this.data.today);
                if (action === "day") this.load(button.dataset.date);
                if (action === "create") frappe.new_doc(button.dataset.doctype);
            });
            this.root.addEventListener("change", (event) => {
                if (event.target.matches("[data-ling-date]") && event.target.value) this.load(event.target.value);
            });
            this.root.addEventListener("input", (event) => {
                if (!event.target.matches("[data-ling-search]")) return;
                this.filter = event.target.value;
                this.filterModules();
            });
            this._onKeyDown = (event) => {
                if (!this.root.isConnected) return;
                const search = this.root.querySelector("[data-ling-search]");
                if (!search) return;
                if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey) {
                    const tag = document.activeElement?.tagName;
                    if (tag !== "INPUT" && tag !== "TEXTAREA" && tag !== "SELECT" && !document.activeElement?.isContentEditable) {
                        event.preventDefault();
                        search.focus();
                    }
                } else if (event.key === "Escape" && document.activeElement === search && search.value) {
                    this.filter = "";
                    search.value = "";
                    this.filterModules();
                }
            };
            document.addEventListener("keydown", this._onKeyDown);
        }

        show() {
            if (!this.loadedAt || Date.now() - this.loadedAt > 60000) this.load(this.date);
        }

        async load(date) {
            const request = ++this.request;
            const active = document.activeElement;
            let restoreFocus = null;
            if (this.root.contains(active)) {
                if (active.matches("[data-ling-date]")) restoreFocus = "[data-ling-date]";
                else if (active.dataset.lingAction) {
                    restoreFocus = `[data-ling-action="${CSS.escape(active.dataset.lingAction)}"]`;
                    if (active.dataset.date) restoreFocus += `[data-date="${CSS.escape(active.dataset.date)}"]`;
                }
            }
            this.root.setAttribute("aria-busy", "true");
            if (!this.data) {
                this.root.innerHTML = `<div class="ling-loading" role="status"><span class="ling-kicker">Ling IELTS</span><h2>Đang mở không gian làm việc</h2><div class="ling-skeleton-grid">${[7, 5, 3, 3, 6].map(n => `<div class="ling-skeleton" style="grid-column:span ${n}"></div>`).join("")}</div></div>`;
            } else {
                this.root.querySelectorAll("[data-ling-action=refresh]").forEach(button => {
                    button.disabled = true;
                    button.setAttribute("aria-label", "Đang làm mới dữ liệu");
                    button.title = "Đang làm mới dữ liệu";
                });
            }
            try {
                const response = await frappe.call({method: "ling_ielts.api.dashboard.get_overview", args: {date: date || null}, silent: true});
                if (request !== this.request) return;
                this.data = response.message;
                this.date = this.data.date;
                this.loadedAt = Date.now();
                this.render();
                if (restoreFocus) this.root.querySelector(restoreFocus)?.focus({preventScroll: true});
            } catch (error) {
                if (request !== this.request) return;
                // Do not leave another user's old figures visible after login/permission changes.
                this.data = null;
                this.root.innerHTML = `<section class="ling-card ling-error" role="alert">${empty("Chưa tải được dữ liệu", "Kiểm tra kết nối hoặc quyền truy cập rồi thử lại.", "shield")}<button class="ling-button ling-button-dark" data-ling-action="refresh">${i("refresh")}Thử lại</button></section>`;
            } finally {
                if (request === this.request) this.root.setAttribute("aria-busy", "false");
            }
        }

        render() {
            const d = this.data;
            const rows = d.schedule.rows;
            const kind = d.access?.persona || "staff";
            const label = d.access?.label || "Nhân viên";
            const views = {
                manager: {title:"Tổng quan điều hành", hero:"Điều hành trung tâm.<br>Gọn trong một màn hình", description:"Theo dõi lớp học, nhân sự và các đơn chờ duyệt theo quyền.", students:"Học viên", classes:"Lớp đang hoạt động", pending:"Công việc chờ xử lý"},
                teacher: {title:"Không gian giảng dạy", hero:"Lớp phụ trách.<br>Nhịp dạy mỗi ngày", description:"Xem lịch dạy, điểm danh buổi học và chấm bài được phân công.", students:"Học viên phụ trách", classes:"Lớp phụ trách", pending:"Đề nghị & đơn theo dõi"},
                student: {title:"Hành trình học tập", hero:"Lịch học của tôi.<br>Tiến bộ mỗi ngày", description:"Xem lớp học, điểm số, học phí và gửi đơn xin nghỉ.", students:"Hồ sơ của tôi", classes:"Lớp của tôi", pending:"Đề nghị của tôi"},
                guardian: {title:"Đồng hành cùng con", hero:"Theo sát việc học.<br>Đồng hành cùng con", description:"Lịch học, kết quả và học phí từ các hồ sơ đã liên kết.", students:"Hồ sơ con", classes:"Lớp của con", pending:"Đơn liên quan đến con"},
                staff: {title:"Không gian nghiệp vụ", hero:"Không gian vận hành<br>theo vai trò", description:"Công việc và dữ liệu trong phạm vi được phân quyền.", students:"Học viên", classes:"Lớp học", pending:"Công việc theo dõi"}
            };
            const view = views[kind] || views.staff;
            const dayRows = rows.filter(row => row.schedule_date === d.date);
            const now = new Date();
            const nowTime = `${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;
            const next = rows.find(row => row.schedule_date > d.date || (row.schedule_date === d.date && (d.date !== d.today || time(row.to_time) >= nowTime)));
            const permitted = new Set(d.navigation.flatMap(group => group.items.map(item => item.doctype)));
            const creation = d.navigation.flatMap(group => group.items).filter(item => item.can_create);
            const quickOrder = kind === "teacher"
                ? ["Assessment Result", "Student Leave Application", "Instructor Reschedule Request", "Instructor Availability", "IELTS Placement Test"]
                : ["Student", "Course Schedule", "IELTS Placement Test", "Level Transfer Request", "Student Leave Application", "Instructor Availability"];
            const quick = quickOrder.map(dt => creation.find(item => item.doctype === dt)).filter(Boolean).slice(0, 4);
            const pendingTypes = [
                permitted.has("Level Transfer Request") && "Chuyển cấp độ",
                permitted.has("Instructor Reschedule Request") && "Đổi lịch",
                permitted.has("Student Leave Application") && "Xin nghỉ"
            ].filter(Boolean);
            const pendingSummary = pendingTypes.length ? pendingTypes.join(" · ") : "Theo dõi theo quyền được cấp";
            const heroPrimaryCta = kind === "teacher" && permitted.has("Student Attendance Tool")
                ? `${link("Student Attendance Tool", "Điểm danh lớp", "ling-button ling-button-dark")}${permitted.has("Course Schedule") ? link("Course Schedule", "Xem lịch dạy", "ling-button ling-button-white") : ""}`
                : `${permitted.has("Course Schedule") ? link("Course Schedule", "Khám phá lịch học", "ling-button ling-button-dark") : ""}`;
            const moduleIcons = ["sparkle", "users", "calendar", "wallet", "check", "shield"];
            this.root.innerHTML = `
                <header class="ling-heading">
                    <div><h1>${e(view.title)}</h1><p>${e(label)} · Dữ liệu trong phạm vi được phân quyền</p></div>
                    <div class="ling-heading-tools"><span class="ling-live"><span></span>Dữ liệu hệ thống</span><button class="ling-circle ling-refresh" data-ling-action="refresh" aria-label="Làm mới dữ liệu" title="Làm mới dữ liệu">${i("refresh")}</button></div>
                </header>
                <div class="ling-bento">
                    <section class="ling-card ling-hero">
                        <div class="ling-hero-copy"><span class="ling-pill ling-pill-white">${i("shield")}${e(label)}</span><h2>${view.hero}</h2><p>${view.description}</p>
                        <div class="ling-hero-actions">${heroPrimaryCta}<a class="ling-text-link" href="#ling-modules">Các phân hệ ${i("arrow")}</a></div></div>
                        <div class="ling-hero-art" aria-hidden="true"><div class="ling-art-ring"></div><div class="ling-art-tile">${i("book")}<span>Học hỏi.<br>Kết nối.<br>Tiến bộ</span></div></div>
                    </section>
                    <section class="ling-card ling-next"><div class="ling-card-top"><span class="ling-kicker">${d.date === d.today ? "Buổi học tiếp theo" : "Trong tuần đang xem"}</span><span class="ling-icon-tile">${i("calendar")}</span></div>
                        ${!d.schedule.available ? empty("Lịch học được giới hạn", "Tài khoản chưa có quyền xem lịch", "shield") : next ? `
                        <div class="ling-next-time">${e(time(next.from_time))}<span>— ${e(time(next.to_time))}</span></div><h3>${e(next.course || next.student_group || "Buổi học")}</h3><p>${e(prettyDate(next.schedule_date, {weekday: "long"}))}</p><div class="ling-next-meta"><span>${i("users")}${e(next.student_group || "Chưa có lớp")}</span><span>${i("book")}${e(next.room || (next.custom_is_online ? "Trực tuyến" : "Chưa có phòng"))}</span></div><div class="ling-next-actions">${link("Course Schedule", "Chi tiết buổi học", "ling-button ling-button-white", next.name)}${kind === "teacher" && permitted.has("Student Attendance Tool") ? link("Student Attendance Tool", "Điểm danh", "ling-button ling-button-dark") : ""}</div>` : empty("Chưa có buổi học tiếp theo", "Không có buổi học tiếp theo trong tuần đang xem")}
                    </section>
                    ${metric(view.students, d.counts.students, "users", "ling-students", "Student", "Hồ sơ có thể truy cập")}
                    ${metric(view.classes, d.counts.classes, "book", "ling-classes", "Student Group", "Lớp đang hoạt động")}
                    <section class="ling-card ling-pending-kpi"><div><span class="ling-kicker">Cần theo dõi</span><h3>${e(view.pending)}</h3><p>${e(pendingSummary)}</p><a class="ling-text-link" href="#ling-pending">Xem danh sách ${i("arrow")}</a></div><div class="ling-pending-number">${count(d.counts.pending)}<span>${d.counts.pending.available ? "đơn chờ duyệt" : "chưa có quyền đọc"}</span></div></section>
                    <section class="ling-card ling-week"><div class="ling-section-heading"><div><span class="ling-kicker">Nhịp học trong tuần</span><h3>Lịch học theo ngày</h3></div><div class="ling-week-nav"><button class="ling-circle" data-ling-action="previous" aria-label="Tuần trước"><span class="ling-flip">${i("chevron")}</span></button><span>${e(prettyDate(d.week_start, {month: "numeric"}))} – ${e(prettyDate(d.week_end, {month: "numeric"}))}</span><button class="ling-circle" data-ling-action="next" aria-label="Tuần sau">${i("chevron")}</button></div></div>
                        ${this.weekChart(rows)}<div class="ling-chart-footer"><span><span class="ling-legend-dot"></span>Số buổi học theo ngày${d.schedule.limited ? " · Dữ liệu giới hạn" : ""}</span><span>${d.schedule.available ? rows.length + (d.schedule.limited ? "+" : "") + " buổi / tuần" : "Chưa có quyền đọc"}</span></div></section>
                    <section class="ling-card ling-quick"><span class="ling-icon-tile">${i("plus")}</span><span class="ling-kicker">Lối tắt</span><h3>${kind === "student" ? "Gửi yêu cầu<br>học tập" : kind === "guardian" ? "Theo dõi<br>hành trình con" : kind === "teacher" ? "Tác vụ<br>giảng dạy" : "Tạo mới<br>nghiệp vụ"}</h3><div class="ling-quick-list">${quick.length ? quick.map(item => `<button data-ling-action="create" data-doctype="${e(item.doctype)}">${e(__(item.label))}${i("plus")}</button>`).join("") : `<p>Bạn đang ở chế độ xem. Mở các phân hệ bên dưới để tiếp tục</p>`}</div></section>
                    <section class="ling-card ling-schedule"><div class="ling-section-heading"><div><span class="ling-kicker">Lịch chi tiết</span><h3>Lịch trong ngày <span class="ling-small-count">${dayRows.length}${d.schedule.limited ? "+" : ""}</span></h3></div><div class="ling-date-controls"><button class="ling-text-button" data-ling-action="today">Hôm nay</button><label class="ling-date"><span class="sr-only">Chọn ngày xem lịch</span><input type="date" value="${d.date}" data-ling-date></label></div></div>
                        ${!d.schedule.available ? empty("Chưa có quyền xem lịch", "Các buổi học chỉ xuất hiện khi tài khoản có quyền đọc", "shield") : dayRows.length ? `<div class="ling-timeline">${dayRows.map(row => this.scheduleRow(row)).join("")}</div>` : empty("Hôm nay lịch đang trống", "Chọn ngày khác trong tuần để xem các buổi học đã xếp")}
                    </section>
                    <section class="ling-card ling-tasks" id="ling-pending"><div class="ling-section-heading"><div><span class="ling-kicker">Hàng đợi nghiệp vụ</span><h3>${kind === "manager" ? "Đơn cần xử lý" : e(view.pending)}</h3></div><span class="ling-icon-tile">${i("bell")}</span></div>
                        ${d.pending.length ? `<div class="ling-task-list">${d.pending.map(row => `<a class="ling-task" href="${e(lingUI.href(row.doctype, row.name))}"><span class="ling-task-dot"></span><div><strong>${e(({"Level Transfer Request": "Đề xuất chuyển cấp", "Instructor Reschedule Request": "Giáo viên đổi lịch", "Student Leave Application": "Học viên xin nghỉ"})[row.doctype])}</strong><span>${e(row.student_name || row.instructor || row.name)}</span></div><span class="ling-status">Chờ duyệt</span>${i("chevron")}</a>`).join("")}</div>` : empty(d.counts.pending.available ? "Không có đơn chờ duyệt" : "Dữ liệu đang được giới hạn", d.counts.pending.available ? "Các đơn chờ xử lý sẽ xuất hiện tại đây theo quyền truy cập" : "Tài khoản chưa có quyền đọc những nhóm đơn này", "check")}
                        <p class="ling-caption">Hiển thị tối đa 6 đơn. Mở từng mục để xem trạng thái và thao tác theo quyền</p>
                    </section>
                </div>
                <section class="ling-modules-section" id="ling-modules"><div class="ling-section-heading"><div><span class="ling-kicker">Danh mục phân hệ</span><h2>Mỗi nghiệp vụ một lối vào</h2></div><label class="ling-module-search">${i("search")}<span class="sr-only">Tìm phân hệ</span><input type="search" data-ling-search placeholder="Tìm phân hệ (/)" value="${e(this.filter)}"></label></div>
                    <div class="ling-module-grid">${d.navigation.map((group, index) => `<article class="ling-card ling-module ling-module-${index % 6}" data-ling-module><div class="ling-module-heading"><span class="ling-icon-tile">${i(moduleIcons[index % 6])}</span><h3>${e(__(group.label))}</h3></div><div class="ling-module-links">${group.items.map(item => `<a data-ling-module-link href="${e(lingUI.href(item.doctype))}">${e(__(item.label))}${i("arrow")}</a>`).join("")}</div></article>`).join("")}</div><p class="ling-search-empty" hidden role="status">Không tìm thấy phân hệ phù hợp. Thử từ khóa khác</p>
                </section><footer class="ling-dashboard-footer"><span>${i("shield")}Dữ liệu theo quyền truy cập${d.schedule.limited || Object.values(d.counts).some(m => m.limited) ? ` · Tối đa ${d.row_limit} bản ghi mỗi nhóm` : ""}</span><a href="/desk/ling-ielts">Mở các nghiệp vụ ${i("arrow")}</a><span role="status">Cập nhật ${e(new Intl.DateTimeFormat("vi-VN", {hour: "2-digit", minute: "2-digit"}).format(new Date()))}</span></footer>`;
            this.filterModules();
            this.animateCounters();
        }

        weekChart(rows) {
            const d = this.data;
            if (!d.schedule.available) return empty("Chưa thể hiển thị biểu đồ", "Không có quyền đọc lịch học.", "shield");
            const days = Array.from({length: 7}, (_, n) => {
                const date = shiftDate(d.week_start, n);
                return {date, label: n === 6 ? "CN" : "T" + (n + 2), count: rows.filter(row => row.schedule_date === date).length};
            });
            const max = Math.max(1, ...days.map(day => day.count));
            return `<div class="ling-chart" role="group" aria-label="Số buổi học theo ngày, chọn một cột để xem lịch"><div class="ling-chart-grid" aria-hidden="true"></div>${days.map(day => `<button class="ling-chart-day ${day.date === d.date ? "is-selected" : ""}" data-ling-action="day" data-date="${day.date}" aria-label="${e(prettyDate(day.date))}: ${day.count} buổi học" aria-pressed="${day.date === d.date}"><span class="ling-bar-number">${day.count}</span><span class="ling-bar-track"><span class="ling-bar ${day.count ? "" : "is-zero"}" style="--bar-height:${(day.count / max) * 100}%"></span></span><span class="ling-day-label">${day.label}</span><span class="ling-day-date">${new Date(day.date + "T12:00:00").getDate()}</span></button>`).join("")}</div>`;
        }

        scheduleRow(row) {
            return `<a class="ling-timeline-row" href="${e(lingUI.href("Course Schedule", row.name))}"><div class="ling-timeline-time"><strong>${e(time(row.from_time))}</strong><span>${e(time(row.to_time))}</span></div><span class="ling-timeline-line"></span><div class="ling-timeline-content"><strong>${e(row.course || row.student_group || "Buổi học")}</strong><span>${e(row.student_group || "Chưa có lớp")}<span class="ling-meta-divider">/</span>${e(row.instructor_name || "Chưa có thông tin giáo viên")}</span></div><div class="ling-timeline-end"><span class="ling-status ling-status-blue">${e(row.custom_session_status || "Đã xếp lịch")}</span><span>${e(row.room || (row.custom_is_online ? "Trực tuyến" : "Chưa có phòng"))}</span></div><span class="ling-row-arrow">${i("arrow")}</span></a>`;
        }

        filterModules() {
            const normalize = value => value.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
            const query = normalize(this.filter);
            let found = false;
            this.root.querySelectorAll("[data-ling-module]").forEach(card => {
                const groupMatches = normalize(card.querySelector("h3").textContent).includes(query);
                let any = false;
                card.querySelectorAll("[data-ling-module-link]").forEach(anchor => {
                    const matches = groupMatches || normalize(anchor.textContent).includes(query);
                    anchor.hidden = !matches;
                    any ||= matches;
                });
                card.hidden = !any;
                found ||= any;
            });
            const state = this.root.querySelector(".ling-search-empty");
            if (state) state.hidden = found;
        }

        animateCounters() {
            if (lingUI.reduced()) return;
            const began = performance.now();
            const nodes = [...this.root.querySelectorAll("[data-ling-counter]")];
            const tick = now => {
                if (!this.root.isConnected) return;
                const ratio = Math.min(1, (now - began) / 320);
                nodes.forEach(node => node.textContent = Math.round(Number(node.dataset.lingCounter) * (1 - Math.pow(1 - ratio, 3))));
                if (ratio < 1) requestAnimationFrame(tick);
            };
            requestAnimationFrame(tick);
        }
    };
})();
