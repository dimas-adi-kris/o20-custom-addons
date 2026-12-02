from odoo import fields, models


class AccountBankStatement(models.Model):
    _inherit = 'account.bank.statement'

    import_filename = fields.Char(
        string='Imported File',
        copy=False,
        help='Name of the file this statement was imported from.',
    )
    bank_account_number = fields.Char(
        string='Bank Account Number',
        copy=False,
        help='Account number read from the imported statement, if available.',
    )


class AccountBankStatementLine(models.Model):
    _inherit = 'account.bank.statement.line'

    unique_import_id = fields.Char(
        string='Unique Import ID',
        index=True,
        copy=False,
        help='Technical key used to avoid importing the same transaction twice.',
    )

    # Odoo 20 API: constraints are declared as model attributes.
    _unique_import_id_uniq = models.Constraint(
        'UNIQUE (unique_import_id)',
        'A statement line with the same import identifier already exists.',
    )
