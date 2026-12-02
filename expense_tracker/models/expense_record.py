# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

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

    @api.constrains('amount')
    def _check_amount(self):
        for record in self:
            if record.amount <= 0:
                raise ValidationError(_('Expense amount must be greater than 0.'))
