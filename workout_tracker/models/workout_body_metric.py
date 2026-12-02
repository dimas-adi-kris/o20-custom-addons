# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class WorkoutBodyMetric(models.Model):
    _name = 'workout.body.metric'
    _description = 'Body Metric'
    _order = 'date desc, id desc'

    user_id = fields.Many2one(
        'res.users',
        string='User',
        default=lambda self: self.env.user,
        required=True,
        index=True
    )
    date = fields.Date(
        string='Date',
        default=fields.Date.context_today,
        required=True,
        index=True
    )
    weight_kg = fields.Float(string='Weight (kg)')
    body_fat_pct = fields.Float(string='Body Fat (%)')
    waist_cm = fields.Float(string='Waist (cm)')
    chest_cm = fields.Float(string='Chest (cm)')
    arm_cm = fields.Float(string='Arm (cm)')
    thigh_cm = fields.Float(string='Thigh (cm)')
    resting_hr = fields.Integer(string='Resting Heart Rate (bpm)')
    notes = fields.Text(string='Notes')

    _user_date_uniq = models.Constraint(
        'unique (user_id, date)',
        'Only one body metric record is allowed per date per user.',
    )

    @api.constrains('user_id', 'date')
    def _check_user_date_unique(self):
        for record in self:
            count = self.search_count([
                ('user_id', '=', record.user_id.id),
                ('date', '=', record.date),
                ('id', '!=', record.id),
            ])
            if count > 0:
                raise ValidationError(_('A body metric record already exists for date %s.', record.date))
