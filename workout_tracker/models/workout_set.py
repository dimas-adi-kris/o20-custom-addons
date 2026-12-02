# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class WorkoutSet(models.Model):
    _name = 'workout.set'
    _description = 'Workout Set'
    _order = 'session_date desc, session_id desc, sequence, id'

    session_id = fields.Many2one(
        'workout.session',
        string='Session',
        required=True,
        ondelete='cascade',
        index=True
    )
    sequence = fields.Integer(string='Sequence', default=10)
    exercise_id = fields.Many2one(
        'workout.exercise',
        string='Exercise',
        required=True,
        index=True
    )
    exercise_type = fields.Selection(
        related='exercise_id.exercise_type',
        string='Exercise Type',
        store=True,
        readonly=True
    )
    set_type = fields.Selection([
        ('warmup', 'Warm-up'),
        ('working', 'Working Set'),
        ('dropset', 'Drop Set'),
        ('failure', 'To Failure'),
    ], string='Set Type', default='working', required=True)

    session_date = fields.Date(
        related='session_id.date',
        string='Date',
        store=True,
        index=True
    )
    user_id = fields.Many2one(
        related='session_id.user_id',
        string='User',
        store=True,
        index=True
    )

    # Strength / Bodyweight fields
    reps = fields.Integer(string='Reps', default=0)
    weight = fields.Float(string='Weight (kg)', default=0.0)
    rpe = fields.Float(string='RPE', default=0.0, help='Rate of Perceived Exertion (1.0 - 10.0)')
    rest_seconds = fields.Integer(string='Rest (s)', default=0)

    # Cardio fields
    distance_km = fields.Float(string='Distance (km)', default=0.0)
    duration_minutes = fields.Float(string='Duration (min)', default=0.0)
    avg_heart_rate = fields.Integer(string='Avg HR (bpm)', default=0)
    max_heart_rate = fields.Integer(string='Max HR (bpm)', default=0)
    calories = fields.Integer(string='Calories (kcal)', default=0)
    pace_min_per_km = fields.Float(
        string='Pace (min/km)',
        compute='_compute_pace',
        store=True
    )

    # Computed stored metrics
    volume = fields.Float(
        string='Volume (kg)',
        compute='_compute_metrics',
        store=True
    )
    estimated_1rm = fields.Float(
        string='Estimated 1RM (kg)',
        compute='_compute_metrics',
        store=True
    )
    is_pr = fields.Boolean(
        string='PR',
        compute='_compute_is_pr',
        store=True,
        index=True
    )

    @api.constrains('reps', 'weight', 'rpe')
    def _check_set_values(self):
        for record in self:
            if record.reps < 0:
                raise ValidationError(_('Reps must be greater than or equal to 0.'))
            if record.weight < 0:
                raise ValidationError(_('Weight must be greater than or equal to 0.'))
            if record.rpe and not (1.0 <= record.rpe <= 10.0):
                raise ValidationError(_('RPE must be between 1.0 and 10.0.'))

    @api.depends('distance_km', 'duration_minutes')
    def _compute_pace(self):
        for record in self:
            if record.distance_km > 0 and record.duration_minutes > 0:
                record.pace_min_per_km = round(record.duration_minutes / record.distance_km, 2)
            else:
                record.pace_min_per_km = 0.0

    @api.depends('reps', 'weight', 'exercise_type')
    def _compute_metrics(self):
        for record in self:
            # Volume
            if record.exercise_type in ('strength', 'bodyweight') and record.reps > 0 and record.weight > 0:
                record.volume = round(record.reps * record.weight, 2)
            else:
                record.volume = 0.0

            # Estimated 1RM (Epley formula: weight * (1 + reps / 30))
            # Only for reps between 1 and 12 and weight > 0
            if record.exercise_type in ('strength', 'bodyweight') and 1 <= record.reps <= 12 and record.weight > 0:
                record.estimated_1rm = round(record.weight * (1.0 + record.reps / 30.0), 2)
            else:
                record.estimated_1rm = 0.0

    @api.onchange('exercise_id')
    def _onchange_exercise_id(self):
        if not self.exercise_id:
            return
        user = self.session_id.user_id or self.env.user
        last_set = self.search([
            ('exercise_id', '=', self.exercise_id.id),
            ('user_id', '=', user.id),
        ], order='session_date desc, session_id desc, sequence desc, id desc', limit=1)
        if last_set:
            self.weight = last_set.weight
            self.reps = last_set.reps

    @api.depends('exercise_id', 'estimated_1rm', 'session_id.date', 'session_id.user_id')
    def _compute_is_pr(self):
        # Default all records in self to False
        for record in self:
            record.is_pr = False

        pairs = {
            (record.exercise_id.id, (record.session_id.user_id.id or self.env.user.id))
            for record in self
            if record.exercise_id
        }
        for ex_id, user_id in pairs:
            self._evaluate_prs_for_pair(ex_id, user_id, in_compute_records=self)

    def _evaluate_prs_for_pair(self, exercise_id, user_id, in_compute_records=None):
        """Evaluate and assign is_pr for all sets of an exercise and user chronologically."""
        if not exercise_id or not user_id:
            return

        all_sets = self.search([
            ('exercise_id', '=', exercise_id),
            ('user_id', '=', user_id),
        ], order='session_date asc, session_id asc, sequence asc, id asc')

        running_max = 0.0
        for s in all_sets:
            is_pr_val = bool(s.estimated_1rm > 0 and s.estimated_1rm > running_max)
            if in_compute_records and s in in_compute_records:
                s.is_pr = is_pr_val
            elif s.is_pr != is_pr_val:
                s.is_pr = is_pr_val

            if s.estimated_1rm > running_max:
                running_max = s.estimated_1rm

    @api.model
    def _recompute_prs_for_pairs(self, pairs):
        for ex_id, user_id in pairs:
            self._evaluate_prs_for_pair(ex_id, user_id)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        pairs = {
            (r.exercise_id.id, r.user_id.id)
            for r in records
            if r.exercise_id and r.user_id
        }
        if pairs:
            self._recompute_prs_for_pairs(pairs)
        return records

    def write(self, vals):
        watch_fields = {'exercise_id', 'weight', 'reps', 'session_id', 'sequence'}
        if watch_fields.intersection(vals.keys()):
            old_pairs = {
                (r.exercise_id.id, r.user_id.id)
                for r in self
                if r.exercise_id and r.user_id
            }
            res = super().write(vals)
            new_pairs = {
                (r.exercise_id.id, r.user_id.id)
                for r in self
                if r.exercise_id and r.user_id
            }
            self._recompute_prs_for_pairs(old_pairs | new_pairs)
            return res
        return super().write(vals)

    def unlink(self):
        pairs = {
            (r.exercise_id.id, r.user_id.id)
            for r in self
            if r.exercise_id and r.user_id
        }
        res = super().unlink()
        if pairs:
            self._recompute_prs_for_pairs(pairs)
        return res
