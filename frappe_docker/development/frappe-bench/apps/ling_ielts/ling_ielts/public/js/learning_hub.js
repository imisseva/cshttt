/* Native Frappe API client; all authorization and validation remains on the server. */
class LingLearningHub {
    constructor(root, csrf) {
        this.root = root;
        this.csrf = csrf;
        this.alertSlot = null;
        this.start().catch(e => this.fail(e, () => this.start()));
    }

    el(tag, text, cls) {
        const n = document.createElement(tag);
        if (text !== undefined && text !== null) n.textContent = text;
        if (cls) n.className = cls;
        return n;
    }

    svg(name) {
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
        const paths = {
            search: ['M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16z', 'M21 21l-4.35-4.35'],
            close: ['M18 6L6 18', 'M6 6l12 12'],
            file: ['M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z', 'M14 2v6h6'],
            chevronDown: ['M6 9l6 6 6-6'],
            chevronUp: ['M18 15l-6-6-6 6'],
            external: ['M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6', 'M15 3h6v6', 'M10 14L21 3'],
            plus: ['M12 5v14', 'M5 12h14'],
            arrowLeft: ['M19 12H5', 'M12 19l-7-7 7-7']
        };
        for (const d of (paths[name] || [])) {
            const p = document.createElementNS(ns, 'path');
            p.setAttribute('d', d);
            s.append(p);
        }
        return s;
    }

    parseServerError(d, fallback) {
        let message = fallback;
        if (d && d._server_messages) {
            try {
                const list = JSON.parse(d._server_messages);
                const first = typeof list[0] === 'string' ? JSON.parse(list[0]) : list[0];
                if (first && first.message) message = first.message;
            } catch (_) {}
        }
        return message;
    }

    async parseResponse(r, fallback) {
        const text = await r.text();
        let d = null;
        try {
            d = text ? JSON.parse(text) : {};
        } catch (_) {
            throw new Error('Phiên làm việc có thể đã hết hạn hoặc máy chủ trả về phản hồi không hợp lệ. Vui lòng tải lại trang.');
        }
        if (!r.ok || d.exc) {
            throw new Error(this.parseServerError(d, fallback));
        }
        return d.message;
    }

    async api(method, args = {}, post = false) {
        const base = 'ling_ielts.api.';
        const r = await fetch('/api/method/' + base + method, {
            method: post ? 'POST' : 'GET',
            credentials: 'same-origin',
            headers: post ? { 'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': this.csrf } : {},
            ...(post ? { body: JSON.stringify(args) } : {})
        });
        return this.parseResponse(r, 'Yêu cầu bị từ chối hoặc dữ liệu không hợp lệ.');
    }

    async call(method, args = {}, post = false) {
        if (post) return this.api(method, args, true);
        const params = new URLSearchParams();
        for (const [k, v] of Object.entries(args)) {
            params.set(k, typeof v === 'object' ? JSON.stringify(v) : v);
        }
        const r = await fetch('/api/method/ling_ielts.api.' + method + '?' + params, { credentials: 'same-origin' });
        return this.parseResponse(r, 'Không thể tải dữ liệu. Vui lòng kiểm tra kết nối hoặc tải lại trang.');
    }

    clearError() {
        if (this.alertSlot) this.alertSlot.replaceChildren();
        for (const old of this.root.querySelectorAll(':scope > .hub-error')) old.remove();
    }

    fail(e, onRetry = null) {
        this.root.setAttribute('aria-busy', 'false');
        const box = this.el('div', undefined, 'notice error hub-error');
        box.setAttribute('role', 'alert');
        box.append(this.el('span', e.message || 'Không thể hoàn tất yêu cầu.'));
        if (onRetry) {
            const retry = this.button('Thử lại', async () => {
                this.clearError();
                await onRetry();
            }, 'secondary');
            box.append(retry);
        }
        if (this.alertSlot && this.alertSlot.isConnected) {
            this.alertSlot.replaceChildren(box);
        } else {
            this.clearError();
            if (this.root.querySelector('.hub-loading-shell')) {
                this.root.replaceChildren(box);
            } else {
                this.root.prepend(box);
            }
        }
        box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }

    button(text, fn, cls) {
        const b = this.el('button', text, cls);
        b.type = 'button';
        b.onclick = async () => {
            const hadFocus = document.activeElement === b;
            b.setAttribute('aria-busy', 'true');
            b.disabled = true;
            try {
                await fn();
            } catch (e) {
                this.fail(e);
            } finally {
                b.disabled = false;
                b.removeAttribute('aria-busy');
                if (hadFocus && b.isConnected) b.focus();
            }
        };
        return b;
    }

    skeletonCards(count = 3) {
        const frag = document.createDocumentFragment();
        for (let i = 0; i < count; i++) {
            const card = this.el('div', undefined, 'card');
            card.setAttribute('aria-hidden', 'true');
            const l1 = this.el('div', undefined, 'skeleton-line');
            l1.style.cssText = 'width:34%;margin-bottom:12px;';
            const l2 = this.el('div', undefined, 'skeleton-line');
            l2.style.cssText = 'width:78%;height:18px;margin-bottom:10px;';
            const l3 = this.el('div', undefined, 'skeleton-line');
            l3.style.cssText = 'width:62%;margin-bottom:16px;';
            const l4 = this.el('div', undefined, 'skeleton-line');
            l4.style.cssText = 'width:100%;height:34px;border-radius:999px;';
            card.append(l1, l2, l3, l4);
            frag.append(card);
        }
        return frag;
    }

    async openResourceFiles(name, anchor) {
        // Mở danh sách file của tài liệu được đính kèm trong kế hoạch (quyền do backend quyết định).
        const host = anchor.closest('.hub-resource-box') || anchor.closest('.hub-step-card') || anchor.parentElement;
        let panel = host.querySelector('[data-resource-files="' + name + '"]');
        if (panel) {
            panel.hidden = !panel.hidden;
            if (!panel.hidden) panel.scrollIntoView({ block: 'nearest' });
            return;
        }
        panel = this.el('div', undefined, 'hub-files-panel hub-plan-files');
        panel.dataset.resourceFiles = name;
        panel.setAttribute('role', 'region');
        panel.append(this.el('div', undefined, 'skeleton-line'));
        host.append(panel);
        try {
            const data = await this.call('resources.list_resource_files', { resource: name });
            const files = data.files || [];
            panel.replaceChildren();
            if (!files.length) {
                panel.append(this.el('p', 'Tài liệu này chưa có file đính kèm được chia sẻ.', 'muted'));
                return;
            }
            const ul = this.el('ul', undefined, 'hub-file-list');
            for (const f of files) {
                let file;
                try {
                    file = await this.call('resources.get_resource_file', { name: f.name });
                } catch (_) {
                    continue;
                }
                const li = this.el('li', undefined, 'hub-file-item');
                const meta = this.el('div', undefined, 'hub-file-meta');
                const icon = this.el('span', undefined, 'hub-file-icon');
                icon.append(this.svg('file'));
                const textWrap = this.el('div');
                textWrap.append(this.el('div', f.file_name || 'Tài liệu đính kèm', 'hub-file-name'));
                const sub = [f.file_role, f.caption].filter(Boolean);
                if (sub.length) textWrap.append(this.el('div', sub.join(' · '), 'hub-file-sub'));
                meta.append(icon, textWrap);
                const link = this.el('a', 'Mở file', 'button secondary hub-file-action');
                link.href = file.file_url;
                link.target = '_blank';
                link.rel = 'noopener';
                link.append(this.svg('external'));
                li.append(meta, link);
                ul.append(li);
            }
            if (!ul.children.length) {
                panel.append(this.el('p', 'Bạn không có quyền mở file của tài liệu này.', 'muted'));
                return;
            }
            panel.append(ul);
        } catch (e) {
            panel.remove();
            this.fail(e);
        }
    }

