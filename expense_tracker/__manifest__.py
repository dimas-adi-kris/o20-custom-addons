# -*- coding: utf-8 -*-
{
    'name': 'Expense Tracker',
    'version': '20.0.1.0.0',
    'category': 'Accounting/Expenses',
    'summary': 'Simple Personal Expense Tracker for Personal Odoo Mobile App',
    'author': 'Personal Odoo',
    'depends': ['base'],
    'data': [
        'security/ir.access.csv',
        'data/expense_category_data.xml',
        'views/expense_record_views.xml',
        'views/expense_category_views.xml',
        'views/expense_menus.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
