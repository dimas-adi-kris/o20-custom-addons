# -*- coding: utf-8 -*-
import secrets
from datetime import timedelta
from odoo import api, fields, models, _

class AuthGatewayToken(models.Model):
    _name = 'auth.gateway.token'
    _description = 'Auth Gateway One-Time Token'
    _order = 'create_date desc, id desc'

    token = fields.Char(string='Token', required=True, index=True, copy=False)
    user_id = fields.Many2one(
        'res.users',
        string='User',
        required=True,
        ondelete='cascade',
        index=True
    )
    expires_at = fields.Datetime(string='Expires At', required=True, index=True)
    is_used = fields.Boolean(string='Is Used', default=False, index=True)
    used_at = fields.Datetime(string='Used At')

    @api.model
    def create_token_for_user(self, user, duration_seconds=90):
        """Create a fresh single-use token valid for `duration_seconds`."""
        # Invalidate previous unused tokens for this user
        self.sudo().search([
            ('user_id', '=', user.id),
            ('is_used', '=', False)
        ]).write({'is_used': True})

        token_str = secrets.token_urlsafe(32)
        expires_at = fields.Datetime.now() + timedelta(seconds=duration_seconds)
        return self.sudo().create({
            'token': token_str,
            'user_id': user.id,
            'expires_at': expires_at,
            'is_used': False,
        })

    @api.model
    def validate_and_consume(self, token_str):
        """Validate token and consume it if valid. Returns token record or False."""
        if not token_str:
            return False
        now = fields.Datetime.now()
        rec = self.sudo().search([
            ('token', '=', token_str),
            ('is_used', '=', False),
            ('expires_at', '>=', now)
        ], limit=1)
        if rec:
            rec.sudo().write({
                'is_used': True,
                'used_at': now
            })
            return rec
        return False