    async start() {
        if (window.self !== window.top || new URLSearchParams(location.search).get('embed') === '1') {
            document.body.classList.add('ling-hub-embedded');
        }
        this.root.setAttribute('aria-busy', 'true');
        for (const a of document.querySelectorAll('header nav a')) {
            if (a.pathname === location.pathname) a.setAttribute('aria-current', 'page');
        }
        try {
            this.options = await this.call('resources.resource_options');
            if (this.root.dataset.page === 'learning-resources') {
                await this.library();
            } else {
                await this.plans();
            }
        } finally {
            this.root.setAttribute('aria-busy', 'false');
        }
    }

    optionLabel(v) {
        return v.type_name || v.program_name || v.course_name || v.student_group_name || Object.values(v).find(x => x !== v.name) || v.name;
    }

    async library() {
        const header = this.el('div', undefined, 'hub-header');
        header.append(
            this.el('h1', 'Thư viện học tập'),
            this.el('p', 'Tìm kiếm tài liệu, bài đọc và học liệu IELTS được giáo viên chia sẻ cho lớp của bạn.', 'muted hub-subtitle')
        );

        this.alertSlot = this.el('div', undefined, 'hub-alert-slot');
        const note = this.el('div');

        const controls = this.el('section', undefined, 'hub-controls-panel');
        controls.setAttribute('aria-label', 'Tìm kiếm và lọc tài liệu');

        const form = this.el('form', undefined, 'hub-search-form');
        form.setAttribute('role', 'search');

        const searchLabel = this.el('label', 'Tìm kiếm tài liệu học tập', 'sr-only');
        searchLabel.htmlFor = 'hub-search-input';

        const searchBox = this.el('div', undefined, 'hub-search-box');
        const searchIcon = this.el('span', undefined, 'hub-search-icon');
        searchIcon.append(this.svg('search'));

        const query = this.el('input');
        query.id = 'hub-search-input';
        query.type = 'search';
        query.autocomplete = 'off';
        query.placeholder = 'Tìm tên bài học, chủ đề...';

        const clearBtn = this.el('button', undefined, 'hub-clear-btn');
        clearBtn.type = 'button';
        clearBtn.setAttribute('aria-label', 'Xóa từ khóa tìm kiếm');
        clearBtn.append(this.svg('close'));
        clearBtn.hidden = true;

        searchBox.append(searchIcon, query, clearBtn);
        form.append(searchLabel, searchBox);

        let semantic = null;
        if (this.options.semantic_available) {
            semantic = this.el('input');
            semantic.type = 'checkbox';
            semantic.id = 'hub-semantic-toggle';
            semantic.checked = true;
            const semLabel = this.el('label', undefined, 'hub-checkbox-label');
            semLabel.htmlFor = semantic.id;
            semLabel.append(semantic, document.createTextNode('Tìm theo ý nghĩa (AI)'));
            form.append(semLabel);
        }

        const submitBtn = this.el('button', 'Tìm tài liệu');
        submitBtn.type = 'submit';
        form.append(submitBtn);
        controls.append(form);

        const filters = {};
        const selectMap = new Map();
        const optionLabelMap = new Map();
        const labels = {
            skill: 'Kỹ năng',
            level: 'Cấp độ',
            resource_type: 'Loại tài liệu',
            course: 'Môn học',
            class: 'Lớp học',
            material_type: 'Loại học liệu',
            assessment_type: 'Loại bài kiểm tra'
        };

        const buildFilterField = (key) => {
            const values = (this.options.options || {})[key] || [];
            if (!values.length) return null;
            const wrap = this.el('div', undefined, 'hub-filter-field');
            const lbl = this.el('label', labels[key] || key);
            const id = 'hub-filter-' + key;
            lbl.htmlFor = id;
            const s = this.el('select');
            s.id = id;
            s.append(new Option('Tất cả', ''));
            const map = new Map();
            for (const v of values) {
                const text = this.optionLabel(v);
                s.append(new Option(text, v.name));
                map.set(v.name, text);
            }
            optionLabelMap.set(key, map);
            selectMap.set(key, s);
            s.onchange = () => {
                if (s.value) filters[key] = s.value;
                else delete filters[key];
                currentLimit = 10;
                load();
            };
            wrap.append(lbl, s);
            return wrap;
        };

        const primaryRow = this.el('div', undefined, 'hub-primary-filters');
        for (const key of ['skill', 'level', 'resource_type']) {
            const field = buildFilterField(key);
            if (field) primaryRow.append(field);
        }
        if (primaryRow.children.length) controls.append(primaryRow);

        const advGrid = this.el('div', undefined, 'hub-advanced-grid');
        for (const key of ['course', 'class', 'material_type', 'assessment_type']) {
            const field = buildFilterField(key);
            if (field) advGrid.append(field);
        }
        if (advGrid.children.length) {
            const adv = this.el('details', undefined, 'hub-advanced-filters');
            adv.append(this.el('summary', 'Bộ lọc nâng cao (Môn học, Lớp)'), advGrid);
            controls.append(adv);
        }

        const activeBar = this.el('div', undefined, 'hub-active-bar');
        const statusText = this.el('div', 'Đang tải tài liệu...', 'hub-status-text');
        statusText.setAttribute('role', 'status');
        statusText.setAttribute('aria-live', 'polite');
        const chips = this.el('div', undefined, 'hub-chips');
        activeBar.append(statusText, chips);

        const result = this.el('div', undefined, 'grid');
        const loadMoreWrap = this.el('div', undefined, 'hub-load-more');

        this.root.replaceChildren(header, this.alertSlot, controls, note, activeBar, result, loadMoreWrap);

        let currentLimit = 10;
        let searchSeq = 0;

        const resetAll = () => {
            query.value = '';
            clearBtn.hidden = true;
            for (const key of Object.keys(filters)) delete filters[key];
            for (const s of selectMap.values()) s.value = '';
            currentLimit = 10;
            load();
        };

        const renderChips = () => {
            chips.replaceChildren();
            const q = query.value.trim();
            if (q) {
                const chip = this.el('button', undefined, 'hub-chip');
                chip.type = 'button';
                chip.append(document.createTextNode(`Từ khóa: "${q}"`), this.svg('close'));
                chip.setAttribute('aria-label', `Bỏ từ khóa ${q}`);
                chip.onclick = () => {
                    query.value = '';
                    clearBtn.hidden = true;
                    currentLimit = 10;
                    load();
                    query.focus();
                };
                chips.append(chip);
            }
            for (const [key, val] of Object.entries(filters)) {
                const display = optionLabelMap.get(key)?.get(val) || val;
                const chip = this.el('button', undefined, 'hub-chip');
                chip.type = 'button';
                chip.append(document.createTextNode(`${labels[key] || key}: ${display}`), this.svg('close'));
                chip.setAttribute('aria-label', `Bỏ lọc ${labels[key] || key} ${display}`);
                chip.onclick = () => {
                    delete filters[key];
                    const sel = selectMap.get(key);
                    if (sel) sel.value = '';
                    currentLimit = 10;
                    load();
                };
                chips.append(chip);
            }
            if (q || Object.keys(filters).length) {
                const resetBtn = this.button('Xóa bộ lọc', resetAll, 'hub-reset-link');
                chips.append(resetBtn);
            }
        };

        const renderResourceCard = (r, index) => {
            const card = this.el('article', undefined, 'card hub-resource-card');
            const tags = this.el('div', undefined, 'hub-card-tags');
            if (r.resource_type) tags.append(this.el('span', r.resource_type, 'badge'));
            const extraTags = [];
            for (const list of [r.skills, r.levels, r.courses]) {
                for (const item of (list || [])) {
                    if (item && !extraTags.includes(item)) extraTags.push(item);
                }
            }
            for (const tag of extraTags.slice(0, 4)) {
                tags.append(this.el('span', tag, 'hub-tag'));
            }
            card.append(tags, this.el('h2', r.title));
            card.append(this.el('p', r.description || 'Chưa có mô tả chi tiết cho tài liệu này.', 'hub-card-desc'));

            const footer = this.el('div', undefined, 'hub-card-footer');
            const filesId = 'hub-files-' + index + '-' + Math.random().toString(36).slice(2, 7);
            const filesPanel = this.el('div', undefined, 'hub-files-panel');
            filesPanel.id = filesId;
            filesPanel.hidden = true;

            let loaded = false;
            let fileCount = null;
            let isOpen = false;

            const toggleBtn = this.el('button', undefined, 'secondary hub-files-toggle');
            toggleBtn.type = 'button';
            toggleBtn.setAttribute('aria-expanded', 'false');
            toggleBtn.setAttribute('aria-controls', filesId);

            const updateToggleLabel = () => {
                const countSuffix = fileCount !== null ? ` (${fileCount})` : '';
                const text = isOpen ? `Ẩn file tài liệu${countSuffix}` : `Xem file tài liệu${countSuffix}`;
                toggleBtn.replaceChildren(this.el('span', text), this.svg(isOpen ? 'chevronUp' : 'chevronDown'));
                toggleBtn.setAttribute('aria-expanded', String(isOpen));
            };
            updateToggleLabel();

            const renderFiles = (files) => {
                filesPanel.replaceChildren();
                if (!files.length) {
                    filesPanel.append(this.el('p', 'Tài liệu này chưa có file đính kèm được chia sẻ.', 'muted'));
                    return;
                }
                const ul = this.el('ul', undefined, 'hub-file-list');
                for (const f of files) {
                    const li = this.el('li', undefined, 'hub-file-item');
                    const meta = this.el('div', undefined, 'hub-file-meta');
                    const icon = this.el('span', undefined, 'hub-file-icon');
                    icon.append(this.svg('file'));
                    const textWrap = this.el('div');
                    textWrap.append(this.el('div', f.file_name || 'Tài liệu đính kèm', 'hub-file-name'));
                    const subParts = [f.file_role, f.caption].filter(Boolean);
                    if (subParts.length) {
                        textWrap.append(this.el('div', subParts.join(' · '), 'hub-file-sub'));
                    }
                    meta.append(icon, textWrap);

                    const actionSlot = this.el('div');
                    const openBtn = this.button('Mở file', async () => {
                        const file = await this.call('resources.get_resource_file', { name: f.name });
                        const win = window.open(file.file_url, '_blank', 'noopener');
                        if (!win) {
                            const fallbackLink = this.el('a', 'Mở link', 'button secondary hub-file-action');
                            fallbackLink.href = file.file_url;
                            fallbackLink.target = '_blank';
                            fallbackLink.rel = 'noopener';
                            fallbackLink.append(this.svg('external'));
                            actionSlot.replaceChildren(fallbackLink);
                            fallbackLink.focus();
                        }
                    }, 'secondary hub-file-action');
                    actionSlot.append(openBtn);
                    li.append(meta, actionSlot);
                    ul.append(li);
                }
                filesPanel.append(ul);
            };

            toggleBtn.onclick = async () => {
                isOpen = !isOpen;
                filesPanel.hidden = !isOpen;
                updateToggleLabel();
                if (!isOpen || loaded) return;

                const hadFocus = document.activeElement === toggleBtn;
                toggleBtn.setAttribute('aria-busy', 'true');
                toggleBtn.disabled = true;
                filesPanel.replaceChildren(this.el('div', undefined, 'skeleton-line'));
                try {
                    const fileData = await this.call('resources.list_resource_files', { resource: r.name });
                    const files = fileData.files || [];
                    loaded = true;
                    fileCount = files.length;
                    renderFiles(files);
                    updateToggleLabel();
                } catch (e) {
                    isOpen = false;
                    filesPanel.hidden = true;
                    updateToggleLabel();
                    this.fail(e);
                } finally {
                    toggleBtn.disabled = false;
                    toggleBtn.removeAttribute('aria-busy');
                    if (hadFocus && toggleBtn.isConnected) toggleBtn.focus();
                }
            };

            footer.append(toggleBtn, filesPanel);
            card.append(footer);
            return card;
        };

        const load = async () => {
            const seq = ++searchSeq;
            this.clearError();
            note.replaceChildren();
            loadMoreWrap.replaceChildren();
            renderChips();
            statusText.textContent = 'Đang tìm kiếm tài liệu...';
            result.setAttribute('aria-busy', 'true');
            result.replaceChildren(this.skeletonCards(3));
            submitBtn.disabled = true;
            try {
                const data = await this.call('resources.search_resources', {
                    query: query.value.trim(),
                    semantic: semantic && semantic.checked ? 1 : 0,
                    filters,
                    limit: currentLimit
                });
                if (seq !== searchSeq) return;
                result.replaceChildren();
                if (data.warning) {
                    const warn = this.el('div', data.warning, 'notice');
                    warn.setAttribute('role', 'status');
                    note.append(warn);
                }
                const items = data.resources || [];
                const total = Number(data.total ?? items.length);
                if (!items.length) {
                    const hasCriteria = Boolean(query.value.trim() || Object.keys(filters).length);
                    statusText.textContent = hasCriteria ? 'Không có tài liệu phù hợp' : '0 tài liệu được chia sẻ';
                    const emptyBox = this.el('div', undefined, 'hub-empty-card');
                    emptyBox.append(this.el('p', hasCriteria
                        ? 'Không tìm thấy tài liệu nào khớp với từ khóa hoặc bộ lọc hiện tại.'
                        : 'Hiện chưa có tài liệu nào được giáo viên chia sẻ cho tài khoản của bạn.'));
                    if (hasCriteria) {
                        emptyBox.append(this.button('Xóa bộ lọc để xem tất cả', resetAll, 'secondary'));
                    }
                    result.append(emptyBox);
                } else {
                    statusText.textContent = total > items.length
                        ? `Hiển thị ${items.length} / ${total} tài liệu phù hợp`
                        : `Hiển thị ${items.length} tài liệu`;
                    items.forEach((r, idx) => result.append(renderResourceCard(r, idx)));
                    if (total > items.length && currentLimit < 50) {
                        const moreBtn = this.button(`Xem thêm tài liệu (${items.length}/${total})`, async () => {
                            currentLimit = Math.min(50, currentLimit + 10);
                            await load();
                        }, 'secondary');
                        loadMoreWrap.append(moreBtn);
                    }
                }
            } catch (e) {
                if (seq !== searchSeq) return;
                result.replaceChildren();
                statusText.textContent = 'Không thể tải danh sách tài liệu';
                this.fail(e, load);
            } finally {
                if (seq === searchSeq) {
                    result.setAttribute('aria-busy', 'false');
                    submitBtn.disabled = false;
                }
            }
        };

        query.addEventListener('input', () => {
            clearBtn.hidden = !query.value.length;
        });

        clearBtn.addEventListener('click', () => {
            query.value = '';
            clearBtn.hidden = true;
            currentLimit = 10;
            load();
            query.focus();
        });

        form.addEventListener('submit', (e) => {
            e.preventDefault();
            currentLimit = 10;
            load();
        });

        if (semantic) {
            semantic.addEventListener('change', () => {
                if (query.value.trim()) {
                    currentLimit = 10;
                    load();
                }
            });
        }

        await load();
    }

