# -*- coding: utf-8 -*-
import base64
import io
import json
import qrcode
from odoo import api, fields, models, _
from odoo.http import request

class AuthGatewayQrWizard(models.TransientModel):
    _name = 'auth.gateway.qr.wizard'
    _description = 'Connect Mobile Device via QR'

    user_id = fields.Many2one(
        'res.users',
        string='User',
        default=lambda self: self.env.user,
        readonly=True
    )
    server_url = fields.Char(string='Server URL', readonly=True)
    db_name = fields.Char(string='Database', readonly=True)
    token = fields.Char(string='One-Time Token', readonly=True)
    expires_at = fields.Datetime(string='Expires At', readonly=True)
    qr_image = fields.Binary(string='QR Code', readonly=True)
    instructions = fields.Char(string='Instructions', readonly=True)

    def _generate_qr_payload(self):
        # 1. Determine Server URL
        # In Odoo 20, ir.config_parameter uses get_str(key, default='')
        ICP = self.env['ir.config_parameter'].sudo()
        base_url = ICP.get_str('web.base.url', '') if hasattr(ICP, 'get_str') else getattr(ICP, 'get_param', lambda k, d='': '')('web.base.url', '')
        base_url = base_url.rstrip('/') if base_url else ''
        if request and hasattr(request, 'httprequest') and request.httprequest:
            # Respect reverse proxy or Cloudflare/Tailscale headers
            req_host = (request.httprequest.headers.get('X-Forwarded-Host') or request.httprequest.host or '').split(',')[0].strip()
            req_proto = (request.httprequest.headers.get('X-Forwarded-Proto') or request.httprequest.scheme or 'http').split(',')[0].strip()
            detected_url = f"{req_proto}://{req_host}".rstrip('/')
            if req_host and not detected_url.startswith(('http://localhost', 'http://127.0.0.1')):
                # Preserve https from web.base.url if proxy didn't forward X-Forwarded-Proto
                if base_url.startswith('https://') and detected_url == f"http://{req_host}":
                    detected_url = base_url
                base_url = detected_url

        server_url = base_url or 'http://localhost:8100'
        db_name = self.env.cr.dbname

        # 2. Generate 90s single-use token
        token_rec = self.env['auth.gateway.token'].create_token_for_user(self.env.user, duration_seconds=90)

        # 3. Payload without password or API key
        payload = {
            'server_url': server_url,
            'db': db_name,
            'token': token_rec.token,
        }
        payload_json = json.dumps(payload, separators=(',', ':'))

        # 4. Generate QR PNG image
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=10,
            border=2,
        )
        qr.add_data(payload_json)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        qr_b64 = base64.b64encode(buf.getvalue()).decode('utf-8')

        return {
            'user_id': self.env.user.id,
            'server_url': server_url,
            'db_name': db_name,
            'token': token_rec.token,
            'expires_at': token_rec.expires_at,
            'qr_image': qr_b64,
            'instructions': _('Buka aplikasi Personal Odoo di Android -> Scan QR Code ini. Token berlaku selama 90 detik.'),
        }

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        qr_data = self._generate_qr_payload()
        res.update(qr_data)
        return res

    def action_refresh(self):
        """Manually or automatically refresh QR code with a new token."""
        self.ensure_one()
        qr_data = self._generate_qr_payload()
        self.write(qr_data)
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'auth.gateway.qr.wizard',
            'view_mode': 'form',
            'res_id': self.id,
            'target': 'new',
        }
