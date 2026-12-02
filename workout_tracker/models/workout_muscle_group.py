# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class WorkoutMuscleGroup(models.Model):
    _name = 'workout.muscle.group'
    _description = 'Muscle Group'
    _order = 'sequence, name'

    name = fields.Char(string='Name', required=True, index=True)
    sequence = fields.Integer(string='Sequence', default=10)
    active = fields.Boolean(string='Active', default=True)

    _name_uniq = models.Constraint(
        'unique (name)',
        'Muscle group name must be unique.',
    )

    @api.constrains('name')
    def _check_name_unique(self):
        for record in self:
            if self.search_count([('name', '=ilike', record.name), ('id', '!=', record.id)]) > 0:
                raise ValidationError(_('Muscle group name "%s" already exists.', record.name))
