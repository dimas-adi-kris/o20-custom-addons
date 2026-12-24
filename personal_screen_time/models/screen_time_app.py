# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

APP_CATEGORY_SELECTION = [
    ('productivity', 'Produktif'),
    ('social', 'Sosial'),
    ('video', 'Video & Hiburan'),
    ('game', 'Game'),
    ('audio', 'Musik & Audio'),
    ('news', 'Berita & Bacaan'),
    ('maps', 'Peta & Travel'),
    ('image', 'Foto & Desain'),
    ('other', 'Lainnya'),
]

VALID_APP_CATEGORIES = frozenset(key for key, _label in APP_CATEGORY_SELECTION)

APP_NATURE_SELECTION = [
    ('productive', 'Produktif'),
    ('neutral', 'Netral'),
    ('distraction', 'Distraksi'),
]

CATEGORY_DEFAULT_NATURE = {
    'productivity': 'productive',
    'social': 'distraction',
    'video': 'distraction',
    'game': 'distraction',
    'audio': 'neutral',
    'news': 'neutral',
    'maps': 'neutral',
    'image': 'neutral',
    'other': 'neutral',
}


def format_duration_ms(duration_ms):
    """Format milliseconds into a concise Indonesian human-readable duration (e.g. '3j 45m')."""
    total_seconds = max(0, int((duration_ms or 0.0) // 1000))
    total_minutes = total_seconds // 60
    hours = total_minutes // 60
    minutes = total_minutes % 60
    if hours > 0 and minutes > 0:
        return f"{hours}j {minutes}m"
    if hours > 0:
        return f"{hours}j"
    if minutes > 0:
        return f"{minutes}m"
    if total_seconds > 0:
        return f"{total_seconds}d"
    return "0m"


class ScreenTimeApp(models.Model):
    _name = 'screen.time.app'
    _description = 'Master Aplikasi Screen Time'
    _order = 'name asc, package_name asc'

    package_name = fields.Char(
        string='Package Name',
        required=True,
        index=True,
        copy=False,
    )
    name = fields.Char(
        string='Nama Aplikasi',
        required=True,
        index=True,
    )
    category = fields.Selection(
        selection=APP_CATEGORY_SELECTION,
        string='Kategori',
        required=True,
        default='other',
        index=True,
    )
    nature = fields.Selection(
        selection=APP_NATURE_SELECTION,
        string='Sifat Karakter',
        required=True,
        default='neutral',
        index=True,
        help="Klasifikasi untuk evaluasi character development. Dapat diubah manual tanpa tertimpa saat sync.",
    )
    daily_limit_minutes = fields.Integer(
        string='Batas Harian (Menit)',
        default=0,
        help="Opsional batas penggunaan harian dalam menit (0 = tanpa batas).",
    )
    active = fields.Boolean(
        string='Aktif',
        default=True,
    )

    _package_name_uniq = models.Constraint(
        'unique (package_name)',
        'Package name aplikasi harus unik.',
    )

    @api.model
    def _default_nature_for_category(self, category):
        return CATEGORY_DEFAULT_NATURE.get(category or 'other', 'neutral')

    @api.onchange('category')
    def _onchange_category(self):
        if not self.id and self.category:
            self.nature = self._default_nature_for_category(self.category)

    @api.constrains('daily_limit_minutes')
    def _check_daily_limit_minutes(self):
        for record in self:
            if record.daily_limit_minutes < 0:
                raise ValidationError(_('Batas harian (menit) tidak boleh negatif.'))

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for vals in vals_list:
            vals_copy = dict(vals)
            category = vals_copy.get('category') or 'other'
            if category not in VALID_APP_CATEGORIES:
                category = 'other'
                vals_copy['category'] = category
            if not vals_copy.get('nature'):
                vals_copy['nature'] = self._default_nature_for_category(category)
            prepared.append(vals_copy)
        return super().create(prepared)
