frappe.ui.form.on("Company", {
    refresh(frm) {
        if (frm.doc.country === "India" && frm.doc.tax_id) {
            frm.add_custom_button(__("1. Authenticate GST OTP"), () => {
                frappe.call({
                    method: "gst_india_app.services.gstr2b_service.trigger_otp",
                    args: { company: frm.doc.name },
                    callback() {
                        frappe.prompt({ label: "Enter 6-Digit GST OTP (Mock: 123456)", fieldname: "otp", fieldtype: "Data", reqd: 1 }, (v) => {
                            frappe.call({
                                method: "gst_india_app.services.gstr2b_service.submit_otp",
                                args: { company: frm.doc.name, otp: v.otp },
                                callback: () => frappe.msgprint(__("GST Portal Authenticated for 30 Days!"))
                            });
                        }, __("Verify GST OTP"));
                    }
                });
            }, __("India GST"));

            frm.add_custom_button(__("2. Reconcile GSTR-2B & 3B"), () => {
                frappe.prompt({ label: "Return Period (MMYYYY)", fieldname: "ret_period", fieldtype: "Data", default: "102026", reqd: 1 }, (v) => {
                    frappe.call({
                        method: "gst_india_app.services.gstr2b_service.reconcile_gstr2b_and_3b",
                        args: { company: frm.doc.name, return_period: v.ret_period },
                        freeze: true,
                        freeze_message: __("Fetching GSTR-2B & Verifying Supplier GSTR-3B..."),
                        callback(r) {
                            console.table(r.message);
                            frappe.msgprint(__("Reconciled {0} invoices from GSTR-2B!", [r.message.length]));
                        }
                    });
                }, __("Run GSTR-2B & 3B Verification"));
            }, __("India GST"));
        }
    }
});
