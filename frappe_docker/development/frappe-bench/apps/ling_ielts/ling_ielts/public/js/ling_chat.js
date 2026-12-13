/* Shared authenticated UI. Every record and tool remains authorized by the server. */
(() => {
    // Safe, dependency-free renderer: escape first, then apply a small markdown subset
    // (bold/italic/code/links/headings/lists) and optional JSON data cards.
    const escapeHtml = (value) => String(value ?? '')
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');

    const inlineFormat = (value) => {
        let text = escapeHtml(value);
        text = text.replace(/`([^`]+)`/g, (_, code) => '<code>' + code + '</code>');
        text = text.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
        text = text.replace(/__([^_]+)__/g, '<strong>$1</strong>');
        text = text.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>');
        text = text.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>');
        return text;
    };

    const markdownBlocks = (value) => {
        const lines = String(value ?? '').split('\n');
        const html = [];
        let paragraph = [];
        const flush = () => { if (paragraph.length) { html.push('<p>' + paragraph.join('<br>') + '</p>'); paragraph = []; } };
        let index = 0;
        while (index < lines.length) {
            const line = lines[index];
            if (!line.trim()) { flush(); index += 1; continue; }
            let match;
            if ((match = line.match(/^(#{1,4})\s+(.*)$/))) {
                flush(); const level = match[1].length;
                html.push('<h' + level + '>' + inlineFormat(match[2]) + '</h' + level + '>'); index += 1; continue;
            }
            if ((match = line.match(/^\s*[-*•]\s+(.*)$/))) {
                flush(); const items = [];
                while (index < lines.length && (match = lines[index].match(/^\s*[-*•]\s+(.*)$/))) { items.push('<li>' + inlineFormat(match[1]) + '</li>'); index += 1; }
                html.push('<ul>' + items.join('') + '</ul>'); continue;
            }
            if ((match = line.match(/^\s*\d+[.)]\s+(.*)$/))) {
                flush(); const items = [];
                while (index < lines.length && (match = lines[index].match(/^\s*\d+[.)]\s+(.*)$/))) { items.push('<li>' + inlineFormat(match[1]) + '</li>'); index += 1; }
                html.push('<ol>' + items.join('') + '</ol>'); continue;
            }
            paragraph.push(inlineFormat(line)); index += 1;
        }
        flush();
        return html.join('');
    };

    const splitFences = (value) => {
        const lines = String(value ?? '').split('\n');
        const parts = []; let buffer = []; let index = 0;
        while (index < lines.length) {
            const match = lines[index].match(/^```(.*)$/);
            if (!match) { buffer.push(lines[index]); index += 1; continue; }
            if (buffer.length) { parts.push({ type: 'text', text: buffer.join('\n') }); buffer = []; }
            const lang = (match[1] || '').trim().toLowerCase();
            const code = []; index += 1;
            while (index < lines.length && !/^```\s*$/.test(lines[index])) { code.push(lines[index]); index += 1; }
            index += 1;
            parts.push({ type: 'code', lang, text: code.join('\n') });
        }
        if (buffer.length) parts.push({ type: 'text', text: buffer.join('\n') });
        return parts;
    };

    const DATA_LANGS = new Set(['ling-data', 'ling-cards', 'ling-json', 'json']);

    const normalizeFields = (fields) => {
        if (!Array.isArray(fields)) return [];
        return fields.map((field) => {
            if (Array.isArray(field) && field.length >= 2) return { label: String(field[0]), value: String(field[1]) };
            if (field && typeof field === 'object') return { label: String(field.label ?? field.name ?? ''), value: String(field.value ?? field.text ?? '') };
            return field == null ? null : { label: '', value: String(field) };
        }).filter((field) => field && (field.label || field.value));
    };

    const renderCards = (container, data) => {
        if (!data || typeof data !== 'object' || !Array.isArray(data.items)) return false;
        const wrap = document.createElement('div'); wrap.className = 'lai-cards';
        if (data.title) { const title = document.createElement('div'); title.className = 'lai-cards-title'; title.textContent = data.title; wrap.append(title); }
        for (const item of data.items) {
            if (item == null) continue;
            const card = document.createElement('div'); card.className = 'lai-card';
            if (typeof item !== 'object') { card.textContent = String(item); wrap.append(card); continue; }
            const head = document.createElement('div'); head.className = 'lai-card-head';
            const left = document.createElement('div');
            const title = document.createElement('div'); title.className = 'lai-card-title'; title.textContent = item.title ?? item.name ?? ''; left.append(title);
            if (item.subtitle) { const subtitle = document.createElement('div'); subtitle.className = 'lai-card-subtitle'; subtitle.textContent = item.subtitle; left.append(subtitle); }
            head.append(left);
            if (item.badge) { const badge = document.createElement('span'); badge.className = 'lai-badge'; badge.textContent = item.badge; head.append(badge); }
            card.append(head);
            const fields = normalizeFields(item.fields);
            if (fields.length) {
                const grid = document.createElement('div'); grid.className = 'lai-card-fields';
                for (const field of fields) {
                    const cell = document.createElement('div'); cell.className = 'lai-field';
                    if (field.label) { const label = document.createElement('span'); label.className = 'lai-field-label'; label.textContent = field.label; cell.append(label); }
                    const value = document.createElement('span'); value.className = 'lai-field-value'; value.textContent = field.value; cell.append(value);
                    grid.append(cell);
                }
                card.append(grid);
            }
            if (item.note) { const note = document.createElement('div'); note.className = 'lai-card-note'; note.textContent = item.note; card.append(note); }
            wrap.append(card);
        }
        container.append(wrap);
        return true;
    };

    const renderRich = (container, value) => {
        container.replaceChildren();
        const text = String(value ?? '');
        for (const part of splitFences(text)) {
            if (part.type === 'text') {
                const block = document.createElement('div');
                block.innerHTML = markdownBlocks(part.text);
                if (block.innerHTML) container.append(block);
                continue;
            }
            if (DATA_LANGS.has(part.lang)) {
                let parsed = null;
                try { parsed = JSON.parse(part.text); } catch (_) { parsed = null; }
                if (parsed && renderCards(container, parsed)) continue;
            }
            const pre = document.createElement('pre'); const code = document.createElement('code');
            code.textContent = part.text; pre.append(code); container.append(pre);
        }
        if (!container.childNodes.length) container.textContent = text;
    };

    class LingAIChat {
        constructor(root, options = {}) {
            this.root = root; this.csrf = options.csrf || window.frappe?.csrf_token;
            this.session = null; this.version = 0; this.busy = false;
            this.mount(); this.init().catch(() => this.notice('Không thể mở trợ lý. Vui lòng đăng nhập lại hoặc tải lại trang.', true));
            window.addEventListener('pagehide', () => this.stop());
        }
        async api(method, args = {}, post = false) {
            const url = '/api/method/' + method;
            const response = await fetch(post ? url : url + '?' + new URLSearchParams(args), {
                method: post ? 'POST' : 'GET', credentials: 'same-origin',
                headers: post ? {'Content-Type': 'application/json', 'X-Frappe-CSRF-Token': this.csrf} : {},
                ...(post ? {body: JSON.stringify(args)} : {})
            });
            let body; try { body = await response.json(); } catch (_) { throw new Error('Server không phản hồi dữ liệu.'); }
            if (!response.ok || body.exc) {
                let message = 'Không thể xử lý yêu cầu. Kiểm tra kết nối hoặc quyền truy cập.';
                if (body._server_messages) {
                    try { const rows = JSON.parse(body._server_messages); message = rows.map(x => JSON.parse(x).message).join('\n'); } catch (_) { /* no raw exception traces */ }
                }
                // Render errors as text, never as provider/ERP HTML.
                throw new Error(message.replace(/<[^>]*>/g, '') || 'Yêu cầu bị từ chối.');
            }
            return body.message;
        }
        mount() {
            this.root.classList.toggle('lai-embedded', window.self !== window.top);
            this.root.innerHTML = `<div class="lai-shell"><aside class="lai-sidebar"><div class="lai-brand"><img src="/assets/ling_ielts/ling-logo.svg" alt="">Ling IELTS</div><button class="lai-button lai-new">+ Cuộc trò chuyện mới</button><small>Lịch sử hội thoại</small><nav class="lai-threads" aria-label="Lịch sử hội thoại"></nav><a class="lai-back" href="/desk/ling-ielts/ling-overview" target="_top">← Quay lại hệ thống</a></aside><section class="lai-main"><header class="lai-header"><div><h1>Trợ lý AI</h1><p>Học tập rõ hướng · Tra cứu đúng quyền</p></div><span class="lai-role">Đang tải…</span></header><div class="lai-status" role="status">Đang kết nối…</div><div class="lai-scroll"><div class="lai-content" role="log" aria-label="Nội dung hội thoại" aria-live="polite"></div></div><footer class="lai-composer"><div class="lai-progress" role="status"></div><form class="lai-form"><textarea aria-label="Tin nhắn cho trợ lý AI" maxlength="8000" placeholder="Hỏi về lịch học, kết quả hoặc kế hoạch ôn tập" rows="2" disabled></textarea><button type="submit" class="lai-button lai-send" disabled>Gửi ↗</button></form><p class="lai-footnote">AI chỉ tra cứu dữ liệu bạn có quyền xem; không duyệt đơn, thu tiền hay sửa hồ sơ. Hãy đối chiếu gợi ý với giáo viên</p></footer></section></div>`;
            this.messages = this.root.querySelector('.lai-content'); this.input = this.root.querySelector('textarea');
            this.form = this.root.querySelector('form'); this.send = this.root.querySelector('.lai-send');
            this.form.addEventListener('submit', event => {event.preventDefault(); this.submit();});
            this.input.addEventListener('keydown', event => {
                if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {event.preventDefault(); this.submit();}
            });
            this.root.querySelector('.lai-new').addEventListener('click', () => {
                this.stop(); this.session = null; this.pending = null; this.setBusy(false); this.notice(''); this.welcome();
                this.root.querySelectorAll('.lai-thread').forEach(el => el.removeAttribute('aria-current'));
            });
        }
        notice(message, error = false) { const el = this.root.querySelector('.lai-status'); el.textContent = message; el.dataset.error = String(error); el.setAttribute('role', error ? 'alert' : 'status'); }
        progress(message) { this.root.querySelector('.lai-progress').textContent = message; }
        setBusy(value) { this.busy = value; this.send.disabled = value || !this.boot?.ai_ready; this.input.disabled = value || !this.boot?.ai_ready; this.progress(value ? 'Trợ lý đang tra cứu và kiểm tra quyền dữ liệu…' : ''); }
        stop() { this.version++; clearTimeout(this.timer); clearTimeout(this.streamTimer); this.clearPartial?.(); }
        async init() {
            this.boot = await this.api('ling_ielts.api.assistant.bootstrap');
            const labels = {manager: 'Quản lý', teacher: 'Giáo viên', student: 'Học viên', guardian: 'Phụ huynh', staff: 'Nhân viên'};
            this.root.querySelector('.lai-role').textContent = labels[this.boot.persona] || 'Tài khoản';
            this.root.querySelector('.lai-back').href = ['student','guardian'].includes(this.boot.persona) ? '/ling-portal' : '/desk/ling-ielts/ling-overview';
            this.notice(this.boot.ai_ready ? 'Hội thoại riêng tư · Dữ liệu được kiểm tra theo vai trò và quan hệ lớp/học viên.' : this.boot.ai_message, !this.boot.ai_ready);
            if(this.boot.can_configure) {
                const link=document.createElement('a');link.className='lai-back';link.href='/desk/ling-ai-settings';link.target='_top';link.textContent='Cài đặt AI (quản trị hệ thống)';this.root.querySelector('.lai-sidebar').append(link);
            }
            this.setBusy(false); this.welcome(); await this.threads();
        }
        welcome() {
            const heroArt = `<svg class="lai-hero-art" viewBox="0 0 220 140" fill="none" aria-hidden="true"><path d="M0 118C44 92 86 132 132 104C172 80 198 112 220 98V140H0Z" fill="#3978D5" fill-opacity=".10"/><path d="M24 128C66 106 108 136 154 114C186 98 206 118 220 112V140H24Z" fill="#3978D5" fill-opacity=".12"/><g transform="translate(114 20)" stroke="#3978D5" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M44 16 8 33l36 17 36-17-36-17Z" fill="#FFFFFF" fill-opacity=".75"/><path d="M22 41v18c0 6 10 11 22 11s22-5 22-11V41"/><path d="M80 33v21"/></g></svg>`;
            this.messages.innerHTML = `<section class="lai-welcome"><div class="lai-welcome-lead"><div class="lai-welcome-copy"><h2>Hiểu việc học.<br>Rõ bước tiếp theo</h2><p>Tra cứu thông tin và tìm hướng ôn luyện từ dữ liệu bạn được phép xem.</p></div>${heroArt}</div><div class="lai-suggestion-heading">Bắt đầu từ một câu hỏi <span>Gợi ý theo vai trò</span></div><div class="lai-prompts"></div></section>`;
            const suggestions = {
                teacher: ['Hôm nay tôi có những buổi dạy nào?', 'Các lớp tôi phụ trách có bao nhiêu học viên?', 'Thống kê điểm số của các lớp tôi đang dạy hiện tại.', 'Tổng hợp chuyên cần của các lớp tôi phụ trách tháng này.'],
                guardian: ['Tổng hợp kết quả học tập của con tôi.', 'Con tôi cần cải thiện phần nào theo kết quả hiện có?', 'Hướng dẫn tôi theo dõi chuyên cần và xin nghỉ cho con.'],
                student: ['Tổng hợp kết quả học tập gần đây của tôi.', 'Gợi ý kế hoạch ôn luyện theo điểm hiện có của tôi.', 'Tôi có những buổi học nào sắp tới?'],
                manager: ['Tổng quan số học viên và lớp của trung tâm.', 'Thống kê sĩ số từng lớp.', 'Tổng hợp điểm và chuyên cần toàn trung tâm.', 'Tổng hợp học phí và công nợ theo công ty.']
            };
            for (const question of suggestions[this.boot?.persona] || suggestions.manager) {
                const button = document.createElement('button'); button.type='button'; button.className='lai-prompt';
                const label = document.createElement('span'); label.className='lai-prompt-text'; label.textContent=question;
                const iconWrap = document.createElement('span'); iconWrap.className='lai-prompt-icon'; iconWrap.setAttribute('aria-hidden','true');
                iconWrap.innerHTML='<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M7 17 17 7M7 7h10v10"/></svg>';
                button.append(label, iconWrap);
                button.onclick = () => {this.input.value=question; this.input.focus();}; this.messages.querySelector('.lai-prompts').append(button);
            }
        }
        async threads() {
            const rows = await this.api('ling_ielts.api.ai.list_sessions', {limit:100});
            const nav = this.root.querySelector('.lai-threads'); nav.replaceChildren();
            for (const row of rows) {
                const button = document.createElement('button'); button.type='button'; button.className='lai-thread'; button.textContent=row.title;
                button.title=row.title; if (row.name===this.session) button.setAttribute('aria-current','true');
                button.onclick=()=>this.open(row.name).catch(error=>this.notice(error.message,true)); nav.append(button);
            }
            if (!rows.length) {const p=document.createElement('small'); p.textContent='Chưa có cuộc trò chuyện.'; nav.append(p);}
        }
        async open(name) {
            this.stop(); this.session=name; const version=this.version;
            this.notice(''); this.setBusy(true); this.messages.replaceChildren(); this.historyRows=[];
            try {
                const state=await this.api('ling_ielts.api.ai.get_session',{session:name});
                if(version!==this.version) return;
                await Promise.all([this.refreshHistory(), this.threads()]);
                if(version!==this.version) return;
                this.setBusy(state.status==='running');
                if(this.busy){this.poll(version);this.streamPoll(version);}
                else if(state.error) this.showFailure(state);
            } catch(error) {
                if(version===this.version) {this.setBusy(false); this.notice(error.message,true);}
            }
        }
        action(parent, caption, callback) {
            const button=document.createElement('button');
            button.type='button'; button.className='lai-button lai-retry';
            button.textContent=caption; button.onclick=callback;
            parent.append(button);
        }
        showFailure(state) {
            const rows=this.historyRows || [];
            const question=rows.find(row=>row.turn_id===state.turn_id && row.message?.role==='user');
            if(!question || !this.boot?.ai_ready || ['ACCOUNT_DISABLED','PERMISSION_DENIED','AUTH_REQUIRED','CONFIGURATION'].includes(state.error?.code)) {
                this.notice('Không thể thử lại yêu cầu này. Hãy kiểm tra quyền truy cập và cấu hình AI.',true);
                return;
            }
            const last=rows[rows.length-1];
            const inline=last?.turn_id===state.turn_id && last.message?.ling_error;
            this.notice(inline ? '' : 'Yêu cầu trước chưa hoàn tất.',!inline);
            const parent=inline ? this.messages.lastElementChild : this.root.querySelector('.lai-status');
            this.action(parent,'Thử lại',()=>this.submit({text:question.message.content,id:'retry_'+state.turn_id.slice(0,56)}));
            const scroll=this.root.querySelector('.lai-scroll');scroll.scrollTop=scroll.scrollHeight;
        }
        bubble(role, content, redacted=false) {
            const article=document.createElement('article'); article.className='lai-message'; article.dataset.role=role; article.dataset.redacted=String(redacted);
            const label=document.createElement('header'); label.textContent=role==='user'?'Bạn':'Trợ lý Ling IELTS';
            const text=document.createElement('div');
            if(redacted || role!=='assistant') text.textContent=content;
            else { text.className='lai-rich'; renderRich(text, content); }
            article.append(label,text); this.messages.append(article);
        }
        async refreshHistory() {
            const name=this.session, version=this.version;
            const rows=await this.api('ling_ielts.api.ai.get_history',{session:name,limit:100,recent:1});
            if(name!==this.session || version!==this.version) return;
            this.historyRows=rows;
            this.messages.replaceChildren();
            for(const row of rows) {
                if(row.redacted) {if(!this.messages.lastElementChild?.dataset.redacted || this.messages.lastElementChild.dataset.redacted!=='true') this.bubble('assistant','Nội dung được ẩn do quyền truy cập nguồn dữ liệu đã thay đổi.',true); continue;}
                if(['user','assistant'].includes(row.message?.role) && row.message.content) this.bubble(row.message.role,row.message.content);
            }
            if(!rows.length) this.welcome();
            if(rows.length===100) {const p=document.createElement('small');p.textContent='Đang hiển thị các bản ghi gần nhất của hội thoại.';this.messages.prepend(p);}
            const scroll=this.root.querySelector('.lai-scroll');scroll.scrollTop=scroll.scrollHeight;
        }
        async submit(retry=null) {
            const text=retry?.text || this.input.value.trim(); if(!text || this.busy || !this.boot?.ai_ready) return;
            const version=this.version;
            this.notice('');
            this.messages.querySelectorAll('.lai-retry').forEach(button=>button.remove());
            this.setBusy(true);
            try {
                if(!this.session) {const row=await this.api('ling_ielts.api.ai.create_session',{title:text.slice(0,100)},true);if(version!==this.version)return;this.session=row.session;await this.threads();if(version!==this.version)return;}
                if(retry || !this.pending || this.pending.text!==text || this.pending.session!==this.session) this.pending={session:this.session,text,id:retry?.id || crypto.randomUUID()};
                await this.api('ling_ielts.api.ai.send_message',{session:this.session,message:text,request_id:this.pending.id},true);
                if(version!==this.version)return;
                if(!retry || this.input.value.trim()===text) this.input.value='';
                this.pending=null; await this.refreshHistory();
                if(version===this.version){this.poll(version); this.streamPoll(version);}
            } catch(error) {
                if(version!==this.version) return;
                this.setBusy(false); this.notice(error.message,true);
                const pending=this.pending;
                if(pending?.session===this.session) this.action(this.root.querySelector('.lai-status'),'Thử lại',()=>this.submit(pending));
                else if(this.session) this.action(this.root.querySelector('.lai-status'),'Tải lại',()=>this.open(this.session));
            }
        }
        poll(version, failures=0) {
            clearTimeout(this.timer);
            this.timer=setTimeout(async()=>{
                if(version!==this.version || !this.root.isConnected) return;
                try {
                    const state=await this.api('ling_ielts.api.ai.get_session',{session:this.session});
                    if(version!==this.version) return;
                    await this.refreshHistory();
                    if(version!==this.version) return;
                    if(state.status==='running') this.poll(version);
                    else {this.clearPartial(); this.setBusy(false); if(state.error) this.showFailure(state);else this.notice('Đã trả lời từ phạm vi dữ liệu được phép. Gợi ý học tập cần được đối chiếu với giáo viên.');}
                } catch(error) {
                    if(version!==this.version) return;
                    if(failures<3) this.poll(version,failures+1);
                    else {
                        this.setBusy(false);this.notice('Mất kết nối. Kiểm tra lại kết quả trước khi gửi tiếp.',true);
                        this.action(this.root.querySelector('.lai-status'),'Kiểm tra lại',()=>this.open(this.session));
                    }
                }
            },2000);
        }
        clearPartial() {
            const node = this.messages?.querySelector('.lai-streaming');
            if (node) node.remove();
        }
        renderPartial(text) {
            let node = this.messages.querySelector('.lai-streaming');
            if (!node) {
                node = document.createElement('article');
                node.className = 'lai-message lai-streaming';
                node.dataset.role = 'assistant';
                const header = document.createElement('header');
                header.textContent = 'Trợ lý Ling IELTS';
                const body = document.createElement('div');
                body.className = 'lai-rich';
                node.append(header, body);
                this.messages.append(node);
            }
            renderRich(node.querySelector('.lai-rich') || node.querySelector('div'), text);
            const scroll = this.root.querySelector('.lai-scroll');
            scroll.scrollTop = scroll.scrollHeight;
        }
        streamPoll(version) {
            clearTimeout(this.streamTimer);
            this.streamTimer = setTimeout(async () => {
                if (version !== this.version || !this.root.isConnected) return;
                try {
                    const partial = await this.api('ling_ielts.api.ai.get_partial', {session: this.session});
                    if (version !== this.version) return;
                    if (partial && partial.status === 'running' && partial.text) this.renderPartial(partial.text);
                    else this.clearPartial();
                    if (partial && partial.status === 'running') this.streamPoll(version);
                } catch (_) { this.clearPartial(); }
            }, 400);
        }
    }
    window.LingAIChat=LingAIChat;
})();