    fmtDate(isoDate) {
        if (!isoDate) return '—';
        const parts = String(isoDate).slice(0, 10).split('-');
        return parts.length === 3 ? `${parts[2]}/${parts[1]}/${parts[0]}` : String(isoDate);
    }

    todayIso(offsetDays = 0) {
        const d = new Date();
        d.setDate(d.getDate() + offsetDays);
        const y = d.getFullYear();
        const m = String(d.getMonth() + 1).padStart(2, '0');
        const day = String(d.getDate()).padStart(2, '0');
        return `${y}-${m}-${day}`;
    }

    statusBadgeClass(value) {
        if (value === 'Completed') return 'badge badge-ok';
        if (value === 'Archived') return 'badge badge-warn';
        if (value === 'Draft' || value === 'Not Started') return 'badge badge-neutral';
        return 'badge';
    }

    confirmDialog({ title, body, confirmLabel = 'Xác nhận', cancelLabel = 'Hủy', danger = false }) {
        return new Promise((resolve) => {
            const dialog = this.el('dialog', undefined, 'hub-dialog');
            const heading = this.el('h2', title);
            const desc = this.el('p', body);
            const actions = this.el('div', undefined, 'hub-action-group');
            actions.style.justifyContent = 'flex-end';

            const cancelBtn = this.el('button', cancelLabel, 'secondary');
            cancelBtn.type = 'button';
            const okBtn = this.el('button', confirmLabel, danger ? 'danger' : '');
            okBtn.type = 'button';

            const finish = (result) => {
                if (dialog.open) dialog.close();
                dialog.remove();
                resolve(result);
            };
            cancelBtn.onclick = () => finish(false);
            okBtn.onclick = () => finish(true);
            dialog.addEventListener('cancel', (e) => {
                e.preventDefault();
                finish(false);
            });

            actions.append(cancelBtn, okBtn);
            dialog.append(heading, desc, actions);
            document.body.append(dialog);
            dialog.showModal();
        });
    }

