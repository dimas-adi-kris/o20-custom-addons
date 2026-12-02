# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class WorkoutExercise(models.Model):
    _name = 'workout.exercise'
    _description = 'Workout Exercise'
    _order = 'name'

    name = fields.Char(string='Exercise Name', required=True, index=True)
    exercise_type = fields.Selection([
        ('strength', 'Strength'),
        ('bodyweight', 'Bodyweight'),
        ('cardio', 'Cardio'),
        ('mobility', 'Mobility'),
    ], string='Exercise Type', required=True, default='strength', index=True)
    primary_muscle_id = fields.Many2one(
        'workout.muscle.group',
        string='Primary Muscle Group',
        required=True,
        index=True
    )
    secondary_muscle_ids = fields.Many2many(
        'workout.muscle.group',
        'workout_exercise_muscle_group_rel',
        'exercise_id',
        'muscle_group_id',
        string='Secondary Muscle Groups'
    )
    equipment_id = fields.Many2one(
        'workout.equipment',
        string='Equipment',
        index=True
    )
    description = fields.Text(string='Technique Notes')
    image = fields.Image(string='Exercise Image', max_width=1024, max_height=1024)
    active = fields.Boolean(string='Active', default=True)

    _name_uniq = models.Constraint(
        'unique (name)',
        'Exercise name must be unique.',
    )

    @api.constrains('name')
    def _check_name_unique(self):
        for record in self:
            if self.search_count([('name', '=ilike', record.name), ('id', '!=', record.id)]) > 0:
                raise ValidationError(_('Exercise "%s" already exists.', record.name))
