# -*- coding: utf-8 -*-
from odoo import _, fields, models

from .expense_receipt_ai_service import (
    DEFAULT_AI_BRIDGE_URL,
    DEFAULT_AI_CLI_PATH,
    DEFAULT_AI_MODE,
    DEFAULT_AI_MODEL,
    DEFAULT_AI_TIMEOUT,
    PARAM_AI_BRIDGE_TOKEN,
    PARAM_AI_BRIDGE_URL,
    PARAM_AI_CLI_PATH,
    PARAM_AI_ENABLED,
    PARAM_AI_MODE,
    PARAM_AI_MODEL,
    PARAM_AI_TIMEOUT,
)


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    expense_ai_enabled = fields.Boolean(
        string='Aktifkan AI Scan Struk',
        config_parameter=PARAM_AI_ENABLED,
        default=True,
        help='Aktifkan konversi foto struk menjadi transaksi pengeluaran menggunakan Antigravity AI.',
    )
    expense_ai_mode = fields.Selection(
        [
            ('http', 'HTTP Bridge (Docker / VPS)'),
            ('cli', 'Local Antigravity CLI (agy)'),
        ],
        string='Mode Integrasi Antigravity',
        config_parameter=PARAM_AI_MODE,
        default=DEFAULT_AI_MODE,
        help='Gunakan HTTP Bridge jika Odoo berjalan di dalam Docker dan agy berjalan di host.',
    )
    expense_ai_bridge_url = fields.Char(
        string='URL Antigravity Bridge',
        config_parameter=PARAM_AI_BRIDGE_URL,
        default=DEFAULT_AI_BRIDGE_URL,
        help='Base URL service agy_bridge.py di host (misal: http://172.18.0.1:11435).',
    )
    expense_ai_bridge_token = fields.Char(
        string='Bridge Access Token',
        config_parameter=PARAM_AI_BRIDGE_TOKEN,
        help='Bearer token opsional untuk autentikasi ke Antigravity Bridge.',
    )
    expense_ai_cli_path = fields.Char(
        string='Path Binary agy',
        config_parameter=PARAM_AI_CLI_PATH,
        default=DEFAULT_AI_CLI_PATH,
        help='Path binary Antigravity CLI saat menggunakan mode CLI lokal (misal: /home/dev/.local/bin/agy).',
    )
    expense_ai_model = fields.Char(
        string='Model Antigravity',
        config_parameter=PARAM_AI_MODEL,
        default=DEFAULT_AI_MODEL,
        help='Nama model Antigravity (misal: gemini-4-hydrogen-low atau gemini-4-hydrogen-medium).',
    )
    expense_ai_timeout = fields.Integer(
        string='Timeout AI (detik)',
        config_parameter=PARAM_AI_TIMEOUT,
        default=DEFAULT_AI_TIMEOUT,
        help='Batas waktu maksimum untuk memproses satu foto struk.',
    )

    def action_test_expense_ai_connection(self):
        self.ensure_one()
        result = self.env['expense.receipt.ai.service'].test_connection(
            config_override={
                'mode': self.expense_ai_mode or DEFAULT_AI_MODE,
                'bridge_url': self.expense_ai_bridge_url or '',
                'bridge_token': self.expense_ai_bridge_token or '',
                'cli_path': self.expense_ai_cli_path or DEFAULT_AI_CLI_PATH,
            }
        )
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Tes Koneksi Antigravity AI'),
                'message': result['message'],
                'type': 'success' if result['success'] else 'danger',
                'sticky': not result['success'],
            },
        }