    async plans(noticeMsg = '') {
        const token = new URLSearchParams(location.search).get('proposal');
        if (token) {
            await this.review(token);
            return;
        }

        const header = this.el('div', undefined, 'hub-header');
        const headerMain = this.el('div', undefined, 'hub-header-main');
        headerMain.append(
            this.el('h1', 'Kế hoạch cá nhân'),
            this.el('p', 'Xây dựng lộ trình ôn tập theo cấp độ hoặc xem lại đề xuất trước khi lưu', 'muted hub-subtitle')
        );
        header.append(headerMain);

        if (this.options.can_create_plan) {
            const actions = this.el('div', undefined, 'hub-header-actions');
            const createBtn = this.button('Tạo kế hoạch', () => this.editor());
            createBtn.prepend(this.svg('plus'));
            const aiBtn = this.button('Đề xuất lộ trình AI', () => this.proposalForm(), 'secondary');
            if (!this.options.plan_ai_available) {
                aiBtn.disabled = true;
                aiBtn.title = 'Cần bật và nhập API key DeepSeek trong Ling AI Settings để dùng tính năng này';
                aiBtn.setAttribute('aria-label', 'Đề xuất lộ trình AI (chưa cấu hình DeepSeek)');
            }
            actions.append(createBtn, aiBtn);
            header.append(actions);
        }

        this.alertSlot = this.el('div', undefined, 'hub-alert-slot');
        if (noticeMsg) {
            const ok = this.el('div', noticeMsg, 'notice is-success');
            ok.setAttribute('role', 'status');
            this.alertSlot.append(ok);
        }

        const grid = this.el('div', undefined, 'grid');
        grid.setAttribute('aria-busy', 'true');
        grid.append(this.skeletonCards(2));
        this.root.replaceChildren(header, this.alertSlot, grid);

        try {
            const data = await this.call('learning_plans.list_plans');
            const items = data.plans || [];
            grid.replaceChildren();
            if (!items.length) {
                const empty = this.el('div', undefined, 'hub-empty-card');
                empty.append(
                    this.el('h2', 'Chưa có kế hoạch học tập'),
                    this.el('p', this.options.can_create_plan
                        ? 'Bắt đầu bằng cách tạo lộ trình tự học với mục tiêu cấp độ và các bước ôn tập cụ thể'
                        : 'Học viên chưa có kế hoạch học tập nào được tạo trong giai đoạn này')
                );
                if (this.options.can_create_plan) {
                    const startBtn = this.button('Tạo kế hoạch đầu tiên', () => this.editor());
                    startBtn.prepend(this.svg('plus'));
                    empty.append(startBtn);
                    if (!this.options.plan_ai_available) {
                        empty.append(this.el('small', 'Nút Đề xuất lộ trình AI tạm khóa vì hệ thống chưa bật cấu hình DeepSeek.'));
                    }
                }
                grid.append(empty);
                return;
            }

            for (const p of items) {
                const card = this.el('article', undefined, 'card hub-plan-card');
                const tags = this.el('div', undefined, 'hub-card-tags');
                tags.append(this.el('span', this.statusLabel(p.status), this.statusBadgeClass(p.status)));
                if (p.current_level || p.target_level) {
                    const levelText = p.current_level && p.target_level
                        ? `${p.current_level} → ${p.target_level}`
                        : (p.target_level || p.current_level);
                    tags.append(this.el('span', levelText, 'hub-tag'));
                }
                if (p.created_by_type === 'AI') {
                    tags.append(this.el('span', 'Đề xuất AI', 'badge badge-neutral'));
                }

                const totalSteps = Number(p.total_steps || 0);
                const doneSteps = Number(p.completed_steps || 0);
                const pct = totalSteps ? Math.round((doneSteps / totalSteps) * 100) : 0;

                const metaParts = [`${this.fmtDate(p.start_date)} – ${this.fmtDate(p.end_date)}`];
                if (!this.options.can_create_plan && p.student_name) {
                    metaParts.unshift(p.student_name);
                }

                const progressRow = this.el('div', undefined, 'hub-progress-row');
                const progressMeta = this.el('div', undefined, 'hub-progress-meta');
                progressMeta.append(
                    this.el('span', totalSteps ? `${doneSteps}/${totalSteps} bước hoàn thành` : 'Chưa có bước học'),
                    this.el('span', `${pct}%`)
                );
                const track = this.el('div', undefined, 'hub-progress-track');
                const fill = this.el('div', undefined, 'hub-progress-fill');
                fill.style.width = `${pct}%`;
                track.append(fill);
                progressRow.append(progressMeta, track);

                const footer = this.el('div', undefined, 'hub-card-actions');
                const openBtn = this.button('Xem lộ trình', async () => {
                    const plan = await this.call('learning_plans.get_plan', { name: p.name });
                    await this.editor(plan);
                }, 'secondary');
                footer.append(openBtn);

                card.append(tags, this.el('h2', p.title), this.el('p', metaParts.join(' · '), 'hub-meta-line tabular'), progressRow, footer);
                grid.append(card);
            }
        } catch (e) {
            grid.replaceChildren();
            this.fail(e, () => this.plans(noticeMsg));
        } finally {
            grid.setAttribute('aria-busy', 'false');
        }
    }

