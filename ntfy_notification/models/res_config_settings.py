# -*- coding: utf-8 -*-
from odoo import _, fields, models

from .ntfy_service import (
    DEFAULT_BASE_URL,
    DEFAULT_TOPIC,
    PARAM_BASE_URL,
    PARAM_DEFAULT_TOPIC,
    PARAM_ENABLED,
    PARAM_TOKEN,
)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    ntfy_enabled = fields.Boolean(
        string='Enable ntfy Notifications',
        config_parameter=PARAM_ENABLED,
        default=False,
        help='Enable sending push notifications from Odoo to the configured ntfy server.',
    )
    ntfy_base_url = fields.Char(
        string='ntfy Server URL',
        config_parameter=PARAM_BASE_URL,
        default=DEFAULT_BASE_URL,
        help='Internal or external base URL of the ntfy server (e.g. http://ntfy).',
    )
    ntfy_token = fields.Char(
        string='Access Token',
        config_parameter=PARAM_TOKEN,
        help='Bearer access token for authenticating with the ntfy server.',
    )
    ntfy_default_topic = fields.Char(
        string='Default Topic',
        config_parameter=PARAM_DEFAULT_TOPIC,
        default=DEFAULT_TOPIC,
        help='Default ntfy topic used when no explicit topic is provided.',
    )

    def action_send_test_notification(self):
        self.ensure_one()
        result = self.env['ntfy.service']._send_notification(
            title=_('Tes Notifikasi Odoo'),
            message=_('Koneksi dari Odoo ke server ntfy berhasil!'),
            topic=self.ntfy_default_topic or DEFAULT_TOPIC,
            priority=3,
            tags=['white_check_mark', 'odoo'],
            config_override={
                'base_url': self.ntfy_base_url or '',
                'token': self.ntfy_token or '',
                'default_topic': self.ntfy_default_topic or '',
            },
            ignore_disabled=True,
        )

        if result['success']:
            msg = _(
                'Notifikasi tes berhasil dikirim ke topic "%(topic)s" (HTTP %(status)s).',
                topic=self.ntfy_default_topic or DEFAULT_TOPIC,
                status=result['http_status'] or 200,
            )
            if not self.ntfy_enabled:
                msg = _(
                    '%(base_msg)s Catatan: toggle Enable ntfy Notifications masih nonaktif.',
                    base_msg=msg,
                )
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('ntfy Test Berhasil'),
                    'message': msg,
                    'type': 'success',
                    'sticky': False,
                },
            }

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('ntfy Test Gagal'),
                'message': _(
                    'Gagal mengirim notifikasi tes: %(error)s',
                    error=result['error'] or _('Unknown error'),
                ),
                'type': 'danger',
                'sticky': True,
            },
        }
