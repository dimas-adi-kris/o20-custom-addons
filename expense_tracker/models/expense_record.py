# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class ExpenseRecord(models.Model):
    _name = 'expense.record'
    _description = 'Expense Transaction'
    _order = 'date desc, id desc'

    name = fields.Char(string='Description', required=True, index=True)
    amount = fields.Float(string='Amount (Rp)', required=True, index=True)
    date = fields.Date(
        string='Date',
        default=fields.Date.context_today,
        required=True,
        index=True
    )
    category_id = fields.Many2one(
        'expense.category',
        string='Category',
        required=True,
        index=True
    )
    payment_method = fields.Selection([
        ('cash', 'Tunai'),
        ('qris', 'QRIS / E-Wallet'),
        ('transfer', 'Transfer Bank'),
        ('card', 'Kartu Debit/Kredit'),
    ], string='Payment Method', default='qris', required=True)
    user_id = fields.Many2one(
        'res.users',
        string='User',
        default=lambda self: self.env.user,
        required=True,
        index=True
    )
    notes = fields.Text(string='Notes')
    receipt_image = fields.Image(
        string='Foto Struk',
        max_width=1920,
        max_height=1920,
    )
    receipt_filename = fields.Char(string='Nama File Struk')
    has_receipt = fields.Boolean(
        string='Ada Struk',
        compute='_compute_has_receipt',
        store=True,
        index=True,
    )

    @api.depends('receipt_image')
    def _compute_has_receipt(self):
        for record in self:
            record.has_receipt = bool(record.receipt_image)

    @api.constrains('amount')
    def _check_amount(self):
        for record in self:
            if record.amount <= 0:
                raise ValidationError(_('Expense amount must be greater than 0.'))

    @api.model
    def parse_receipt_image(self, image_base64, filename=None):
        """RPC endpoint for mobile apps & UI: extract expense fields from a receipt photo."""
        return self.env['expense.receipt.ai.service'].parse_receipt(
            image_base64=image_base64,
            filename=filename,
        )

    @api.model
    def create_from_receipt_image(self, image_base64, filename=None, overrides=None):
        """RPC endpoint: parse a receipt photo with AI and directly create an expense.record."""
        ai_service = self.env['expense.receipt.ai.service']
        result = ai_service.parse_receipt(image_base64=image_base64, filename=filename)
        if not result.get('success'):
            return result

        data = dict(result['data'])
        if isinstance(overrides, dict):
            for key in ('name', 'amount', 'date', 'category_id', 'payment_method', 'notes'):
                if overrides.get(key) not in (None, ''):
                    data[key] = overrides[key]

        if not data.get('category_id'):
            fallback_cat = self.env['expense.category'].search([('active', '=', True)], limit=1)
            if not fallback_cat:
                return {
                    'success': False,
                    'data': data,
                    'error': _('Belum ada kategori pengeluaran yang aktif.'),
                }
            data['category_id'] = fallback_cat.id

        try:
            clean_b64, _raw, safe_name = ai_service._clean_base64_image(image_base64, filename=filename)
            record = self.create({
                'name': data['name'],
                'amount': float(data['amount']),
                'date': data['date'],
                'category_id': int(data['category_id']),
                'payment_method': data['payment_method'],
                'notes': data.get('notes') or False,
                'receipt_image': clean_b64,
                'receipt_filename': filename or safe_name,
            })
        except Exception as err:  # pylint: disable=broad-except
            return {
                'success': False,
                'data': data,
                'error': str(err),
            }

        return {
            'success': True,
            'record_id': record.id,
            'data': {
                'id': record.id,
                'name': record.name,
                'amount': record.amount,
                'date': fields.Date.to_string(record.date),
                'category_id': record.category_id.id,
                'category_name': record.category_id.name,
                'payment_method': record.payment_method,
                'notes': record.notes or '',
                'has_receipt': record.has_receipt,
            },
            'error': False,
        }

    def action_extract_from_receipt(self):
        """Re-extract expense details from the attached receipt_image on the form."""
        self.ensure_one()
        if not self.receipt_image:
            raise UserError(_('Silakan upload foto struk terlebih dahulu.'))

        result = self.parse_receipt_image(self.receipt_image, filename=self.receipt_filename)
        if not result.get('success'):
            raise UserError(result.get('error') or _('Gagal menganalisis foto struk.'))

        data = result['data']
        vals = {
            'name': data['name'],
            'amount': data['amount'],
            'date': data['date'],
            'payment_method': data['payment_method'],
            'notes': data.get('notes') or self.notes,
        }
        if data.get('category_id'):
            vals['category_id'] = data['category_id']
        self.write(vals)

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Struk Berhasil Dianalisis'),
                'message': _('Data pengeluaran telah diperbarui dari foto struk.'),
                'type': 'success',
                'sticky': False,
            },
        }
