(async () => {
    if (window.self !== window.top) document.body.classList.add('ling-hub-embedded');
    const root = document.getElementById('learning-hub');
    const node = (tag, text, cls) => {const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;};
    const call = async (method,args={}) => {
        const r=await fetch('/api/method/ling_ielts.ai.'+method+'?'+new URLSearchParams(args),{credentials:'same-origin'});
        const data=await r.json();if(!r.ok||data.exc)throw new Error('Không thể xem báo cáo. Quyền truy cập có thể đã thay đổi.');return data.message;
    };
    root.setAttribute('aria-live','polite');
    try {
        root.replaceChildren(node('h1','Kết quả và gợi ý học tập hằng tháng'));
        const id=new URLSearchParams(location.search).get('report');
        if(id){const report=await call('reports.get_report',{report:id});const card=node('article','', 'card');
            card.append(node('h2',report.status==='Ready'?'Báo cáo đã sẵn sàng':report.status),node('p',report.content||'Báo cáo chưa sẵn sàng.'));
            card.lastChild.style.whiteSpace='pre-wrap';const a=node('a','Xây dựng kế hoạch cá nhân','button');a.href='/learning-plans';card.append(a);root.append(card);
        }
        const data=await call('monthly.list_monthly');const grid=node('section','', 'grid');
        if(!data.reports.length)grid.append(node('p','Chưa có báo cáo tháng được gửi cho tài khoản này.'));
        for(const report of data.reports){const card=node('article','', 'card');card.append(node('h2',report.student_name||report.student),node('p',report.period_start+' → '+report.period_end));const a=node('a','Xem báo cáo','button');a.href='/monthly-progress?report='+encodeURIComponent(report.name);card.append(a);grid.append(card);}root.append(grid);
    }catch(e){const alert=node('div',e.message,'notice hub-error');alert.setAttribute('role','alert');root.append(alert);}
})();
