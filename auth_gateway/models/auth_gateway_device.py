# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError

class AuthGatewayDevice(models.Model):
    _name = 'auth.gateway.device'
    _description = 'Connected Device'
    _order = 'last_seen desc, id desc'

    name = fields.Char(string='Device Name', required=True)
    user_id = fields.Many2one(
        'res.users',
        string='User',
        required=True,
        ondelete='cascade',
        index=True
    )
    api_key_id = fields.Many2one(
        'res.users.apikeys',
        string='Linked API Key',
        ondelete='set null'
    )
    api_key_name = fields.Char(string='API Key Name', readonly=True)
    connected_at = fields.Datetime(
        string='Connected At',
        default=fields.Datetime.now,
        readonly=True
    )
    last_seen = fields.Datetime(
        string='Last Seen',
        default=fields.Datetime.now
    )
    ip_address = fields.Char(string='IP Address', readonly=True)
    user_agent = fields.Char(string='User Agent', readonly=True)
    state = fields.Selection([
        ('connected', 'Connected'),
        ('revoked', 'Revoked'),
    ], string='Status', default='connected', required=True, index=True)

    def action_revoke(self):
        """Revoke device access by invalidating the associated API key."""
        for record in self:
            if not self.env.is_system() and record.user_id != self.env.user:
                raise UserError(_('You can only revoke your own devices.'))

            if record.api_key_id:
                try:
                    record.api_key_id.sudo().unlink()
                except Exception:
                    pass
            record.write({'state': 'revoked'})
        return True
