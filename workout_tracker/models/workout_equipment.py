# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class WorkoutEquipment(models.Model):
    _name = 'workout.equipment'
    _description = 'Workout Equipment'
    _order = 'name'

    name = fields.Char(string='Name', required=True, index=True)
    active = fields.Boolean(string='Active', default=True)

    _name_uniq = models.Constraint(
        'unique (name)',
        'Equipment name must be unique.',
    )

    @api.constrains('name')
    def _check_name_unique(self):
        for record in self:
            if self.search_count([('name', '=ilike', record.name), ('id', '!=', record.id)]) > 0:
                raise ValidationError(_('Equipment name "%s" already exists.', record.name))
