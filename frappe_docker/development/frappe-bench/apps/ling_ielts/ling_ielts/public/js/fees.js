frappe.ui.form.on("Fees", {
    setup(frm) {
        frm.set_query("fee_structure", () => ({
            filters: {docstatus: 1, ...(frm.doc.company ? {company: frm.doc.company} : {})}
        }));
    },
    refresh(frm) {
        if (frm.doc.docstatus === 1 && frm.doc.outstanding_amount > 0) {
            frm.add_custom_button(__("Lập phiếu thu (Student)"), () => {
                frappe.call({method: "ling_ielts.fees_payment.make_fee_payment",
                    args: {fee_name: frm.doc.name}, freeze: true,
                    callback(r) {
                        if (r.message) {
                            const docs = frappe.model.sync(r.message);
                            frappe.set_route("Form", "Payment Entry", docs[0].name);
                        }
                    }
                });
            });
        }
    }
});
