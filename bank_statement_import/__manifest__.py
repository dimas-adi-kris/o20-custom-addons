{
    'name': 'Bank Statement Import',
    'version': '20.0.1.0.0',
    'category': 'Accounting',
    'summary': 'Generic bank statement import with pluggable per-bank parsers',
    'description': """
Bank Statement Import
=====================

Import bank statements in various formats (PDF, XLSX, ...). Each bank
has its own parser so that format differences between banks are isolated.

The parser to use is selected per journal (Accounting > Configuration >
Journals > a bank journal > "Bank Statement Import" tab) or chosen on the
fly in the import wizard.

Supported banks
---------------
* SeaBank: PDF statement parsing.
    """,
    'author': 'Dimas',
    'website': '',
    'license': 'LGPL-3',
    'depends': ['account'],
    'data': [
        'security/ir.access.csv',
        'views/account_journal_views.xml',
        'views/bank_statement_import_views.xml',
    ],
    'external_dependencies': {
        'python': ['pdfplumber'],
    },
    'installable': True,
    'application': False,
    'auto_install': False,
}