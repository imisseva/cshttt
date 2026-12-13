/* Native Frappe API client; all authorization and validation remains on the server. */
class LingLearningHub {
    constructor(root, csrf) { this.root=root; this.csrf=csrf; this.start().catch(e=>this.fail(e)); }
    el(tag, text, cls) { const n=document.createElement(tag); if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n; }
    async api(method,args={},post=false) {
        const base='ling_ielts.api.';
        const r=await fetch('/api/method/'+base+method,{method:post?'POST':'GET',credentials:'same-origin',
            headers:post?{'Content-Type':'application/json','X-Frappe-CSRF-Token':this.csrf}:{},
            ...(post?{body:JSON.stringify(args)}:{})});
        const d=await r.json();if(!r.ok||d.exc){let message='Yêu cầu bị từ chối hoặc dữ liệu không hợp lệ.';try{message=JSON.parse(JSON.parse(d._server_messages||'[]')[0]).message||message;}catch(_){}throw new Error(message);}return d.message;
    }
    async call(method,args={},post=false){
        if(post)return this.api(method,args,true);
        const params=new URLSearchParams();for(const[k,v]of Object.entries(args))params.set(k,typeof v==='object'?JSON.stringify(v):v);
        const r=await fetch('/api/method/ling_ielts.api.'+method+'?'+params,{credentials:'same-origin'});const d=await r.json();
        if(!r.ok||d.exc)throw new Error('Không thể đọc dữ liệu. Kiểm tra quyền hoặc tải lại trang.');return d.message;
    }
    fail(e){this.root.setAttribute('aria-busy','false');const n=this.el('div',e.message||'Không thể hoàn tất yêu cầu.','notice error');n.classList.add('hub-error');n.setAttribute('role','alert');this.root.prepend(n);}
    button(text,fn,cls){const b=this.el('button',text,cls);b.type='button';b.onclick=async()=>{b.disabled=true;try{await fn();}catch(e){this.fail(e);}finally{b.disabled=false;}};return b;}
    async start(){if(window.self!==window.top)document.body.classList.add('ling-hub-embedded');this.root.setAttribute('aria-busy','true');this.root.setAttribute('aria-live','polite');for(const a of document.querySelectorAll('header nav a'))if(a.pathname===location.pathname)a.setAttribute('aria-current','page');this.options=await this.call('resources.resource_options');if(this.root.dataset.page==='learning-resources')await this.library();else await this.plans();this.root.setAttribute('aria-busy','false');}
    async library(){
        this.root.replaceChildren(this.el('h1','Thư viện học tập'),this.el('p','Tìm metadata được giáo viên nhập. Hệ thống không đọc nội dung file.','muted'));
        const toolbar=this.el('div',undefined,'toolbar');const query=this.el('input');query.placeholder='Tìm tài liệu hoặc mô tả mục tiêu';toolbar.append(query);
        const semantic=this.el('input');semantic.type='checkbox';semantic.checked=this.options.semantic_available;semantic.style.minWidth='auto';
        const semLabel=this.el('label',' Tìm theo ý nghĩa');semLabel.prepend(semantic);toolbar.append(semLabel);
        const filters={};const panel=this.el('details');panel.append(this.el('summary','Bộ lọc tài liệu'));const fields=this.el('div',undefined,'toolbar');
        const labels={resource_type:'Loại tài liệu',skill:'Kỹ năng',level:'Cấp độ',course:'Môn học',class:'Lớp',material_type:'Loại học liệu',assessment_type:'Loại bài kiểm tra'};
        for(const[key,values]of Object.entries(this.options.options)){const s=this.el('select');s.setAttribute('aria-label',labels[key]||key);s.append(new Option(labels[key]||key,''));for(const v of values)s.append(new Option(Object.values(v).find(x=>x!==v.name)||v.name,v.name));s.onchange=()=>{if(s.value)filters[key]=s.value;else delete filters[key];};fields.append(s);}
        panel.append(fields);const result=this.el('div',undefined,'grid');const note=this.el('div');
        const load=async()=>{const data=await this.call('resources.search_resources',{query:query.value,semantic:semantic.checked?1:0,filters});result.replaceChildren();note.replaceChildren();if(data.warning)note.append(this.el('p',data.warning,'notice'));if(!data.resources.length)result.append(this.el('p','Chưa có tài liệu phù hợp được chia sẻ.'));
            for(const r of data.resources){const card=this.el('article',undefined,'card');card.append(this.el('span',r.resource_type,'badge'),this.el('h2',r.title),this.el('p',r.description||'Chưa có mô tả.'));
                const files=this.el('div',undefined,'files');card.append(this.button('Xem file được phép',async()=>{const data=await this.call('resources.list_resource_files',{resource:r.name});files.replaceChildren();for(const f of data.files){files.append(this.button((f.file_name||'File')+' · '+f.file_role,async()=>{const file=await this.call('resources.get_resource_file',{name:f.name});window.open(file.file_url,'_blank','noopener');}));}}));card.append(files);result.append(card);}};
        toolbar.append(this.button('Tìm tài liệu',load,'secondary'));this.root.append(toolbar,panel,note,result);if(!this.options.semantic_available)this.root.append(this.el('p','Gemini chưa bật; tìm kiếm theo từ khóa và bộ lọc vẫn hoạt động.','muted'));await load();
    }
    async plans(){
        this.root.replaceChildren(this.el('h1','Kế hoạch học cá nhân'),this.el('p','Tự xây dựng lộ trình hoặc xem lại đề xuất AI trước khi lưu.','muted'));
        const toolbar=this.el('div',undefined,'toolbar');if(this.options.can_create_plan){const ai=this.button(this.options.plan_ai_available?'Đề xuất bằng AI':'AI chưa được cấu hình',()=>this.proposalForm(),'secondary');ai.disabled=!this.options.plan_ai_available;toolbar.append(this.button('Tạo kế hoạch',()=>this.editor()),ai);}this.root.append(toolbar);
        const data=await this.call('learning_plans.list_plans');const grid=this.el('div',undefined,'grid');if(!data.plans.length)grid.append(this.el('p','Chưa có kế hoạch trong phạm vi của bạn.'));
        for(const p of data.plans){const card=this.el('article',undefined,'card');card.append(this.el('span',this.statusLabel(p.status),'badge'),this.el('h2',p.title),this.el('p',`${p.start_date} → ${p.end_date}`),this.button('Xem kế hoạch',async()=>this.editor(await this.call('learning_plans.get_plan',{name:p.name}))));grid.append(card);}this.root.append(grid);
        const token=new URLSearchParams(location.search).get('proposal');if(token){history.replaceState(null,'',location.pathname);await this.review(token);}
    }
    statusLabel(value){return ({Draft:'Bản nháp',Active:'Đang thực hiện',Completed:'Hoàn thành',Archived:'Đã lưu trữ','Not Started':'Chưa bắt đầu','In Progress':'Đang thực hiện'})[value]||value;}
    field(form,label,type='text',value=''){const caption=this.el('label',label);const input=this.el(type==='textarea'?'textarea':'input');input.id='hub-field-'+Math.random().toString(36).slice(2);caption.htmlFor=input.id;form.append(caption);if(type!=='textarea')input.type=type;input.value=value||'';form.append(input);return input;}
    levelField(form,caption,value,placeholder='Chưa chọn'){
        form.append(this.el('label',caption));
        const select=this.el('select');
        select.setAttribute('aria-label',caption);
        select.append(new Option(placeholder,''));
        for(const row of this.options.options.level||[]) select.append(new Option(row.program_name||row.name,row.name));
        select.value=value||'';
        form.append(select);
        return select;
    }
    async editor(data=null){
        this.root.replaceChildren(this.el('h1',data?'Chi tiết kế hoạch':'Tạo kế hoạch'),this.button('← Danh sách',()=>this.plans(),'secondary'));
        const form=this.el('form',undefined,'card');form.onsubmit=e=>e.preventDefault();const title=this.field(form,'Tiêu đề','text',data?.title);const description=this.field(form,'Mục tiêu','textarea',data?.description);const current=this.levelField(form,'Cấp độ hiện tại', data ? data.current_level : this.options.current_level);
        const target=this.levelField(form,'Cấp độ mục tiêu',data?.target_level);
        const start=this.field(form,'Từ ngày','date',data?.start_date);const end=this.field(form,'Đến ngày','date',data?.end_date);
        const status=this.el('select');for(const x of ['Draft','Active','Completed','Archived'])status.append(new Option(this.statusLabel(x),x));status.value=data?.status||'Draft';form.append(this.el('label','Trạng thái'),status);const steps=this.el('div');form.append(steps);const rows=[];
        const add=(item={})=>{const box=this.el('section',undefined,'step');const t=this.field(box,'Tên bước','text',item.title);const d=this.field(box,'Nội dung','textarea',item.description);const date=this.field(box,'Ngày dự kiến','date',item.planned_date);const notes=this.field(box,'Ghi chú','textarea',item.notes);const state=this.el('select');for(const x of ['Not Started','In Progress','Completed'])state.append(new Option(this.statusLabel(x),x));state.value=item.status||'Not Started';box.append(this.el('label','Trạng thái bước'),state);
            const refs=new Set(item.resources||[]);const labels={...(item.resource_labels||{})};const list=this.el('div');const redraw=()=>{list.replaceChildren();for(const r of refs){list.append(this.el('small',(labels[r]||r)+' '));if(data?.can_edit!==false)list.append(this.button('Bỏ',()=>{refs.delete(r);redraw();}));}};redraw();box.append(list);
            if(item.unavailable_resources)box.append(this.el('p','Một số tài liệu không còn được phép truy cập.','notice'));
            const search=this.field(box,'Tìm tài liệu để gắn vào bước');const choices=this.el('div');box.append(choices,this.button('Tìm tài liệu',async()=>{const found=await this.call('resources.search_resources',{query:search.value});choices.replaceChildren();for(const r of found.resources)choices.append(this.button(r.title,()=>{refs.add(r.name);labels[r.name]=r.title;redraw();}));}));
            const entry={read:()=>({title:t.value,description:d.value,planned_date:date.value,status:state.value,notes:notes.value,resources:[...refs]}),box};rows.push(entry);box.append(this.button('Xóa bước',()=>{rows.splice(rows.indexOf(entry),1);box.remove();},'danger'));steps.append(box);};
        for(const item of data?.items||[{}])add(item);
        if(data?.can_edit!==false){form.append(this.button('Thêm bước',()=>add()),this.button('Lưu kế hoạch',async()=>{await this.call('learning_plans.save_plan',{name:data?.name||null,payload:{title:title.value,description:description.value,current_level:current.value,target_level:target.value,start_date:start.value,end_date:end.value,status:status.value,items:rows.map(r=>r.read())}},true);await this.plans();},'secondary'));if(data?.name)form.append(this.button('Xóa kế hoạch',async()=>{if(confirm('Xóa kế hoạch này?')){await this.call('learning_plans.delete_plan',{name:data.name},true);await this.plans();}},'danger'));}else{for(const el of form.querySelectorAll('input,textarea,select,button'))el.disabled=true;}
        this.root.append(form);
    }
    async proposalForm(){this.root.replaceChildren(this.el('h1','Đề xuất lộ trình bằng AI'),this.el('p','AI chỉ sử dụng dữ liệu được phép và metadata. Bạn cần xem lại trước khi lưu.','notice'));const form=this.el('div',undefined,'card');const goal=this.field(form,'Mục tiêu','textarea');
        const current=this.levelField(form,'Cấp độ hiện tại',this.options.current_level,'Chưa có thông tin ghi danh');
        current.disabled=true;
        const target=this.levelField(form,'Cấp độ mục tiêu','','Tự nhận diện từ mục tiêu');
        form.append(this.el('p','Chọn cấp độ để ưu tiên lựa chọn của bạn hoặc ghi rõ mục tiêu, ví dụ “đạt IELTS 7.5”.'));
        const start=this.field(form,'Từ ngày','date');const end=this.field(form,'Đến ngày','date');form.append(this.button('Tạo đề xuất',async()=>{const p=await this.call('learning_plans.propose_plan',{goal:goal.value,target_level:target.value,start_date:start.value,end_date:end.value},true);await this.review(p.proposal_token);},'secondary'),this.button('Quay lại',()=>this.plans()));this.root.append(form);}
    async review(token){const d=await this.call('learning_plans.review_proposal',{token});this.root.replaceChildren(this.el('h1','Xem lại đề xuất AI'),this.el('p','Đề xuất chưa được lưu. Nếu cần chỉnh sửa, chọn tạo kế hoạch thủ công.','notice'));const preview=this.el('article',undefined,'card');preview.append(this.el('h2',d.proposal.title),this.el('p',d.proposal.description||''));preview.append(this.el('p','Cấp độ hiện tại: '+(d.proposal.current_level||'Chưa xác định')),this.el('p','Cấp độ mục tiêu: '+(d.proposal.target_level||'Chưa xác định')));
        for(const s of d.proposal.items){preview.append(this.el('h2',s.title),this.el('p',s.planned_date+' · '+(s.description||'')));if(s.resources?.length)preview.append(this.el('p','Tài liệu: '+s.resources.map(r=>d.resource_labels[r]||r).join(' · ')));s.resource_labels=d.resource_labels;}preview.append(this.button('Xác nhận và lưu',async()=>{await this.call('learning_plans.save_proposal',{token},true);await this.plans();},'secondary'),this.button('Chỉnh sửa thành kế hoạch thủ công',()=>this.editor(d.proposal)),this.button('Bỏ đề xuất',()=>this.plans()));this.root.append(preview);}
}
window.LingLearningHub=LingLearningHub;
