# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from .screen_time_app import (
    APP_CATEGORY_SELECTION,
    format_duration_ms,
)


class ScreenTimeDailyLine(models.Model):
    _name = 'screen.time.daily.line'
    _description = 'Rincian Screen Time Per Aplikasi'
    _order = 'foreground_time_ms desc, id asc'

    daily_id = fields.Many2one(
        'screen.time.daily',
        string='Ringkasan Harian',
        required=True,
        ondelete='cascade',
        index=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Pengguna',
        related='daily_id.user_id',
        store=True,
        readonly=True,
        index=True,
    )
    date = fields.Date(
        string='Tanggal',
        related='daily_id.date',
        store=True,
        readonly=True,
        index=True,
    )
    app_id = fields.Many2one(
        'screen.time.app',
        string='Aplikasi',
        required=True,
        ondelete='restrict',
        index=True,
    )
    package_name = fields.Char(
        string='Package Name',
        required=True,
        index=True,
    )
    app_name = fields.Char(
        string='Nama Aplikasi',
        required=True,
    )
    category = fields.Selection(
        selection=APP_CATEGORY_SELECTION,
        string='Kategori',
        required=True,
        default='other',
        index=True,
    )
    nature = fields.Selection(
        string='Sifat Karakter',
        related='app_id.nature',
        store=True,
        readonly=True,
        index=True,
    )
    foreground_time_ms = fields.Float(
        string='Waktu Aktif (ms)',
        digits=(16, 0),
        required=True,
        default=0.0,
    )
    foreground_minutes = fields.Float(
        string='Durasi (Menit)',
        compute='_compute_foreground_minutes',
        store=True,
        digits=(12, 2),
    )
    duration_display = fields.Char(
        string='Durasi',
        compute='_compute_duration_display',
    )
    launch_count = fields.Integer(
        string='Jumlah Dibuka',
        default=0,
    )
    last_time_used_ms = fields.Float(
        string='Terakhir Digunakan (ms)',
        digits=(16, 0),
        default=0.0,
    )

    _daily_package_uniq = models.Constraint(
        'unique (daily_id, package_name)',
        'Setiap aplikasi hanya boleh muncul satu kali per ringkasan harian.',
    )

    @api.depends('foreground_time_ms')
    def _compute_foreground_minutes(self):
        for record in self:
            ms = max(0.0, record.foreground_time_ms or 0.0)
            record.foreground_minutes = round(ms / 60000.0, 2)

    @api.depends('foreground_time_ms')
    def _compute_duration_display(self):
        for record in self:
            ms = max(0.0, record.foreground_time_ms or 0.0)
            record.duration_display = format_duration_ms(ms)

    @api.onchange('app_id')
    def _onchange_app_id(self):
        if self.app_id:
            self.package_name = self.app_id.package_name
            self.app_name = self.app_id.name
            self.category = self.app_id.category

    @api.constrains('foreground_time_ms', 'launch_count')
    def _check_non_negative(self):
        for record in self:
            if record.foreground_time_ms < 0:
                raise ValidationError(_('Waktu aktif aplikasi (ms) tidak boleh negatif.'))
            if record.launch_count < 0:
                raise ValidationError(_('Jumlah dibuka tidak boleh negatif.'))

    @api.model_create_multi
    def create(self, vals_list):
        AppModel = self.env['screen.time.app']
        prepared = []
        for vals in vals_list:
            vals_copy = dict(vals)
            if vals_copy.get('app_id') and (
                not vals_copy.get('package_name')
                or not vals_copy.get('app_name')
                or not vals_copy.get('category')
            ):
                app = AppModel.browse(vals_copy['app_id'])
                if app.exists():
                    vals_copy.setdefault('package_name', app.package_name)
                    vals_copy.setdefault('app_name', app.name)
                    vals_copy.setdefault('category', app.category)
            prepared.append(vals_copy)
        return super().create(prepared)
