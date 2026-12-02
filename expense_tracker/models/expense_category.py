# -*- coding: utf-8 -*-
from odoo import fields, models

class ExpenseCategory(models.Model):
    _name = 'expense.category'
    _description = 'Expense Category'
    _order = 'name'

    name = fields.Char(string='Category Name', required=True, index=True)
    color = fields.Integer(string='Color Index', default=0)
    icon = fields.Char(string='Icon', default='tag')
    active = fields.Boolean(string='Active', default=True)

    _name_uniq = models.Constraint(
        'unique (name)',
        'Expense category name must be unique.',
    )