    statusLabel(value) {
        return ({
            Draft: 'Bản nháp',
            Active: 'Đang thực hiện',
            Completed: 'Hoàn thành',
            Archived: 'Đã lưu trữ',
            'Not Started': 'Chưa bắt đầu',
            'In Progress': 'Đang thực hiện'
        })[value] || value;
    }

    field(container, label, type = 'text', value = '', placeholder = '') {
        const wrap = this.el('div', undefined, 'hub-field');
        const caption = this.el('label', label);
        const input = this.el(type === 'textarea' ? 'textarea' : 'input');
        input.id = 'hub-field-' + Math.random().toString(36).slice(2);
        caption.htmlFor = input.id;
        if (type !== 'textarea') input.type = type;
        if (placeholder) input.placeholder = placeholder;
        input.value = value || '';
        wrap.append(caption, input);
        container.append(wrap);
        return input;
    }

    selectField(container, caption, options, value = '', placeholder = '') {
        const wrap = this.el('div', undefined, 'hub-field');
        const lbl = this.el('label', caption);
        const select = this.el('select');
        select.id = 'hub-field-' + Math.random().toString(36).slice(2);
        lbl.htmlFor = select.id;
        if (placeholder) select.append(new Option(placeholder, ''));
        const known = new Set();
        for (const opt of options) {
            select.append(new Option(opt.label, opt.value));
            known.add(opt.value);
        }
        if (value && !known.has(value)) {
            select.append(new Option(value, value));
        }
        select.value = value || '';
        wrap.append(lbl, select);
        container.append(wrap);
        return select;
    }

    levelField(container, caption, value, placeholder = 'Chưa chọn') {
        const opts = (this.options.options.level || []).map(row => ({
            value: row.name,
            label: row.program_name || row.name
        }));
        return this.selectField(container, caption, opts, value, placeholder);
    }

