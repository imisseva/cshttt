/* Monthly academic progress & recommendations view. */
(() => {
    if (window.self !== window.top || new URLSearchParams(location.search).get('embed') === '1') {
        document.body.classList.add('ling-hub-embedded');
    }
    for (const a of document.querySelectorAll('header nav a')) {
        if (a.pathname === location.pathname) a.setAttribute('aria-current', 'page');
    }

    const root = document.getElementById('learning-hub');
    const el = (tag, text, cls) => {
        const n = document.createElement(tag);
        if (text !== undefined && text !== null) n.textContent = text;
        if (cls) n.className = cls;
        return n;
    };

    const arrowSvg = () => {
        const ns = 'http://www.w3.org/2000/svg';
        const s = document.createElementNS(ns, 'svg');
        s.setAttribute('viewBox', '0 0 24 24');
        s.setAttribute('width', '16');
        s.setAttribute('height', '16');
        s.setAttribute('fill', 'none');
        s.setAttribute('stroke', 'currentColor');
        s.setAttribute('stroke-width', '1.75');
        s.setAttribute('stroke-linecap', 'round');
        s.setAttribute('stroke-linejoin', 'round');
        s.setAttribute('aria-hidden', 'true');
        for (const d of ['M19 12H5', 'M12 19l-7-7 7-7']) {
            const p = document.createElementNS(ns, 'path');
            p.setAttribute('d', d);
            s.append(p);
        }
        return s;
    };

    const fmtDate = (iso) => {
        if (!iso) return '—';
        const parts = String(iso).slice(0, 10).split('-');
        return parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0]}` : String(iso);
    };

    const fmtMonth = (iso) => {
        if (!iso) return 'Báo cáo tháng';
        const parts = String(iso).slice(0, 10).split('-');
        return parts.length >= 2 ? `Tháng ${parts[1]}/${parts[0]}` : String(iso);
    };

    const navigatePortalTab = (tab, fallbackHref) => {
        if (window.self !== window.top && window.parent) {
            window.parent.postMessage({ type: 'ling-portal-tab', tab }, window.location.origin);
            return;
        }
        window.location.href = fallbackHref;
    };

    const call = async (method, args = {}) => {
        const params = new URLSearchParams(args);
        const path = method.includes('.api.') || method.includes('.ai.') ? method : 'ling_ielts.ai.' + method;
        const r = await fetch('/api/method/' + path + '?' + params, { credentials: 'same-origin' });
        const raw = await r.text();
        let data = null;
        try {
            data = raw ? JSON.parse(raw) : {};
        } catch (_) {
            throw new Error('Phiên làm việc có thể đã hết hạn hoặc máy chủ trả về phản hồi không hợp lệ.');
        }
        if (!r.ok || data.exc) {
            let msg = 'Không thể xem báo cáo. Quyền truy cập hoặc dữ liệu có thể đã thay đổi.';
            if (data._server_messages) {
                try {
                    const list = JSON.parse(data._server_messages);
                    const first = typeof list[0] === 'string' ? JSON.parse(list[0]) : list[0];
                    if (first && first.message) msg = first.message;
                } catch (_) {}
            }
            throw new Error(msg);
        }
        return data.message;
    };

    const skeletonCards = (count = 2) => {
        const frag = document.createDocumentFragment();
        for (let i = 0; i < count; i++) {
            const card = el('div', undefined, 'card');
            card.setAttribute('aria-hidden', 'true');
            const l1 = el('div', undefined, 'skeleton-line');
            l1.style.cssText = 'width:32%;margin-bottom:12px;';
            const l2 = el('div', undefined, 'skeleton-line');
            l2.style.cssText = 'width:68%;height:18px;margin-bottom:10px;';
            const l3 = el('div', undefined, 'skeleton-line');
            l3.style.cssText = 'width:48%;margin-bottom:16px;';
            const l4 = el('div', undefined, 'skeleton-line');
            l4.style.cssText = 'width:140px;height:36px;border-radius:999px;';
            card.append(l1, l2, l3, l4);
            frag.append(card);
        }
        return frag;
    };

    const parseSections = (content) => {
        const sections = [];
        let current = null;
        for (const raw of String(content || '').split(/\r?\n/)) {
            const line = raw.trim();
            if (!line) continue;
            if (line.includes('/learning-plans')) continue;
            if (line.startsWith('KẾT QUẢ HỌC TẬP')) {
                current = { title: 'Kết quả học tập trong kỳ', items: [] };
                sections.push(current);
                continue;
            }
            if (line.startsWith('GỢI Ý KẾ HOẠCH CẢI THIỆN')) {
                current = { title: 'Gợi ý kế hoạch cải thiện', items: [] };
                sections.push(current);
                continue;
            }
            if (!current) {
                current = { title: 'Chi tiết báo cáo', items: [] };
                sections.push(current);
            }
            current.items.push(line);
        }
        return sections;
    };

    const renderReportDetail = (report, canCreatePlan) => {
        const card = el('article', undefined, 'card hub-form-card');
        const metrics = report.facts?.data?.metrics || {};
        const periodStart = report.period_start || metrics.period_start;
        const periodEnd = report.period_end || metrics.period_end;

        const tags = el('div', undefined, 'hub-card-tags');
        tags.append(
            el('span', fmtMonth(periodStart), 'badge'),
            el('span', report.status === 'Ready' ? 'Đã tổng hợp' : report.status, report.status === 'Ready' ? 'badge badge-ok' : 'badge badge-neutral')
        );

        const titleText = report.student_name
            ? `${report.student_name} · ${fmtMonth(periodStart)}`
            : `Báo cáo ${fmtMonth(periodStart)}`;
        const metaText = periodStart && periodEnd
            ? `Kỳ dữ liệu: ${fmtDate(periodStart)} – ${fmtDate(periodEnd)}`
            : (report.generated_at ? `Cập nhật: ${fmtDate(report.generated_at)}` : '');

        card.append(tags, el('h2', titleText));
        if (metaText) card.append(el('p', metaText, 'hub-meta-line tabular'));

        const statsRow = el('div', undefined, 'hub-stats-row');
        const counts = metrics.attendance_counts;
        const attRate = metrics.present_rate;
        const attCard = el('div', undefined, 'hub-stat-card');
        attCard.append(
            el('span', 'Tỷ lệ chuyên cần', 'hub-stat-label'),
            el('strong', attRate !== null && attRate !== undefined ? `${attRate}%` : '—', 'hub-stat-value'),
            el('span', counts ? `Có mặt ${counts.Present} · Vắng ${counts.Absent} · Nghỉ phép ${counts.Leave}` : 'Chưa đủ bản ghi điểm danh', 'hub-stat-sub')
        );

        const score = metrics.average_score_on_scale_9;
        const scoreCard = el('div', undefined, 'hub-stat-card');
        scoreCard.append(
            el('span', 'Điểm trung bình (thang 9)', 'hub-stat-label'),
            el('strong', score !== null && score !== undefined ? String(score) : '—', 'hub-stat-value'),
            el('span', score !== null && score !== undefined ? 'Trung bình các bài tương thích' : 'Chưa đủ bài đánh giá thang 9', 'hub-stat-sub')
        );

        const sessionsCard = el('div', undefined, 'hub-stat-card');
        const recCount = metrics.submitted_attendance_records;
        sessionsCard.append(
            el('span', 'Buổi đã ghi nhận', 'hub-stat-label'),
            el('strong', recCount !== undefined && recCount !== null ? String(recCount) : '—', 'hub-stat-value'),
            el('span', 'Bản ghi điểm danh đã duyệt', 'hub-stat-sub')
        );
        statsRow.append(attCard, scoreCard, sessionsCard);
        card.append(statsRow);

        if ((report.missing_data && report.missing_data.length) || report.facts?.metadata?.truncated) {
            card.append(el('div', 'Một số nguồn dữ liệu bị thiếu, vượt giới hạn hoặc không thuộc phạm vi xem; báo cáo chỉ phản ánh dữ liệu đã được phép.', 'notice'));
        }

        const sections = parseSections(report.content);
        if (sections.length) {
            const secGrid = el('div', undefined, 'hub-report-sections');
            for (const sec of sections) {
                const box = el('section', undefined, 'hub-report-section');
                box.append(el('h3', sec.title));
                const ul = el('ul', undefined, 'hub-report-list');
                for (const item of sec.items) ul.append(el('li', item));
                box.append(ul);
                secGrid.append(box);
            }
            card.append(secGrid);
        } else {
            card.append(el('p', report.content || 'Báo cáo chưa có nội dung chi tiết.', 'hub-card-desc'));
        }

        const actionBar = el('div', undefined, 'hub-action-bar');
        const left = el('div', undefined, 'hub-action-group');
        const backBtn = el('a', 'Tất cả báo cáo', 'button secondary');
        backBtn.href = window.self !== window.top ? '/monthly-progress?embed=1' : '/monthly-progress';
        backBtn.prepend(arrowSvg());
        left.append(backBtn);

        const right = el('div', undefined, 'hub-action-group');
        if (canCreatePlan) {
            const planBtn = el('button', 'Xây dựng kế hoạch cá nhân');
            planBtn.type = 'button';
            planBtn.onclick = () => navigatePortalTab('plans', '/learning-plans');
            right.append(planBtn);
        }
        actionBar.append(left, right);
        card.append(actionBar);
        return card;
    };

    const renderPage = async () => {
        const id = new URLSearchParams(location.search).get('report');
        const header = el('div', undefined, 'hub-header');
        const headerMain = el('div', undefined, 'hub-header-main');
        headerMain.append(
            el('h1', 'Báo cáo hằng tháng'),
            el('p', 'Theo dõi chuyên cần, điểm trung bình và gợi ý ôn tập định kỳ theo tháng', 'muted hub-subtitle')
        );
        header.append(headerMain);

        if (id) {
            const headerActions = el('div', undefined, 'hub-header-actions');
            const backLink = el('a', 'Tất cả báo cáo', 'button secondary');
            backLink.href = window.self !== window.top ? '/monthly-progress?embed=1' : '/monthly-progress';
            backLink.prepend(arrowSvg());
            headerActions.append(backLink);
            header.append(headerActions);
        }

        const alertSlot = el('div', undefined, 'hub-alert-slot');
        const bodyWrap = el('div');
        bodyWrap.append(skeletonCards(2));
        root.setAttribute('aria-busy', 'true');
        root.replaceChildren(header, alertSlot, bodyWrap);

        try {
            const [listData, optionsData, report] = await Promise.all([
                call('monthly.list_monthly'),
                call('ling_ielts.api.resources.resource_options').catch(() => ({ can_create_plan: true })),
                id ? call('reports.get_report', { report: id }) : Promise.resolve(null)
            ]);
            const canCreatePlan = optionsData?.can_create_plan !== false;
            bodyWrap.replaceChildren();

            if (report) {
                bodyWrap.append(renderReportDetail(report, canCreatePlan));
            }

            const reports = listData.reports || [];
            if (report && reports.length) {
                const sec = el('section', undefined, 'hub-section');
                sec.append(el('h2', 'Các kỳ báo cáo đã gửi', 'hub-section-title'));
                const grid = el('div', undefined, 'grid');
                for (const r of reports) {
                    const isActive = r.name === id;
                    const card = el('article', undefined, isActive ? 'card hub-card-active' : 'card');
                    const tags = el('div', undefined, 'hub-card-tags');
                    tags.append(el('span', fmtMonth(r.period_start), 'badge'));
                    if (isActive) tags.append(el('span', 'Đang xem', 'badge badge-ok'));
                    card.append(
                        tags,
                        el('h2', r.student_name || r.student),
                        el('p', `${fmtDate(r.period_start)} – ${fmtDate(r.period_end)}`, 'hub-meta-line tabular')
                    );
                    if (!isActive) {
                        const footer = el('div', undefined, 'hub-card-actions');
                        const a = el('a', 'Xem báo cáo', 'button secondary');
                        a.href = '/monthly-progress?report=' + encodeURIComponent(r.name) + (window.self !== window.top ? '&embed=1' : '');
                        footer.append(a);
                        card.append(footer);
                    }
                    grid.append(card);
                }
                sec.append(grid);
                bodyWrap.append(sec);
                return;
            }

            const grid = el('section', undefined, 'grid');
            if (!reports.length) {
                const empty = el('div', undefined, 'hub-empty-card');
                empty.append(
                    el('h2', 'Chưa có báo cáo tháng nào'),
                    el('p', 'Báo cáo tổng kết chuyên cần, điểm kiểm tra và gợi ý ôn tập sẽ được gửi vào đầu tháng sau mỗi kỳ học hoàn chỉnh')
                );
                const overviewBtn = el('button', 'Về tổng quan học tập', 'secondary');
                overviewBtn.type = 'button';
                overviewBtn.onclick = () => navigatePortalTab('overview', '/ling-portal');
                empty.append(overviewBtn);
                grid.append(empty);
            } else {
                for (const r of reports) {
                    const card = el('article', undefined, 'card');
                    const tags = el('div', undefined, 'hub-card-tags');
                    tags.append(el('span', fmtMonth(r.period_start), 'badge'));
                    const footer = el('div', undefined, 'hub-card-actions');
                    const a = el('a', 'Xem báo cáo', 'button secondary');
                    a.href = '/monthly-progress?report=' + encodeURIComponent(r.name) + (window.self !== window.top ? '&embed=1' : '');
                    footer.append(a);
                    card.append(
                        tags,
                        el('h2', r.student_name || r.student),
                        el('p', `${fmtDate(r.period_start)} – ${fmtDate(r.period_end)}`, 'hub-meta-line tabular'),
                        footer
                    );
                    grid.append(card);
                }
            }
            bodyWrap.append(grid);
        } catch (e) {
            bodyWrap.replaceChildren();
            const alert = el('div', undefined, 'notice error hub-error');
            alert.setAttribute('role', 'alert');
            alert.append(el('span', e.message || 'Không thể tải báo cáo hằng tháng.'));
            const retry = el('button', 'Thử lại', 'secondary');
            retry.type = 'button';
            retry.onclick = () => renderPage();
            alert.append(retry);
            alertSlot.replaceChildren(alert);
        } finally {
            root.setAttribute('aria-busy', 'false');
        }
    };

    renderPage();
})();
