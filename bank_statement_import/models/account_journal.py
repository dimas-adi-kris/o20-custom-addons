from odoo import fields, models

from . import _get_parsers


class AccountJournal(models.Model):
    _inherit = 'account.journal'

    bank_statement_parser = fields.Selection(
        selection='_selection_bank_statement_parser',
        string='Statement Parser',
        help='Parser used to import bank statements of this journal.',
    )

    def _selection_bank_statement_parser(self):
        parsers = _get_parsers()
        return [(code, parser.bank_name) for code, parser in sorted(parsers.items())]