    async editor(data = null, opts = {}) {
        const isProposalDraft = Boolean(opts.fromProposal);
        const canEdit = data?.can_edit !== false;
        let dirty = false;

        const defaultStart = data?.start_date || this.todayIso();
        const defaultEnd = data?.end_date || this.todayIso(14);

        const header = this.el('div', undefined, 'hub-header');
        const headerMain = this.el('div', undefined, 'hub-header-main');
        headerMain.append(
            this.el('h1', data?.name ? data.title : (isProposalDraft ? 'Chỉnh sửa đề xuất lộ trình' : 'Tạo kế hoạch mới')),
            this.el('p', canEdit
                ? 'Điền thông tin lộ trình và ít nhất một bước học nằm trong khoảng ngày đã chọn'
                : 'Chế độ chỉ xem cho tài khoản phụ huynh hoặc giáo viên', 'muted hub-subtitle')
        );
        const backBtn = this.button('Danh sách kế hoạch', async () => {
            if (dirty && canEdit) {
                const leave = await this.confirmDialog({
                    title: 'Rời khỏi trang chỉnh sửa?',
                    body: 'Các thay đổi chưa lưu trong kế hoạch này sẽ không được giữ lại.',
                    confirmLabel: 'Rời trang',
                    cancelLabel: 'Tiếp tục chỉnh sửa'
                });
                if (!leave) return;
            }
            await this.plans();
        }, 'secondary');
        backBtn.prepend(this.svg('arrowLeft'));

        const headerActions = this.el('div', undefined, 'hub-header-actions');
        headerActions.append(backBtn);
        header.append(headerMain, headerActions);

        this.alertSlot = this.el('div', undefined, 'hub-alert-slot');
        const form = this.el('form', undefined, 'hub-form-stack');
        form.noValidate = true;
        form.onsubmit = e => e.preventDefault();
        form.addEventListener('input', () => { dirty = true; });
        form.addEventListener('change', () => { dirty = true; });

        const infoCard = this.el('section', undefined, 'card hub-form-card');
        const infoHead = this.el('div', undefined, 'hub-form-card-head');
        infoHead.append(this.el('h2', 'Thông tin lộ trình'));
        if (data?.status) {
            infoHead.append(this.el('span', this.statusLabel(data.status), this.statusBadgeClass(data.status)));
        }
        infoCard.append(infoHead);

        const title = this.field(infoCard, 'Tiêu đề kế hoạch', 'text', data?.title, 'Ví dụ: Luyện Writing Task 2');
        const levelRow = this.el('div', undefined, 'hub-form-row');
        const current = this.levelField(levelRow, 'Cấp độ hiện tại', data ? data.current_level : this.options.current_level);
        const target = this.levelField(levelRow, 'Cấp độ mục tiêu', data?.target_level);
        infoCard.append(levelRow);

        const dateRow = this.el('div', undefined, 'hub-form-row');
        const start = this.field(dateRow, 'Từ ngày', 'date', defaultStart);
        const end = this.field(dateRow, 'Đến ngày', 'date', defaultEnd);
        infoCard.append(dateRow);

        const status = this.selectField(
            infoCard,
            'Trạng thái kế hoạch',
            ['Draft', 'Active', 'Completed', 'Archived'].map(x => ({ value: x, label: this.statusLabel(x) })),
            data?.status || 'Draft'
        );
        const description = this.field(infoCard, 'Mục tiêu chung', 'textarea', data?.description, 'Mô tả ngắn trọng tâm kỹ năng hoặc mục tiêu của lộ trình');

        const stepsCard = this.el('section', undefined, 'card hub-form-card');
        const stepsHead = this.el('div', undefined, 'hub-form-card-head');
        const stepCountLabel = this.el('span', '0 bước', 'hub-tag tabular');
        const stepsTitleWrap = this.el('div', undefined, 'hub-step-title-group');
        stepsTitleWrap.append(this.el('h2', 'Các bước học tập'), stepCountLabel);
        stepsHead.append(stepsTitleWrap);

        const steps = this.el('div', undefined, 'hub-steps-stack');
        const rows = [];

        const syncStepNumbers = () => {
            stepCountLabel.textContent = `${rows.length} bước`;
            rows.forEach((entry, idx) => {
                entry.numBadge.textContent = `Bước ${idx + 1}`;
                entry.delBtn.hidden = !canEdit || rows.length <= 1;
            });
        };

        const add = (item = {}, insertIndex = null) => {
            const box = this.el('section', undefined, 'hub-step-card');
            const stepHead = this.el('div', undefined, 'hub-step-head');
            const titleGroup = this.el('div', undefined, 'hub-step-title-group');
            const numBadge = this.el('span', 'Bước 1', 'hub-step-num');
            const statusPill = this.el('span', this.statusLabel(item.status || 'Not Started'), this.statusBadgeClass(item.status || 'Not Started'));
            titleGroup.append(numBadge, statusPill);

            const delBtn = this.el('button', 'Xóa bước', 'hub-ghost-danger hub-file-action');
            delBtn.type = 'button';
            stepHead.append(titleGroup, delBtn);
            box.append(stepHead);

            const topRow = this.el('div', undefined, 'hub-form-row-3');
            const t = this.field(topRow, 'Tên bước', 'text', item.title, 'Ví dụ: Hoàn thành 2 đề Reading');
            const date = this.field(topRow, 'Ngày dự kiến', 'date', item.planned_date || start.value || defaultStart);
            const state = this.selectField(
                topRow,
                'Trạng thái bước',
                ['Not Started', 'In Progress', 'Completed'].map(x => ({ value: x, label: this.statusLabel(x) })),
                item.status || 'Not Started'
            );
            state.addEventListener('change', () => {
                statusPill.textContent = this.statusLabel(state.value);
                statusPill.className = this.statusBadgeClass(state.value);
            });
            box.append(topRow);

            const detailRow = this.el('div', undefined, 'hub-form-row');
            const d = this.field(detailRow, 'Nội dung', 'textarea', item.description, 'Chi tiết hoạt động học tập');
            const notes = this.field(detailRow, 'Ghi chú', 'textarea', item.notes, 'Ghi chú tự đánh giá hoặc điểm cần lưu ý');
            box.append(detailRow);

            const resBox = this.el('div', undefined, 'hub-resource-box');
            resBox.append(this.el('label', 'Tài liệu đính kèm'));
            const refs = new Set(item.resources || []);
            const labels = { ...(item.resource_labels || {}) };
            const list = this.el('div', undefined, 'hub-choice-list');

            const redraw = () => {
                for (const stale of resBox.querySelectorAll('[data-resource-files]')) {
                    if (!refs.has(stale.dataset.resourceFiles)) stale.remove();
                }
                list.replaceChildren();
                if (!refs.size) {
                    list.append(this.el('span', 'Chưa gắn tài liệu nào cho bước này', 'muted'));
                    return;
                }
                for (const r of refs) {
                    const labelText = labels[r] || r;
                    if (canEdit) {
                        const chip = this.el('span', undefined, 'hub-chip hub-chip-group');
                        const openChip = this.el('button', undefined, 'hub-chip-open');
                        openChip.type = 'button';
                        openChip.setAttribute('aria-label', `Mở tài liệu ${labelText}`);
                        openChip.append(document.createTextNode(labelText), this.svg('external'));
                        openChip.onclick = () => this.openResourceFiles(r, chip);
                        const removeChip = this.el('button', undefined, 'hub-chip-remove');
                        removeChip.type = 'button';
                        removeChip.setAttribute('aria-label', `Bỏ tài liệu ${labelText}`);
                        removeChip.append(this.svg('close'));
                        removeChip.onclick = () => {
                            refs.delete(r);
                            dirty = true;
                            redraw();
                        };
                        chip.append(openChip, removeChip);
                        list.append(chip);
                    } else {
                        const chip = this.el('button', undefined, 'hub-chip');
                        chip.type = 'button';
                        chip.setAttribute('aria-label', `Mở tài liệu ${labelText}`);
                        chip.append(document.createTextNode(labelText), this.svg('external'));
                        chip.onclick = () => this.openResourceFiles(r, chip);
                        list.append(chip);
                    }
                }
            };
            redraw();
            resBox.append(list);

            if (item.unavailable_resources) {
                resBox.append(this.el('p', 'Một số tài liệu trước đây không còn được phép truy cập.', 'notice'));
            }

            if (canEdit) {
                const searchRow = this.el('div', undefined, 'hub-resource-search');
                const searchInput = this.el('input');
                searchInput.type = 'search';
                searchInput.placeholder = 'Tìm tài liệu trong thư viện để gắn vào bước...';
                searchInput.setAttribute('aria-label', 'Tìm tài liệu để gắn vào bước');
                const choices = this.el('div', undefined, 'hub-choice-list');
                const runStepSearch = async () => {
                    const found = await this.call('resources.search_resources', { query: searchInput.value.trim(), limit: 8 });
                    choices.replaceChildren();
                    const foundItems = found.resources || [];
                    if (!foundItems.length) {
                        choices.append(this.el('span', 'Không tìm thấy tài liệu phù hợp trong thư viện.', 'muted'));
                        return;
                    }
                    for (const r of foundItems) {
                        const addChoice = this.button(r.title, () => {
                            refs.add(r.name);
                            labels[r.name] = r.title;
                            dirty = true;
                            redraw();
                        }, 'secondary hub-file-action');
                        addChoice.prepend(this.svg('plus'));
                        choices.append(addChoice);
                    }
                };
                searchInput.addEventListener('keydown', (e) => {
                    if (e.key === 'Enter') {
                        e.preventDefault();
                        searchBtn.click();
                    }
                });
                const searchBtn = this.button('Tìm tài liệu', runStepSearch, 'secondary hub-file-action');
                searchRow.append(searchInput, searchBtn);
                resBox.append(searchRow, choices);
            }

            box.append(resBox);

            const entry = {
                read: () => ({
                    title: t.value.trim(),
                    description: d.value,
                    planned_date: date.value,
                    status: state.value,
                    notes: notes.value,
                    resources: [...refs]
                }),
                box,
                numBadge,
                delBtn,
                focusTitle: () => t.focus(),
                focusDate: () => date.focus(),
                focusState: () => state.focus()
            };

            delBtn.onclick = () => {
                if (rows.length <= 1) return;
                const snapshot = entry.read();
                const idx = rows.indexOf(entry);
                rows.splice(idx, 1);
                box.remove();
                dirty = true;
                syncStepNumbers();
                const hasContent = Boolean(snapshot.title || snapshot.description || snapshot.notes || snapshot.resources.length);
                if (hasContent) {
                    const undoNotice = this.el('div', undefined, 'notice');
                    undoNotice.setAttribute('role', 'status');
                    undoNotice.append(this.el('span', `Đã xóa bước "${snapshot.title || `Bước ${idx + 1}`}".`));
                    const undoBtn = this.button('Hoàn tác', () => {
                        this.clearError();
                        add({ ...snapshot, resource_labels: labels }, Math.min(idx, rows.length));
                    }, 'secondary');
                    undoNotice.append(undoBtn);
                    this.alertSlot.replaceChildren(undoNotice);
                }
            };

            if (insertIndex !== null && insertIndex < rows.length) {
                rows.splice(insertIndex, 0, entry);
                steps.insertBefore(box, steps.children[insertIndex] || null);
            } else {
                rows.push(entry);
                steps.append(box);
            }
            syncStepNumbers();
        };

        if (canEdit) {
            const addStepBtn = this.button('Thêm bước', () => add(), 'secondary');
            addStepBtn.prepend(this.svg('plus'));
            stepsHead.append(addStepBtn);
        }
        stepsCard.append(stepsHead, steps);

        for (const item of data?.items?.length ? data.items : [{}]) {
            add(item);
        }

        const validateBeforeSave = () => {
            this.clearError();
            if (!title.value.trim()) {
                this.fail(new Error('Vui lòng nhập tiêu đề cho kế hoạch.'));
                title.focus();
                return false;
            }
            if (!start.value || !end.value || start.value > end.value) {
                this.fail(new Error('Ngày bắt đầu và ngày kết thúc không hợp lệ (Từ ngày phải trước hoặc bằng Đến ngày).'));
                (start.value && end.value ? end : start).focus();
                return false;
            }
            if (!rows.length) {
                this.fail(new Error('Kế hoạch cần có ít nhất một bước học.'));
                return false;
            }
            for (let i = 0; i < rows.length; i++) {
                const val = rows[i].read();
                if (!val.title) {
                    this.fail(new Error(`Vui lòng nhập tên cho Bước ${i + 1}.`));
                    rows[i].focusTitle();
                    return false;
                }
                if (!val.planned_date || val.planned_date < start.value || val.planned_date > end.value) {
                    this.fail(new Error(`Ngày dự kiến của Bước ${i + 1} phải nằm trong khoảng ${this.fmtDate(start.value)} – ${this.fmtDate(end.value)}.`));
                    rows[i].focusDate();
                    return false;
                }
                if (status.value === 'Completed' && val.status !== 'Completed') {
                    this.fail(new Error('Chỉ đánh dấu kế hoạch Hoàn thành khi tất cả các bước đã Hoàn thành.'));
                    rows[i].focusState();
                    return false;
                }
            }
            return true;
        };

        form.append(infoCard, stepsCard);

        if (canEdit) {
            const actionBar = this.el('div', undefined, 'hub-action-bar');
            const leftGroup = this.el('div', undefined, 'hub-action-group');
            const rightGroup = this.el('div', undefined, 'hub-action-group');

            if (data?.name) {
                const delPlanBtn = this.button('Xóa kế hoạch', async () => {
                    const ok = await this.confirmDialog({
                        title: 'Xóa kế hoạch này?',
                        body: `Kế hoạch "${data.title}" và toàn bộ các bước bên trong sẽ bị xóa vĩnh viễn.`,
                        confirmLabel: 'Xóa kế hoạch',
                        cancelLabel: 'Hủy',
                        danger: true
                    });
                    if (!ok) return;
                    await this.call('learning_plans.delete_plan', { name: data.name }, true);
                    dirty = false;
                    await this.plans('Đã xóa kế hoạch học tập.');
                }, 'hub-ghost-danger');
                leftGroup.append(delPlanBtn);
            }

            const saveBtn = this.button('Lưu kế hoạch', async () => {
                if (!validateBeforeSave()) return;
                await this.call('learning_plans.save_plan', {
                    name: data?.name || null,
                    payload: {
                        title: title.value.trim(),
                        description: description.value,
                        current_level: current.value,
                        target_level: target.value,
                        start_date: start.value,
                        end_date: end.value,
                        status: status.value,
                        items: rows.map(r => r.read())
                    }
                }, true);
                dirty = false;
                await this.plans('Đã lưu kế hoạch học tập.');
            });
            rightGroup.append(saveBtn);
            actionBar.append(leftGroup, rightGroup);
            form.append(actionBar);
        } else {
            for (const el of form.querySelectorAll('input,textarea,select,button')) el.disabled = true;
        }

        this.root.replaceChildren(header, this.alertSlot, form);
    }

