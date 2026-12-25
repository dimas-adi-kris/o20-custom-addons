# -*- coding: utf-8 -*-
{
    'name': 'Expense Tracker',
    'version': '20.0.1.1.0',
    'category': 'Accounting/Expenses',
    'summary': 'Simple Personal Expense Tracker with AI Receipt Scanning for Personal Odoo Mobile App',
    'author': 'Personal Odoo',
    'depends': ['base', 'base_setup'],
    'data': [
        'security/ir.access.csv',
        'data/expense_category_data.xml',
        'wizard/expense_receipt_wizard_views.xml',
        'views/expense_record_views.xml',
        'views/expense_category_views.xml',
        'views/res_config_settings_views.xml',
        'views/expense_menus.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
