# -*- coding: utf-8 -*-
from odoo import api, Command, fields, models, _
from odoo.exceptions import UserError


class WorkoutSession(models.Model):
    _name = 'workout.session'
    _description = 'Workout Session'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(
        string='Reference',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New'),
        tracking=True
    )
    user_id = fields.Many2one(
        'res.users',
        string='User',
        default=lambda self: self.env.user,
        required=True,
        index=True,
        tracking=True
    )
    date = fields.Date(
        string='Date',
        default=fields.Date.context_today,
        required=True,
        index=True,
        tracking=True
    )
    session_type_id = fields.Many2one(
        'workout.session.type',
        string='Session Type',
        index=True,
        tracking=True
    )
    start_time = fields.Datetime(string='Start Time', tracking=True)
    end_time = fields.Datetime(string='End Time', tracking=True)
    duration_minutes = fields.Integer(
        string='Duration (Minutes)',
        compute='_compute_duration_minutes',
        store=True,
        readonly=False,
        tracking=True
    )
    energy_level = fields.Selection([
        ('1', '1 - Very Low'),
        ('2', '2 - Low'),
        ('3', '3 - Moderate'),
        ('4', '4 - High'),
        ('5', '5 - Peak'),
    ], string='Energy Level', tracking=True)
    notes = fields.Html(string='Notes')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('in_progress', 'In Progress'),
        ('done', 'Done'),
    ], string='Status', default='draft', required=True, tracking=True, index=True)

    set_ids = fields.One2many(
        'workout.set',
        'session_id',
        string='Sets',
        copy=True
    )

    total_sets = fields.Integer(
        string='Total Sets',
        compute='_compute_session_aggregates',
        store=True
    )
    total_reps = fields.Integer(
        string='Total Reps',
        compute='_compute_session_aggregates',
        store=True
    )
    total_volume = fields.Float(
        string='Total Volume (kg)',
        compute='_compute_session_aggregates',
        store=True
    )
    exercise_count = fields.Integer(
        string='Exercise Count',
        compute='_compute_session_aggregates',
        store=True
    )

    @api.depends('start_time', 'end_time')
    def _compute_duration_minutes(self):
        for record in self:
            if record.start_time and record.end_time:
                diff = record.end_time - record.start_time
                minutes = int(diff.total_seconds() / 60)
                record.duration_minutes = max(0, minutes)
            elif not record.duration_minutes:
                record.duration_minutes = 0

    @api.depends('set_ids.reps', 'set_ids.volume', 'set_ids.exercise_type', 'set_ids.exercise_id')
    def _compute_session_aggregates(self):
        for session in self:
            sets = session.set_ids
            session.total_sets = len(sets)
            strength_sets = sets.filtered(lambda s: s.exercise_type in ('strength', 'bodyweight'))
            session.total_reps = sum(strength_sets.mapped('reps'))
            session.total_volume = sum(strength_sets.mapped('volume'))
            session.exercise_count = len(sets.mapped('exercise_id'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New')) == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('workout.session') or _('New')
        return super().create(vals_list)

    def action_start(self):
        self.ensure_one()
        vals = {'state': 'in_progress'}
        if not self.start_time:
            vals['start_time'] = fields.Datetime.now()
        self.write(vals)

    def action_finish(self):
        self.ensure_one()
        vals = {'state': 'done'}
        if not self.end_time:
            vals['end_time'] = fields.Datetime.now()
        self.write(vals)

    def action_reset_draft(self):
        self.ensure_one()
        self.write({'state': 'draft'})

    def action_duplicate_last_session(self):
        self.ensure_one()
        domain = [
            ('user_id', '=', self.user_id.id),
            ('id', '!=', self.id),
        ]
        if self.session_type_id:
            domain.append(('session_type_id', '=', self.session_type_id.id))

        last_session = self.search(domain, order='date desc, id desc', limit=1)
        if not last_session and self.session_type_id:
            # Fallback to any last session if no session of the same type exists
            domain = [('user_id', '=', self.user_id.id), ('id', '!=', self.id)]
            last_session = self.search(domain, order='date desc, id desc', limit=1)

        if not last_session:
            raise UserError(_('No previous session found to duplicate.'))

        new_sets_cmds = []
        for s in last_session.set_ids:
            new_sets_cmds.append(Command.create({
                'sequence': s.sequence,
                'exercise_id': s.exercise_id.id,
                'set_type': s.set_type,
                'reps': s.reps,
                'weight': s.weight,
                'rpe': s.rpe,
                'rest_seconds': s.rest_seconds,
                'distance_km': s.distance_km,
                'duration_minutes': s.duration_minutes,
                'avg_heart_rate': s.avg_heart_rate,
                'max_heart_rate': s.max_heart_rate,
                'calories': s.calories,
            }))

        if self.state == 'draft' and not self.set_ids:
            # Populate into current session directly
            self.write({
                'session_type_id': last_session.session_type_id.id if not self.session_type_id else self.session_type_id.id,
                'set_ids': new_sets_cmds,
            })
            return True

        # Otherwise create a new session
        new_session = self.create({
            'session_type_id': self.session_type_id.id or last_session.session_type_id.id,
            'date': fields.Date.context_today(self),
            'user_id': self.user_id.id,
            'set_ids': new_sets_cmds,
        })
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'workout.session',
            'view_mode': 'form',
            'res_id': new_session.id,
            'target': 'current',
        }