    async proposalForm() {
        const header = this.el('div', undefined, 'hub-header');
        const headerMain = this.el('div', undefined, 'hub-header-main');
        headerMain.append(
            this.el('h1', 'Đề xuất lộ trình bằng AI'),
            this.el('p', 'AI chỉ dùng dữ liệu được phép và metadata tài liệu, bạn cần xem lại trước khi lưu', 'muted hub-subtitle')
        );
        const backBtn = this.button('Quay lại', () => this.plans(), 'secondary');
        backBtn.prepend(this.svg('arrowLeft'));
        header.append(headerMain, backBtn);

        this.alertSlot = this.el('div', undefined, 'hub-alert-slot');

        const form = this.el('form', undefined, 'card hub-form-card');
        form.noValidate = true;

        if (this.options.current_level) {
            const levelMeta = this.el('div', undefined, 'hub-card-tags');
            levelMeta.append(this.el('span', `Cấp độ hiện tại: ${this.options.current_level}`, 'hub-tag'));
            form.append(levelMeta);
        }

        const goal = this.field(form, 'Mục tiêu học tập', 'textarea', '', 'Ví dụ: Đạt IELTS 7.0 trong 8 tuần, ưu tiên cải thiện Writing Task 2 và Speaking Part 2');
        const target = this.levelField(form, 'Cấp độ mục tiêu (tùy chọn)', '', 'Tự nhận diện từ mục tiêu');
        const dateRow = this.el('div', undefined, 'hub-form-row');
        const start = this.field(dateRow, 'Từ ngày', 'date', this.todayIso());
        const end = this.field(dateRow, 'Đến ngày', 'date', this.todayIso(30));
        form.append(dateRow);

        const actionBar = this.el('div', undefined, 'hub-action-bar');
        const submitBtn = this.el('button', 'Tạo đề xuất');
        submitBtn.type = 'submit';
        actionBar.append(this.button('Hủy', () => this.plans(), 'secondary'), submitBtn);
        form.append(actionBar);

        form.addEventListener('submit', async (e) => {
            e.preventDefault();
            this.clearError();
            if (!goal.value.trim()) {
                this.fail(new Error('Vui lòng nhập mục tiêu học tập để tạo đề xuất.'));
                goal.focus();
                return;
            }
            if (!start.value || !end.value || start.value > end.value) {
                this.fail(new Error('Khoảng ngày đề xuất không hợp lệ.'));
                start.focus();
                return;
            }
            submitBtn.disabled = true;
            submitBtn.setAttribute('aria-busy', 'true');
            try {
                const p = await this.call('learning_plans.propose_plan', {
                    goal: goal.value.trim(),
                    target_level: target.value,
                    start_date: start.value,
                    end_date: end.value
                }, true);
                await this.review(p.proposal_token);
            } catch (err) {
                this.fail(err);
            } finally {
                submitBtn.disabled = false;
                submitBtn.removeAttribute('aria-busy');
            }
        });

        this.root.replaceChildren(header, this.alertSlot, form);
    }

