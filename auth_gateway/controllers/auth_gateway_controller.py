# -*- coding: utf-8 -*-
import logging
import odoo
from odoo import api, http, SUPERUSER_ID, _
from odoo.exceptions import AccessDenied, UserError
from odoo.http import request
from odoo.modules.registry import Registry

_logger = logging.getLogger(__name__)

class AuthGatewayController(http.Controller):

    @http.route('/auth_gateway/ping', type='json', auth='none', methods=['POST'], csrf=False)
    def ping(self, **kw):
        """Health check endpoint to test server connection."""
        return {
            'status': 'ok',
            'server_version': odoo.release.version,
            'community': True,
        }

    @http.route('/auth_gateway/exchange_token', type='json', auth='none', methods=['POST'], csrf=False)
    def exchange_token(self, db=None, token=None, device_name=None, **kw):
        """
        Exchange a 90-second single-use token for a permanent RPC API Key.
        No password or secret is exposed in the QR code.
        """
        if not db:
            return {'success': False, 'error': 'Database name is required.'}
        if not token:
            return {'success': False, 'error': 'Token is required.'}

        try:
            reg = Registry(db)
        except Exception as e:
            _logger.warning("AuthGateway: Database not found '%s': %s", db, e)
            return {'success': False, 'error': f'Database "{db}" tidak ditemukan.'}

        with reg.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})

            # 1. Validate & consume token
            token_rec = env['auth.gateway.token'].validate_and_consume(token)
            if not token_rec:
                return {
                    'success': False,
                    'error': 'Token QR tidak valid atau sudah kedaluwarsa (>90 detik). Silakan refresh QR di Odoo.'
                }

            user = token_rec.user_id
            dev_label = device_name or 'Personal Odoo Android'
            key_name = f"Personal Odoo ({dev_label})"

            # 2. Generate API key with RPC scope for this user
            try:
                raw_api_key = env['res.users.apikeys'].with_user(user).sudo()._generate(
                    scope='rpc',
                    name=key_name,
                    expiration_date=None
                )
            except Exception as e:
                _logger.exception("AuthGateway: Failed to generate API key: %s", e)
                return {'success': False, 'error': f'Gagal membuat API key: {str(e)}'}

            # 3. Locate the created API key record
            api_key_rec = env['res.users.apikeys'].sudo().search([
                ('user_id', '=', user.id),
                ('scope', '=', 'rpc'),
                ('name', '=', key_name)
            ], order='id desc', limit=1)

            # 4. Record device in auth.gateway.device
            req = request.httprequest if request and hasattr(request, 'httprequest') else None
            ip = 'n/a'
            ua = 'n/a'
            if req:
                ip = req.headers.get('X-Forwarded-For', req.remote_addr or 'n/a').split(',')[0].strip()
                ua = req.headers.get('User-Agent', 'Personal Odoo App')

            device = env['auth.gateway.device'].sudo().create({
                'name': dev_label,
                'user_id': user.id,
                'api_key_id': api_key_rec.id if api_key_rec else False,
                'api_key_name': key_name,
                'ip_address': ip,
                'user_agent': ua,
                'state': 'connected',
            })

            cr.commit()

            _logger.info("AuthGateway: User '%s' successfully exchanged token on device '%s' (IP: %s)",
                         user.login, dev_label, ip)

            return {
                'success': True,
                'uid': user.id,
                'name': user.name,
                'login': user.login,
                'api_key': raw_api_key,
                'device_id': device.id,
                'server_version': odoo.release.version,
            }

    @http.route('/auth_gateway/login_manual', type='json', auth='none', methods=['POST'], csrf=False)
    def login_manual(self, db=None, login=None, password=None, device_name=None, **kw):
        """
        Authenticate with username/password and issue an API key for the device.
        """
        if not db or not login or not password:
            return {'success': False, 'error': 'Database, username, dan password wajib diisi.'}

        try:
            reg = Registry(db)
        except Exception as e:
            return {'success': False, 'error': f'Database "{db}" tidak ditemukan.'}

        with reg.cursor() as cr:
            env = api.Environment(cr, SUPERUSER_ID, {})

            # 1. Authenticate user using Odoo 20 credential dict format
            try:
                auth_info = env['res.users'].sudo().authenticate(
                    {'type': 'password', 'login': login, 'password': password},
                    user_agent_env={'interactive': False}
                )
                uid = auth_info.get('uid') if isinstance(auth_info, dict) else auth_info
                if not uid:
                    return {'success': False, 'error': 'Username atau password salah.'}
            except AccessDenied:
                return {'success': False, 'error': 'Username atau password salah.'}
            except Exception as e:
                _logger.warning("AuthGateway: Auth error for '%s': %s", login, e)
                return {'success': False, 'error': f'Autentikasi gagal: {str(e)}'}

            user = env['res.users'].browse(uid)
            dev_label = device_name or 'Personal Odoo Android'
            key_name = f"Personal Odoo ({dev_label})"

            # 2. Generate API Key
            try:
                raw_api_key = env['res.users.apikeys'].with_user(user).sudo()._generate(
                    scope='rpc',
                    name=key_name,
                    expiration_date=None
                )
            except Exception as e:
                return {'success': False, 'error': f'Gagal membuat API key: {str(e)}'}

            api_key_rec = env['res.users.apikeys'].sudo().search([
                ('user_id', '=', user.id),
                ('scope', '=', 'rpc'),
                ('name', '=', key_name)
            ], order='id desc', limit=1)

            req = request.httprequest if request and hasattr(request, 'httprequest') else None
            ip = 'n/a'
            ua = 'n/a'
            if req:
                ip = req.headers.get('X-Forwarded-For', req.remote_addr or 'n/a').split(',')[0].strip()
                ua = req.headers.get('User-Agent', 'Personal Odoo App')

            device = env['auth.gateway.device'].sudo().create({
                'name': dev_label,
                'user_id': user.id,
                'api_key_id': api_key_rec.id if api_key_rec else False,
                'api_key_name': key_name,
                'ip_address': ip,
                'user_agent': ua,
                'state': 'connected',
            })

            cr.commit()

            return {
                'success': True,
                'uid': user.id,
                'name': user.name,
                'login': user.login,
                'api_key': raw_api_key,
                'device_id': device.id,
                'server_version': odoo.release.version,
            }
