# -*- coding: utf-8 -*-
import logging
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from .screen_time_app import (
    APP_CATEGORY_SELECTION,
    VALID_APP_CATEGORIES,
    format_duration_ms,
)

_logger = logging.getLogger(__name__)

DEFAULT_MAX_DAILY_MINUTES = 240
DEFAULT_MIN_PRODUCTIVE_PCT = 40.0
DEFAULT_MAX_DISTRACTION_MINUTES = 90


def _coerce_ms(value):
    try:
        return max(0.0, float(value or 0.0))
    except (TypeError, ValueError):
        return 0.0


def _coerce_int(value):
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


class ScreenTimeDaily(models.Model):
    _name = 'screen.time.daily'
    _description = 'Ringkasan Screen Time Harian'
    _order = 'date desc, device_id asc, id desc'

    name = fields.Char(
        string='Referensi',
        compute='_compute_name',
        store=True,
        index=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Pengguna',
        required=True,
        default=lambda self: self.env.user,
        index=True,
        ondelete='cascade',
    )
    device_id = fields.Integer(
        string='ID Perangkat',
        required=True,
        default=0,
        index=True,
        help="ID perangkat dari auth_gateway (0 jika tidak terhubung ke perangkat tertentu).",
    )
    device_name = fields.Char(
        string='Perangkat',
        compute='_compute_device_name',
    )
    date = fields.Date(
        string='Tanggal',
        required=True,
        default=fields.Date.context_today,
        index=True,
    )
    total_screen_time_ms = fields.Float(
        string='Total Screen Time (ms)',
        digits=(16, 0),
        compute='_compute_total_screen_time_ms',
        store=True,
        readonly=False,
        default=0.0,
    )
    total_minutes = fields.Float(
        string='Total Menit',
        compute='_compute_duration_metrics',
        store=True,
        digits=(12, 2),
    )
    total_hours = fields.Float(
        string='Total Jam',
        compute='_compute_duration_metrics',
        store=True,
        digits=(12, 2),
    )
    total_duration_display = fields.Char(
        string='Total Durasi',
        compute='_compute_total_duration_display',
    )
    unlock_count = fields.Integer(
        string='Jumlah Buka Kunci',
        default=0,
    )
    app_count = fields.Integer(
        string='Jumlah Aplikasi',
        default=0,
    )
    captured_until_ms = fields.Float(
        string='Captured Until (ms)',
        digits=(16, 0),
        default=0.0,
    )
    is_complete = fields.Boolean(
        string='Hari Selesai',
        default=False,
    )
    sync_state = fields.Selection(
        selection=[
            ('in_progress', 'Berjalan'),
            ('complete', 'Selesai'),
        ],
        string='Status Hari',
        compute='_compute_sync_state',
    )
    android_updated_at_ms = fields.Float(
        string='Android Updated At (ms)',
        digits=(16, 0),
        default=0.0,
    )

    productive_ms = fields.Float(
        string='Waktu Produktif (ms)',
        digits=(16, 0),
        compute='_compute_character_metrics',
        store=True,
    )
    neutral_ms = fields.Float(
        string='Waktu Netral (ms)',
        digits=(16, 0),
        compute='_compute_character_metrics',
        store=True,
    )
    distraction_ms = fields.Float(
        string='Waktu Distraksi (ms)',
        digits=(16, 0),
        compute='_compute_character_metrics',
        store=True,
    )
    productive_minutes = fields.Float(
        string='Produktif (Menit)',
        compute='_compute_character_metrics',
        store=True,
        digits=(12, 2),
    )
    neutral_minutes = fields.Float(
        string='Netral (Menit)',
        compute='_compute_character_metrics',
        store=True,
        digits=(12, 2),
    )
    distraction_minutes = fields.Float(
        string='Distraksi (Menit)',
        compute='_compute_character_metrics',
        store=True,
        digits=(12, 2),
    )
    productive_duration_display = fields.Char(
        string='Durasi Produktif',
        compute='_compute_character_duration_display',
    )
    neutral_duration_display = fields.Char(
        string='Durasi Netral',
        compute='_compute_character_duration_display',
    )
    distraction_duration_display = fields.Char(
        string='Durasi Distraksi',
        compute='_compute_character_duration_display',
    )
    productive_pct = fields.Float(
        string='Produktif (%)',
        compute='_compute_character_metrics',
        store=True,
        digits=(5, 2),
    )
    focus_score = fields.Float(
        string='Focus Score',
        compute='_compute_character_metrics',
        store=True,
        digits=(5, 2),
        help="Skor character development (0–100) berdasarkan rasio produktif, kendali distraksi, dan kepatuhan batas harian.",
    )

    line_ids = fields.One2many(
        'screen.time.daily.line',
        'daily_id',
        string='Penggunaan Per Aplikasi',
    )

    _user_device_date_uniq = models.Constraint(
        'unique (user_id, device_id, date)',
        'Hanya boleh ada satu ringkasan screen time per pengguna, perangkat, dan tanggal.',
    )

    def _resolve_device_labels(self):
        """Safely resolve auth.gateway.device names without crashing if auth_gateway is absent or device_id is 0."""
        labels = {}
        device_ids = {rec.device_id for rec in self if rec.device_id and rec.device_id > 0}
        if device_ids and 'auth.gateway.device' in self.env:
            devices = self.env['auth.gateway.device'].sudo().browse(list(device_ids)).exists()
            for dev in devices:
                labels[dev.id] = dev.name
        return labels

    @api.depends('date', 'device_id')
    def _compute_name(self):
        labels = self._resolve_device_labels()
        for record in self:
            date_str = fields.Date.to_string(record.date) if record.date else _('Baru')
            if record.device_id and record.device_id > 0:
                dev_label = labels.get(record.device_id) or f"Device #{record.device_id}"
                record.name = f"ST/{date_str} - {dev_label}"
            else:
                record.name = f"ST/{date_str}"

    @api.depends('device_id')
    def _compute_device_name(self):
        labels = self._resolve_device_labels()
        for record in self:
            if record.device_id and record.device_id > 0:
                record.device_name = labels.get(record.device_id) or f"Device #{record.device_id}"
            else:
                record.device_name = _('Default Device')

    @api.depends('is_complete')
    def _compute_sync_state(self):
        for record in self:
            record.sync_state = 'complete' if record.is_complete else 'in_progress'

    @api.depends('line_ids.foreground_time_ms')
    def _compute_total_screen_time_ms(self):
        for record in self:
            if record.line_ids:
                record.total_screen_time_ms = sum(record.line_ids.mapped('foreground_time_ms'))

    @api.depends('total_screen_time_ms')
    def _compute_duration_metrics(self):
        for record in self:
            ms = max(0.0, record.total_screen_time_ms or 0.0)
            record.total_minutes = round(ms / 60000.0, 2)
            record.total_hours = round(ms / 3600000.0, 2)

    @api.depends('total_screen_time_ms')
    def _compute_total_duration_display(self):
        for record in self:
            ms = max(0.0, record.total_screen_time_ms or 0.0)
            record.total_duration_display = format_duration_ms(ms)

    @api.depends('productive_ms', 'neutral_ms', 'distraction_ms')
    def _compute_character_duration_display(self):
        for record in self:
            record.productive_duration_display = format_duration_ms(record.productive_ms)
            record.neutral_duration_display = format_duration_ms(record.neutral_ms)
            record.distraction_duration_display = format_duration_ms(record.distraction_ms)

    @api.depends(
        'total_screen_time_ms',
        'user_id',
        'line_ids.foreground_time_ms',
        'line_ids.nature',
        'line_ids.app_id.nature',
    )
    def _compute_character_metrics(self):
        user_ids = list({rec.user_id.id for rec in self if rec.user_id})
        goals_by_user = {}
        if user_ids:
            goals = self.env['screen.time.goal'].sudo().search(
                [('user_id', 'in', user_ids), ('active', '=', True)],
                order='id desc',
            )
            for goal in goals:
                if goal.user_id.id not in goals_by_user:
                    goals_by_user[goal.user_id.id] = goal

        for record in self:
            prod_ms = 0.0
            neut_ms = 0.0
            dist_ms = 0.0
            for line in record.line_ids:
                fg = max(0.0, line.foreground_time_ms or 0.0)
                nature = line.nature or line.app_id.nature or 'neutral'
                if nature == 'productive':
                    prod_ms += fg
                elif nature == 'distraction':
                    dist_ms += fg
                else:
                    neut_ms += fg

            record.productive_ms = prod_ms
            record.neutral_ms = neut_ms
            record.distraction_ms = dist_ms
            record.productive_minutes = round(prod_ms / 60000.0, 2)
            record.neutral_minutes = round(neut_ms / 60000.0, 2)
            record.distraction_minutes = round(dist_ms / 60000.0, 2)

            total_ms = record.total_screen_time_ms or (prod_ms + neut_ms + dist_ms)
            if total_ms <= 0.0:
                record.productive_pct = 0.0
                record.focus_score = 0.0
                continue

            productive_pct = min(100.0, round((prod_ms / total_ms) * 100.0, 2))
            record.productive_pct = productive_pct

            goal = goals_by_user.get(record.user_id.id)
            max_daily_min = goal.max_daily_minutes if goal else DEFAULT_MAX_DAILY_MINUTES
            min_prod_pct = goal.min_productive_pct if goal else DEFAULT_MIN_PRODUCTIVE_PCT
            max_dist_min = goal.max_distraction_minutes if goal else DEFAULT_MAX_DISTRACTION_MINUTES

            # 1. Productivity ratio score (0-40 points)
            if min_prod_pct > 0:
                prod_score = min(40.0, (productive_pct / min_prod_pct) * 40.0)
            else:
                prod_score = 40.0

            # 2. Distraction control score (0-35 points)
            dist_min = dist_ms / 60000.0
            if max_dist_min > 0:
                if dist_min <= max_dist_min:
                    dist_score = 35.0 * (1.0 - 0.5 * (dist_min / max_dist_min))
                else:
                    over_ratio = (dist_min - max_dist_min) / max_dist_min
                    dist_score = max(0.0, 17.5 * (1.0 - over_ratio))
            else:
                dist_score = 35.0 if dist_min == 0.0 else 0.0

            # 3. Total daily screen time limit score (0-25 points)
            total_min = total_ms / 60000.0
            if max_daily_min > 0:
                if total_min <= max_daily_min:
                    limit_score = 25.0
                else:
                    over_ratio = (total_min - max_daily_min) / max_daily_min
                    limit_score = max(0.0, 25.0 * (1.0 - over_ratio))
            else:
                limit_score = 25.0

            record.focus_score = round(min(100.0, max(0.0, prod_score + dist_score + limit_score)), 2)

    @api.constrains('device_id', 'total_screen_time_ms', 'unlock_count', 'app_count')
    def _check_non_negative_values(self):
        for record in self:
            if record.device_id < 0:
                raise ValidationError(_('ID perangkat tidak boleh negatif.'))
            if record.total_screen_time_ms < 0:
                raise ValidationError(_('Total screen time (ms) tidak boleh negatif.'))
            if record.unlock_count < 0:
                raise ValidationError(_('Jumlah buka kunci tidak boleh negatif.'))
            if record.app_count < 0:
                raise ValidationError(_('Jumlah aplikasi tidak boleh negatif.'))

    @api.model
    def sync_daily_batch(self, days_payload, device_id=0):
        """Idempotently sync daily screen time payloads from Android via JSON-RPC execute_kw.

        Applies a monotonic merge guard so re-syncing older or partial data never
        decreases stored screen time, launch counts, unlock counts, or completion flags,
        and never overwrites manual `nature` overrides on `screen.time.app`.
        """
        if not days_payload:
            return {
                'synced_dates': [],
                'created_count': 0,
                'updated_count': 0,
            }

        if isinstance(days_payload, dict):
            days_payload = [days_payload]

        user_id = self.env.user.id
        safe_device_id = _coerce_int(device_id)

        AppModel = self.env['screen.time.app']
        LineModel = self.env['screen.time.daily.line']

        # Pre-load all referenced apps (including archived ones) to avoid unique constraint collisions
        all_packages = set()
        for day in days_payload:
            if not isinstance(day, dict):
                continue
            for app_entry in (day.get('apps') or []):
                if isinstance(app_entry, dict):
                    pkg = str(app_entry.get('package_name') or '').strip()
                    if pkg:
                        all_packages.add(pkg)

        apps_by_pkg = {}
        if all_packages:
            existing_apps = AppModel.with_context(active_test=False).search(
                [('package_name', 'in', list(all_packages))]
            )
            apps_by_pkg = {app.package_name: app for app in existing_apps}

        synced_dates = []
        synced_dates_set = set()
        created_dates = set()
        updated_dates = set()

        for day in days_payload:
            if not isinstance(day, dict):
                continue

            raw_date = day.get('date')
            if not raw_date:
                continue
            try:
                parsed_date = fields.Date.to_date(raw_date)
            except (ValueError, TypeError):
                _logger.warning("personal_screen_time: Skipping invalid date '%s' in sync_daily_batch", raw_date)
                continue
            if not parsed_date:
                continue

            date_str = fields.Date.to_string(parsed_date)
            in_total_ms = _coerce_ms(day.get('total_screen_time_ms'))
            in_unlock = _coerce_int(day.get('unlock_count'))
            in_app_count = _coerce_int(day.get('app_count'))
            in_captured_until = _coerce_ms(day.get('captured_until_ms'))
            in_is_complete = bool(day.get('is_complete', False))
            in_updated_at = _coerce_ms(day.get('updated_at_ms') or day.get('android_updated_at_ms'))

            daily = self.search([
                ('user_id', '=', user_id),
                ('device_id', '=', safe_device_id),
                ('date', '=', parsed_date),
            ], limit=1)

            if not daily:
                daily = self.create({
                    'user_id': user_id,
                    'device_id': safe_device_id,
                    'date': parsed_date,
                    'total_screen_time_ms': in_total_ms,
                    'unlock_count': in_unlock,
                    'app_count': in_app_count,
                    'captured_until_ms': in_captured_until,
                    'is_complete': in_is_complete,
                    'android_updated_at_ms': in_updated_at,
                })
                created_dates.add(date_str)
            else:
                if date_str not in created_dates:
                    updated_dates.add(date_str)

            existing_lines = {line.package_name: line for line in daily.line_ids}

            for app_entry in (day.get('apps') or []):
                if not isinstance(app_entry, dict):
                    continue
                pkg = str(app_entry.get('package_name') or '').strip()
                if not pkg:
                    continue

                app_name = str(app_entry.get('app_name') or '').strip() or pkg
                raw_cat = str(app_entry.get('category') or 'other').strip()
                category = raw_cat if raw_cat in VALID_APP_CATEGORIES else 'other'
                in_fg_ms = _coerce_ms(app_entry.get('foreground_time_ms'))
                in_launch = _coerce_int(app_entry.get('launch_count'))
                in_last_used = _coerce_ms(app_entry.get('last_time_used_ms'))

                # Upsert screen.time.app WITHOUT overwriting user-customized `nature`
                app_rec = apps_by_pkg.get(pkg)
                if not app_rec:
                    app_rec = AppModel.create({
                        'package_name': pkg,
                        'name': app_name,
                        'category': category,
                        'nature': AppModel._default_nature_for_category(category),
                    })
                    apps_by_pkg[pkg] = app_rec
                else:
                    app_updates = {}
                    if app_name and app_rec.name != app_name:
                        app_updates['name'] = app_name
                    if category != 'other' and app_rec.category == 'other':
                        app_updates['category'] = category
                    if app_updates:
                        app_rec.write(app_updates)

                # Monotonic upsert on screen.time.daily.line
                line = existing_lines.get(pkg)
                if line:
                    line.write({
                        'app_id': app_rec.id,
                        'app_name': app_name,
                        'category': category,
                        'foreground_time_ms': max(line.foreground_time_ms, in_fg_ms),
                        'launch_count': max(line.launch_count, in_launch),
                        'last_time_used_ms': max(line.last_time_used_ms, in_last_used),
                    })
                else:
                    new_line = LineModel.create({
                        'daily_id': daily.id,
                        'app_id': app_rec.id,
                        'package_name': pkg,
                        'app_name': app_name,
                        'category': category,
                        'foreground_time_ms': in_fg_ms,
                        'launch_count': in_launch,
                        'last_time_used_ms': in_last_used,
                    })
                    existing_lines[pkg] = new_line

            # Recompute daily totals monotonically from all stored lines
            if existing_lines:
                lines_total_ms = sum(line.foreground_time_ms for line in existing_lines.values())
            else:
                lines_total_ms = max(daily.total_screen_time_ms, in_total_ms)

            daily.write({
                'total_screen_time_ms': lines_total_ms,
                'unlock_count': max(daily.unlock_count, in_unlock),
                'app_count': max(len(existing_lines), daily.app_count, in_app_count),
                'captured_until_ms': max(daily.captured_until_ms, in_captured_until),
                'is_complete': bool(daily.is_complete or in_is_complete),
                'android_updated_at_ms': max(daily.android_updated_at_ms, in_updated_at),
            })

            if date_str not in synced_dates_set:
                synced_dates.append(date_str)
                synced_dates_set.add(date_str)

        return {
            'synced_dates': synced_dates,
            'created_count': len(created_dates),
            'updated_count': len(updated_dates),
        }
