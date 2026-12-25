# -*- coding: utf-8 -*-
from odoo import _, fields, models
from odoo.exceptions import UserError


class ExpenseReceiptWizard(models.TransientModel):
    _name = 'expense.receipt.wizard'
    _description = 'Scan Foto Struk ke Pengeluaran'

    state = fields.Selection(
        [
            ('upload', 'Upload Foto'),
            ('review', 'Review & Simpan'),
        ],
        string='Tahap',
        default='upload',
        required=True,
    )
    receipt_image = fields.Image(
        string='Foto Struk',
        required=True,
        max_width=1920,
        max_height=1920,
    )
    receipt_filename = fields.Char(string='Nama File')

    name = fields.Char(string='Deskripsi Pengeluaran')
    amount = fields.Float(string='Nominal (Rp)')
    date = fields.Date(string='Tanggal', default=fields.Date.context_today)
    category_id = fields.Many2one('expense.category', string='Kategori')
    payment_method = fields.Selection(
        [
            ('cash', 'Tunai'),
            ('qris', 'QRIS / E-Wallet'),
            ('transfer', 'Transfer Bank'),
            ('card', 'Kartu Debit/Kredit'),
        ],
        string='Metode Pembayaran',
        default='qris',
    )
    notes = fields.Text(string='Catatan')

    def _reopen_wizard(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Scan Foto Struk (AI)'),
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def action_analyze_receipt(self):
        self.ensure_one()
        if not self.receipt_image:
            raise UserError(_('Silakan upload foto struk terlebih dahulu.'))

        result = self.env['expense.record'].parse_receipt_image(
            image_base64=self.receipt_image,
            filename=self.receipt_filename,
        )
        if not result.get('success'):
            raise UserError(result.get('error') or _('Gagal menganalisis foto struk dengan AI.'))

        data = result['data']
        self.write({
            'state': 'review',
            'name': data.get('name'),
            'amount': data.get('amount'),
            'date': data.get('date') or fields.Date.context_today(self),
            'category_id': data.get('category_id') or False,
            'payment_method': data.get('payment_method') or 'qris',
            'notes': data.get('notes') or False,
        })
        return self._reopen_wizard()

    def action_back_to_upload(self):
        self.ensure_one()
        self.state = 'upload'
        return self._reopen_wizard()

    def action_create_expense(self):
        self.ensure_one()
        if not self.name:
            raise UserError(_('Deskripsi pengeluaran wajib diisi.'))
        if not self.amount or self.amount <= 0:
            raise UserError(_('Nominal pengeluaran harus lebih besar dari 0.'))
        if not self.category_id:
            raise UserError(_('Kategori pengeluaran wajib dipilih.'))

        record = self.env['expense.record'].create({
            'name': self.name,
            'amount': self.amount,
            'date': self.date or fields.Date.context_today(self),
            'category_id': self.category_id.id,
            'payment_method': self.payment_method or 'qris',
            'notes': self.notes or False,
            'receipt_image': self.receipt_image,
            'receipt_filename': self.receipt_filename or 'receipt.jpg',
        })
        return {
            'type': 'ir.actions.act_window',
            'name': _('Transaksi Pengeluaran'),
            'res_model': 'expense.record',
            'res_id': record.id,
            'view_mode': 'form',
            'target': 'current',
        }
