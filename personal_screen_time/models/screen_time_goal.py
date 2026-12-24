# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class ScreenTimeGoal(models.Model):
    _name = 'screen.time.goal'
    _description = 'Target Screen Time & Character Development'
    _order = 'id desc'

    name = fields.Char(
        string='Target',
        compute='_compute_name',
        store=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Pengguna',
        required=True,
        default=lambda self: self.env.user,
        index=True,
        ondelete='cascade',
    )
    max_daily_minutes = fields.Integer(
        string='Maks. Screen Time Harian (Menit)',
        default=240,
        required=True,
    )
    min_productive_pct = fields.Float(
        string='Min. Produktif (%)',
        default=40.0,
        required=True,
        digits=(5, 2),
    )
    max_distraction_minutes = fields.Integer(
        string='Maks. Distraksi Harian (Menit)',
        default=90,
        required=True,
    )
    active = fields.Boolean(
        string='Aktif',
        default=True,
    )

    @api.depends('user_id', 'max_daily_minutes', 'min_productive_pct')
    def _compute_name(self):
        for record in self:
            user_name = record.user_id.name or _('Pengguna')
            record.name = f"Target {user_name} ({record.max_daily_minutes}m / {record.min_productive_pct:.0f}%)"

    @api.constrains('max_daily_minutes', 'min_productive_pct', 'max_distraction_minutes')
    def _check_goal_values(self):
        for record in self:
            if record.max_daily_minutes < 0:
                raise ValidationError(_('Maksimal screen time harian tidak boleh negatif.'))
            if record.max_distraction_minutes < 0:
                raise ValidationError(_('Maksimal waktu distraksi harian tidak boleh negatif.'))
            if not (0.0 <= record.min_productive_pct <= 100.0):
                raise ValidationError(_('Target minimum produktif (%) harus di antara 0 dan 100.'))

    def _trigger_daily_focus_recompute(self, user_ids):
        if not user_ids:
            return
        dailies = self.env['screen.time.daily'].search([('user_id', 'in', list(user_ids))])
        if dailies:
            self.env.add_to_compute(self.env['screen.time.daily']._fields['focus_score'], dailies)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._trigger_daily_focus_recompute(set(records.mapped('user_id').ids))
        return records

    def write(self, vals):
        affected_users = set(self.mapped('user_id').ids)
        res = super().write(vals)
        affected_users.update(self.mapped('user_id').ids)
        if any(k in vals for k in ('max_daily_minutes', 'min_productive_pct', 'max_distraction_minutes', 'active', 'user_id')):
            self._trigger_daily_focus_recompute(affected_users)
        return res
