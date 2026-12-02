import base64
import logging

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from . import _get_parsers

_logger = logging.getLogger(__name__)


class BankStatementImportWizard(models.TransientModel):
    _name = 'bank.statement.import.wizard'
    _description = 'Import Bank Statement'

    journal_id = fields.Many2one(
        'account.journal',
        string='Journal',
        domain="[('type', '=', 'bank')]",
        required=True,
    )
    parser = fields.Selection(
        selection='_selection_parser',
        string='Parser',
        help='Parser used for this import. Defaults to the journal setting.',
    )
    statement_file = fields.Binary(
        string='Statement File',
        required=True,
        attachment=False,
    )
    statement_filename = fields.Char(string='File Name')

    @api.model
    def _selection_parser(self):
        parsers = _get_parsers()
        return [(code, parser.bank_name) for code, parser in sorted(parsers.items())]

    @api.onchange('journal_id')
    def _onchange_journal_id(self):
        parser = self.journal_id.bank_statement_parser
        self.parser = parser or False

    def _get_parser_class(self):
        code = self.parser
        if not code and self.journal_id.bank_statement_parser:
            code = self.journal_id.bank_statement_parser
        if not code:
            raise UserError(_(
                'No parser selected. Set a parser on the journal or choose one here.'
            ))
        parsers = _get_parsers()
        if code not in parsers:
            raise UserError(_('Unknown parser: %s') % code)
        return parsers[code]

    def _create_attachment(self):
        if not self.statement_file:
            raise UserError(_('Please select a file to import.'))
        filename = (
            self.statement_filename
            or getattr(self.statement_file, 'filename', '')
            or 'statement.pdf'
        )
        # Odoo 20: binary fields hold a BinaryValue; `.content` gives the bytes.
        data = self.statement_file.content if hasattr(self.statement_file, 'content') \
            else base64.b64decode(self.statement_file)
        attachment = self.env['ir.attachment'].create({
            'name': filename,
            'raw': data,
            'mimetype': 'application/pdf',
        })
        return attachment

    def import_statement(self):
        self.ensure_one()
        parser_cls = self._get_parser_class()
        attachment = self._create_attachment()

        parser = parser_cls()
        try:
            data = parser.parse(attachment)
        except UserError:
            # Parser validation errors (e.g. running balance mismatch) are
            # already user-facing: let them bubble up unchanged.
            raise
        except Exception as exc:
            raise UserError(_(
                'Could not parse the statement with the %s parser.\n%s'
            ) % (parser_cls.bank_name, exc)) from exc

        journal = self.journal_id
        statement = self._create_statement(journal, data, attachment)
        attachment.write({
            'res_model': 'account.bank.statement',
            'res_id': statement.id,
        })

        return {
            'type': 'ir.actions.act_window',
            'res_model': 'account.bank.statement',
            'res_id': statement.id,
            'view_mode': 'form',
            'view_type': 'form',
        }

    # ------------------------------------------------------------------
    def _create_statement(self, journal, data, attachment):
        """Create the statement with its lines (and dedup against existing lines)."""
        vals = {
            'journal_id': journal.id,
            'name': data.get('name') or 'Statement',
            'date': data.get('date'),
            'reference': attachment.name,
            'import_filename': attachment.name,
        }
        if data.get('balance_start') is not None:
            vals['balance_start'] = data['balance_start']
        if data.get('balance_end') is not None:
            vals['balance_end_real'] = data['balance_end']
        if data.get('account_number'):
            vals['bank_account_number'] = data['account_number']

        # Dedup: find existing lines with the same unique_import_id.
        new_lines = []
        skipped = 0
        ids = [line.get('unique_import_id') for line in data['lines'] if line.get('unique_import_id')]
        existing = set()
        if ids:
            existing = set(self.env['account.bank.statement.line'].search(
                [('unique_import_id', 'in', ids)]
            ).mapped('unique_import_id'))

        for line in data['lines']:
            # NOTE: never name this local 'uid'. Odoo's translation machinery
            # (_get_uid in odoo/tools/translate.py) inspects frame locals for a
            # variable called 'uid' to resolve the record owner when _() is
            # evaluated; a string there makes it browse res.users with garbage
            # ids and logs a bad query.
            import_id = line.get('unique_import_id')
            if import_id and import_id in existing:
                skipped += 1
                continue
            line_vals = {
                'date': line['date'],
                'payment_ref': line.get('payment_ref') or '/',
                'partner_name': line.get('partner_name'),
                'amount': line.get('amount', 0.0),
                'transaction_type': line.get('transaction_type'),
                'unique_import_id': import_id,
            }
            new_lines.append((0, 0, line_vals))

        if not new_lines:
            raise UserError(_(
                'All %s transaction(s) from this file have already been imported.'
            ) % len(data['lines']))

        if skipped:
            _logger.info('Skipped %s already-imported line(s) for %s', skipped, journal.display_name)

        vals['line_ids'] = new_lines
        return self.env['account.bank.statement'].create(vals)