    async review(token) {
        const header = this.el('div', undefined, 'hub-header');
        const headerMain = this.el('div', undefined, 'hub-header-main');
        headerMain.append(
            this.el('h1', 'Xem lại đề xuất lộ trình'),
            this.el('p', 'Kiểm tra kỹ các bước trước khi lưu vào kế hoạch chính thức của bạn', 'muted hub-subtitle')
        );
        header.append(headerMain);

        this.alertSlot = this.el('div', undefined, 'hub-alert-slot');
        const skeletonWrap = this.el('div', undefined, 'grid');
        skeletonWrap.append(this.skeletonCards(1));
        this.root.replaceChildren(header, this.alertSlot, skeletonWrap);

        try {
            const d = await this.call('learning_plans.review_proposal', { token });
            const notice = this.el('div', 'Đề xuất này chưa được lưu. Bạn có thể xác nhận lưu ngay hoặc chuyển sang chỉnh sửa từng bước.', 'notice');
            notice.setAttribute('role', 'status');

            const preview = this.el('article', undefined, 'card hub-form-card');
            const tags = this.el('div', undefined, 'hub-card-tags');
            tags.append(this.el('span', 'Đề xuất AI · Bản nháp', 'badge badge-neutral'));
            if (d.proposal.current_level || d.proposal.target_level) {
                const lvl = d.proposal.current_level && d.proposal.target_level
                    ? `${d.proposal.current_level} → ${d.proposal.target_level}`
                    : (d.proposal.target_level || d.proposal.current_level);
                tags.append(this.el('span', lvl, 'hub-tag'));
            }
            preview.append(
                tags,
                this.el('h2', d.proposal.title),
                this.el('p', `${this.fmtDate(d.proposal.start_date)} – ${this.fmtDate(d.proposal.end_date)}`, 'hub-meta-line tabular')
            );
            if (d.proposal.description) {
                preview.append(this.el('p', d.proposal.description, 'hub-card-desc'));
            }

            const stepsStack = this.el('div', undefined, 'hub-steps-stack');
            d.proposal.items.forEach((s, idx) => {
                s.resource_labels = d.resource_labels;
                const stepBox = this.el('section', undefined, 'hub-step-card');
                const stepHead = this.el('div', undefined, 'hub-step-head');
                const titleGroup = this.el('div', undefined, 'hub-step-title-group');
                titleGroup.append(
                    this.el('span', `Bước ${idx + 1}`, 'hub-step-num'),
                    this.el('h3', s.title)
                );
                stepHead.append(titleGroup, this.el('span', this.fmtDate(s.planned_date), 'hub-tag tabular'));
                stepBox.append(stepHead);
                if (s.description) stepBox.append(this.el('p', s.description, 'hub-card-desc'));
                if (s.resources?.length) {
                    const resList = this.el('div', undefined, 'hub-choice-list');
                    for (const r of s.resources) {
                        const label = d.resource_labels[r] || r;
                        const chip = this.el('button', undefined, 'hub-chip');
                        chip.type = 'button';
                        chip.setAttribute('aria-label', `Mở tài liệu ${label}`);
                        chip.append(document.createTextNode(label), this.svg('external'));
                        chip.onclick = () => this.openResourceFiles(r, chip);
                        resList.append(chip);
                    }
                    stepBox.append(resList);
                }
                stepsStack.append(stepBox);
            });
            preview.append(stepsStack);

            const actionBar = this.el('div', undefined, 'hub-action-bar');
            const leftGroup = this.el('div', undefined, 'hub-action-group');
            const rightGroup = this.el('div', undefined, 'hub-action-group');

            leftGroup.append(
                this.button('Bỏ đề xuất', () => {
                    history.replaceState(null, '', location.pathname);
                    return this.plans();
                }, 'secondary'),
                this.button('Chỉnh sửa thủ công', () => {
                    history.replaceState(null, '', location.pathname);
                    return this.editor(d.proposal, { fromProposal: true });
                }, 'secondary')
            );
            rightGroup.append(
                this.button('Xác nhận và lưu', async () => {
                    await this.call('learning_plans.save_proposal', { token }, true);
                    history.replaceState(null, '', location.pathname);
                    await this.plans('Đã lưu kế hoạch từ đề xuất AI.');
                })
            );
            actionBar.append(leftGroup, rightGroup);
            preview.append(actionBar);

            this.root.replaceChildren(header, this.alertSlot, notice, preview);
        } catch (e) {
            skeletonWrap.replaceChildren();
            this.fail(e, () => this.review(token));
        }
    }
}
window.LingLearningHub = LingLearningHub;
