# -*- coding: utf-8 -*-
from odoo import _, api, fields, models

from ..models.ntfy_log import NTFY_PRIORITY_SELECTION
from ..models.ntfy_service import DEFAULT_TOPIC, PARAM_DEFAULT_TOPIC


class NtfySendWizard(models.TransientModel):
    _name = 'ntfy.send.wizard'
    _description = 'Send Manual ntfy Notification Wizard'

    @api.model
    def _default_topic(self):
        return (
            self.env['ir.config_parameter']
            .sudo()
            .get_str(PARAM_DEFAULT_TOPIC, DEFAULT_TOPIC)
            or DEFAULT_TOPIC
        )

    topic = fields.Char(
        string='Topic',
        default=_default_topic,
        required=True,
        help='Target ntfy topic (default from Settings).',
    )
    title = fields.Char(
        string='Title',
        required=True,
        help='Notification title shown on the recipient device.',
    )
    message = fields.Text(
        string='Message',
        required=True,
        help='Notification body text.',
    )
    priority = fields.Selection(
        selection=NTFY_PRIORITY_SELECTION,
        string='Priority',
        default='3',
        required=True,
        help='Priority 4-5 displays as a heads-up notification in Android; 1-3 uses the normal channel.',
    )
    target_tab = fields.Selection(
        selection=[
            ('workout', 'Workout Tab'),
            ('expense', 'Pengeluaran (Expense) Tab'),
            ('screen', 'Screen Time Tab'),
        ],
        string='Android Deep-Link Tab',
        help='Optional shortcut to include the Android app deep-link tag automatically.',
    )
    tags = fields.Char(
        string='Tags',
        help='Comma-separated ntfy tags (e.g. workout, expense, screen, bell).',
    )
    click = fields.Char(
        string='Click URL',
        help='Optional URL or deep-link opened when tapping the notification.',
    )

    @api.onchange('target_tab')
    def _onchange_target_tab(self):
        if not self.target_tab:
            return
        existing = [
            tag.strip()
            for tag in (self.tags or '').split(',')
            if tag.strip() and tag.strip() not in ('workout', 'expense', 'screen')
        ]
        self.tags = ','.join([self.target_tab, *existing])

    def action_send(self):
        self.ensure_one()
        result = self.env['ntfy.service'].send_notification(
            title=self.title,
            message=self.message,
            topic=self.topic,
            priority=int(self.priority or 3),
            tags=self.tags or None,
            click=self.click or None,
        )

        if result['success']:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Notifikasi Terkirim'),
                    'message': _(
                        'Notifikasi berhasil dikirim ke topic "%(topic)s" (HTTP %(status)s).',
                        topic=self.topic,
                        status=result['http_status'] or 200,
                    ),
                    'type': 'success',
                    'sticky': False,
                    'next': {'type': 'ir.actions.act_window_close'},
                },
            }

        if result['status'] == 'skipped':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('ntfy Nonaktif'),
                    'message': _(
                        'Notifikasi tidak dikirim karena ntfy Notification masih nonaktif di Settings.'
                    ),
                    'type': 'warning',
                    'sticky': True,
                },
            }

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Gagal Mengirim Notifikasi'),
                'message': _(
                    'Pengiriman gagal: %(error)s',
                    error=result['error'] or _('Unknown error'),
                ),
                'type': 'danger',
                'sticky': True,
            },
        }
