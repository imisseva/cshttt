frappe.pages["ling-ai-chat"].on_page_load = function(wrapper) {
    const page=frappe.ui.make_app_page({parent:wrapper,title:"Trợ lý AI",single_column:true});
    const frame=document.createElement('iframe');
    frame.src='/ling-assistant'; frame.title='Trợ lý AI Ling IELTS';
    frame.style.cssText='width:100%;height:calc(100dvh - 105px);min-height:560px;border:0;display:block;border-radius:22px';
    page.main.append(frame);
};
