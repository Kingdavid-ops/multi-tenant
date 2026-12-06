SYSTEM_PERMISSIONS = [
    # Branch & Company Management
    ("branch.view", "View Branches", "View assigned or company branches."),
    ("branch.manage", "Manage Branches", "Create, edit, deactivate, or reactivate branches."),
    ("employee.view", "View Employees", "View employee accounts and branch assignments."),
    ("employee.manage", "Manage Employees", "Invite, assign, suspend, or remove employees."),
    ("role.manage", "Manage Roles", "Create and edit custom company and branch roles."),

    # Product Catalog & Barcodes
    ("product.view", "View Products", "View product catalogue and barcode details."),
    ("product.create", "Create Products", "Register new products and variants."),
    ("product.edit", "Edit Products", "Update product metadata and details."),
    ("product.edit_price", "Edit Product Prices", "Change selling or purchase prices."),
    ("product.delete", "Delete Products", "Deactivate or remove products."),
    ("barcode.generate", "Generate Barcodes", "Generate internal SKU barcodes."),

    # Branch Inventory
    ("inventory.view", "View Inventory", "View branch stock levels and stock movements."),
    ("inventory.receive", "Receive Stock", "Receive incoming stock into branch inventory."),
    ("inventory.adjust", "Adjust Stock", "Perform manual stock adjustments."),

    # POS & Sales
    ("pos.sell", "Process POS Sales", "Scan items and complete POS checkout."),
    ("pos.discount", "Apply Discounts", "Apply discounts on POS transactions."),
    ("pos.refund", "Process Refunds", "Issue returns and refunds."),
    ("sale.view", "View Sales History", "View branch sales records and receipts."),
    ("receipt.reprint", "Reprint Receipts", "Reprint previously generated receipts."),

    # Reports, Audit & Branding
    ("report.view_branch", "View Branch Reports", "Access branch operational reports."),
    ("report.view_company", "View Company Reports", "Access company-wide reports and dashboards."),
    ("audit.view", "View Audit Logs", "Inspect immutable company audit trail."),
    ("branding.manage", "Manage Branding", "Update company branding and theme settings."),
]

DEFAULT_ROLE_DEFINITIONS = {
    "Branch Manager": {
        "scope": "branch",
        "permissions": [
            "branch.view",
            "employee.view",
            "employee.manage",
            "product.view",
            "product.create",
            "product.edit",
            "product.edit_price",
            "barcode.generate",
            "inventory.view",
            "inventory.receive",
            "inventory.adjust",
            "pos.sell",
            "pos.discount",
            "pos.refund",
            "sale.view",
            "receipt.reprint",
            "report.view_branch",
        ],
    },
    "Cashier": {
        "scope": "branch",
        "permissions": [
            "product.view",
            "inventory.view",
            "pos.sell",
            "sale.view",
            "receipt.reprint",
        ],
    },
    "Inventory Officer": {
        "scope": "branch",
        "permissions": [
            "product.view",
            "product.create",
            "product.edit",
            "barcode.generate",
            "inventory.view",
            "inventory.receive",
            "inventory.adjust",
        ],
    },
    "Accountant": {
        "scope": "company",
        "permissions": [
            "sale.view",
            "report.view_branch",
            "report.view_company",
        ],
    },
}
