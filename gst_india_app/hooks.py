app_name = "gst_india_app"
app_title = "Gst India App"
app_publisher = "rcmurli"
app_description = "App deals with Gst in India"
app_email = "rcm0003@gmail.com"
app_license = "MIT"

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/gst_india_app/css/gst_india_app.css"
# app_include_js = "/assets/gst_india_app/js/gst_india_app.js"

# include js, css files in header of web template
# web_include_css = "/assets/gst_india_app/css/gst_india_app.css"
# web_include_js = "/assets/gst_india_app/js/gst_india_app.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "gst_india_app/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "gst_india_app.utils.jinja_methods",
# 	"filters": "gst_india_app.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "gst_india_app.install.before_install"
# after_install = "gst_india_app.install.after_install"
doctype_js = {"Company": "public/js/company.js"}

doc_events = {
    "Address": {
        "validate": "gst_india_app.services.taxpayer_service.validate_address_gstin",
    },
    "Supplier": {
        "validate": "gst_india_app.services.taxpayer_service.validate_supplier_gstin",
    },
    "Purchase Order": {
        "before_insert": "gst_india_app.services.cross_domain_itc.propagate_order_parent_and_child_id",
    },
    "Sales Order": {
        "before_insert": "gst_india_app.services.cross_domain_itc.propagate_order_parent_and_child_id",
    },
    "Purchase Receipt": {
        "before_insert": "gst_india_app.services.cross_domain_itc.propagate_order_parent_and_child_id",
        "on_submit": "gst_india_app.services.cross_domain_itc.on_handover_submit",
    },
    "Purchase Invoice": {
        "before_insert": "gst_india_app.services.cross_domain_itc.propagate_order_parent_and_child_id",
        "before_submit": "gst_india_app.services.taxpayer_service.verify_purchase_invoice_supplier",
        "on_submit": "gst_india_app.services.cross_domain_itc.tag_transit_gl_on_submit",
        "on_cancel": "gst_india_app.services.cross_domain_itc.on_purchase_invoice_cancel",
    },
}
