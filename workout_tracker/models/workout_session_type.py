# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class WorkoutSessionType(models.Model):
    _name = 'workout.session.type'
    _description = 'Workout Session Type'
    _order = 'sequence, name'

    name = fields.Char(string='Name', required=True, index=True)
    sequence = fields.Integer(string='Sequence', default=10)
    active = fields.Boolean(string='Active', default=True)

    _name_uniq = models.Constraint(
        'unique (name)',
        'Session type name must be unique.',
    )

    @api.constrains('name')
    def _check_name_unique(self):
        for record in self:
            if self.search_count([('name', '=ilike', record.name), ('id', '!=', record.id)]) > 0:
                raise ValidationError(_('Session type name "%s" already exists.', record.name))
