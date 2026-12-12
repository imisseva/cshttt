/* Shared authenticated UI. Every record and tool remains authorized by the server. */
(() => {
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
            this.root.innerHTML = `<div class="lai-shell"><aside class="lai-sidebar"><div class="lai-brand"><img src="/assets/ling_ielts/ling-logo.svg" alt="">Ling IELTS</div><button class="lai-button lai-new">+ Cuộc trò chuyện mới</button><small>LỊCH SỬ CỦA BẠN</small><nav class="lai-threads" aria-label="Lịch sử hội thoại"></nav><a class="lai-back" href="/desk/ling-ielts/ling-overview" target="_top">← Quay lại hệ thống</a></aside><section class="lai-main"><header class="lai-header"><div><h1>Trợ lý AI</h1><p>Học tập rõ hướng. Tra cứu đúng quyền.</p></div><span class="lai-role">Đang tải…</span></header><div class="lai-status" role="status">Đang kết nối…</div><div class="lai-scroll"><div class="lai-content" role="log" aria-label="Nội dung hội thoại" aria-live="polite"></div></div><footer class="lai-composer"><div class="lai-progress" role="status"></div><form class="lai-form"><textarea aria-label="Tin nhắn cho trợ lý AI" maxlength="8000" placeholder="Hỏi về lịch học, kết quả hoặc kế hoạch ôn tập…" rows="2" disabled></textarea><button type="submit" class="lai-button lai-send" disabled>Gửi ↗</button></form><p class="lai-footnote">AI chỉ tra cứu dữ liệu bạn có quyền xem; không duyệt đơn, thu tiền hay sửa hồ sơ. Hãy đối chiếu gợi ý với giáo viên.</p></footer></section></div>`;
            this.messages = this.root.querySelector('.lai-content'); this.input = this.root.querySelector('textarea');
            this.form = this.root.querySelector('form'); this.send = this.root.querySelector('.lai-send');
            this.form.addEventListener('submit', event => {event.preventDefault(); this.submit();});
            this.input.addEventListener('keydown', event => {
                if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {event.preventDefault(); this.submit();}
            });
            this.root.querySelector('.lai-new').addEventListener('click', () => {
                this.stop(); this.session = null; this.pending = null; this.setBusy(false); this.welcome();
                this.root.querySelectorAll('.lai-thread').forEach(el => el.removeAttribute('aria-current'));
            });
        }
        notice(message, error = false) { const el = this.root.querySelector('.lai-status'); el.textContent = message; el.dataset.error = String(error); }
        progress(message) { this.root.querySelector('.lai-progress').textContent = message; }
        setBusy(value) { this.busy = value; this.send.disabled = value || !this.boot?.ai_ready; this.input.disabled = value || !this.boot?.ai_ready; this.progress(value ? 'Trợ lý đang tra cứu và kiểm tra quyền dữ liệu…' : ''); }
        stop() { this.version++; clearTimeout(this.timer); }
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
            this.messages.innerHTML = `<section class="lai-welcome"><div class="lai-welcome-lead"><span class="lai-eyebrow">TRỢ LÝ HỌC TẬP LING IELTS</span><h2>Hiểu việc học.<br>Rõ bước tiếp theo.</h2><p>Tra cứu thông tin và tìm hướng ôn luyện từ dữ liệu bạn được phép xem.</p><span class="lai-hero-symbol" aria-hidden="true">✳</span></div><div class="lai-suggestion-heading">Bắt đầu từ một câu hỏi <span>Gợi ý dành cho bạn</span></div><div class="lai-prompts"></div></section>`;
            const suggestions = {
                teacher: ['Hôm nay tôi có những buổi dạy nào?', 'Hướng dẫn tôi xem tiến bộ học viên trong lớp được phân công.', 'Gợi ý cách chuẩn bị buổi ôn luyện IELTS.'],
                guardian: ['Tổng hợp kết quả học tập của con tôi.', 'Con tôi cần cải thiện phần nào theo kết quả hiện có?', 'Hướng dẫn tôi theo dõi chuyên cần và xin nghỉ cho con.'],
                student: ['Tổng hợp kết quả học tập gần đây của tôi.', 'Gợi ý kế hoạch ôn luyện theo điểm hiện có của tôi.', 'Tôi có những buổi học nào sắp tới?'],
                manager: ['Tôi có thể tra cứu những dữ liệu nào với trợ lý?', 'Hướng dẫn xem tiến bộ của một học viên.', 'Gợi ý cách theo dõi chất lượng lớp học.']
            };
            for (const question of suggestions[this.boot?.persona] || suggestions.manager) {
                const button = document.createElement('button'); button.type='button'; button.className='lai-prompt'; button.textContent=question;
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
            await this.refreshHistory(); if(version!==this.version) return;
            await this.threads(); const state=await this.api('ling_ielts.api.ai.get_session',{session:name});
            this.setBusy(state.status==='running'); if(this.busy) this.poll(version); else if(state.error) this.notice(state.error.message || 'Yêu cầu trước chưa hoàn tất.',true);
        }
        bubble(role, content, redacted=false) {
            const article=document.createElement('article'); article.className='lai-message'; article.dataset.role=role; article.dataset.redacted=String(redacted);
            const label=document.createElement('header'); label.textContent=role==='user'?'Bạn':'Trợ lý Ling IELTS';
            const text=document.createElement('div'); text.textContent=content; article.append(label,text); this.messages.append(article);
        }
        async refreshHistory() {
            const name=this.session, version=this.version;
            const rows=await this.api('ling_ielts.api.ai.get_history',{session:name,limit:100,recent:1});
            if(name!==this.session || version!==this.version) return;
            this.messages.replaceChildren();
            for(const row of rows) {
                if(row.redacted) {if(!this.messages.lastElementChild?.dataset.redacted || this.messages.lastElementChild.dataset.redacted!=='true') this.bubble('assistant','Nội dung được ẩn do quyền truy cập nguồn dữ liệu đã thay đổi.',true); continue;}
                if(['user','assistant'].includes(row.message?.role) && row.message.content) this.bubble(row.message.role,row.message.content);
            }
            if(!rows.length) this.welcome();
            if(rows.length===100) {const p=document.createElement('small');p.textContent='Đang hiển thị các bản ghi gần nhất của hội thoại.';this.messages.prepend(p);}
            const scroll=this.root.querySelector('.lai-scroll');scroll.scrollTop=scroll.scrollHeight;
        }
        async submit() {
            const text=this.input.value.trim(); if(!text || this.busy || !this.boot?.ai_ready) return;
            const version=this.version;
            this.setBusy(true);
            try {
                if(!this.session) {const row=await this.api('ling_ielts.api.ai.create_session',{title:text.slice(0,100)},true);if(version!==this.version)return;this.session=row.session;await this.threads();if(version!==this.version)return;}
                if(!this.pending || this.pending.text!==text || this.pending.session!==this.session) this.pending={session:this.session,text,id:crypto.randomUUID()};
                await this.api('ling_ielts.api.ai.send_message',{session:this.session,message:text,request_id:this.pending.id},true);
                if(version!==this.version)return;
                this.input.value=''; this.pending=null; await this.refreshHistory(); this.poll(this.version);
            } catch(error) {if(version===this.version){this.setBusy(false);this.notice(error.message,true);}}
        }
        poll(version, failures=0) {
            clearTimeout(this.timer);
            this.timer=setTimeout(async()=>{
                if(version!==this.version || !this.root.isConnected) return;
                try {
                    const state=await this.api('ling_ielts.api.ai.get_session',{session:this.session});
                    if(version!==this.version) return;
                    await this.refreshHistory();
                    if(state.status==='running') this.poll(version);
                    else {this.setBusy(false); if(state.error) this.notice(state.error.message || 'Dịch vụ AI chưa phản hồi. Hãy thử lại.',true);else this.notice('Đã trả lời từ phạm vi dữ liệu được phép. Gợi ý học tập cần được đối chiếu với giáo viên.');}
                } catch(error) {if(failures<3) this.poll(version,failures+1);else {this.setBusy(false);this.notice('Mất kết nối. Mở lại hội thoại để kiểm tra kết quả trước khi gửi tiếp.',true);}}
            },2000);
        }
    }
    window.LingAIChat=LingAIChat;
})();
