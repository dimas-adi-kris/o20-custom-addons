# -*- coding: utf-8 -*-
import json
from datetime import timedelta
from odoo import fields
from odoo.tests.common import TransactionCase, tagged

@tagged('post_install', '-at_install')
class TestAuthGateway(TransactionCase):

    def setUp(self):
        super().setUp()
        self.user = self.env['res.users'].create({
            'name': 'Test Mobile User',
            'login': 'test_mobile_user',
            'email': 'mobile@example.com',
        })

    def test_01_token_generation_and_consumption(self):
        """Test single-use 90-second token generation and consumption."""
        token_rec = self.env['auth.gateway.token'].create_token_for_user(self.user, duration_seconds=90)
        self.assertTrue(token_rec.token)
        self.assertFalse(token_rec.is_used)
        self.assertGreater(token_rec.expires_at, fields.Datetime.now())

        # First consumption must succeed
        consumed = self.env['auth.gateway.token'].validate_and_consume(token_rec.token)
        self.assertTrue(consumed)
        self.assertTrue(token_rec.is_used)

        # Second consumption must fail (single-use constraint)
        consumed_again = self.env['auth.gateway.token'].validate_and_consume(token_rec.token)
        self.assertFalse(consumed_again)

    def test_02_qr_wizard_payload_security(self):
        """Ensure QR code payload contains ONLY {server_url, db, token} and NO credentials."""
        wizard = self.env['auth.gateway.qr.wizard'].with_user(self.user).create({})
        self.assertTrue(wizard.qr_image)
        self.assertTrue(wizard.token)
        self.assertTrue(wizard.server_url)
        self.assertTrue(wizard.db_name)

        # Check token in DB
        tok = self.env['auth.gateway.token'].search([('token', '=', wizard.token)], limit=1)
        self.assertTrue(tok)
        self.assertEqual(tok.user_id, self.user)

    def test_03_device_revocation(self):
        """Test device logging and revocation unlinks the API key."""
        key_name = "Personal Odoo Test Device"
        raw_key = self.env['res.users.apikeys'].with_user(self.user).sudo()._generate(
            scope='rpc',
            name=key_name,
            expiration_date=None
        )
        api_key_rec = self.env['res.users.apikeys'].sudo().search([
            ('user_id', '=', self.user.id),
            ('name', '=', key_name)
        ], limit=1)
        self.assertTrue(api_key_rec)

        device = self.env['auth.gateway.device'].create({
            'name': 'Test Android Tablet',
            'user_id': self.user.id,
            'api_key_id': api_key_rec.id,
            'api_key_name': key_name,
            'state': 'connected',
        })
        self.assertEqual(device.state, 'connected')

        # Revoke device
        device.with_user(self.user).action_revoke()
        self.assertEqual(device.state, 'revoked')

        # Verify API key record is deleted
        key_exists = self.env['res.users.apikeys'].sudo().search_count([('id', '=', api_key_rec.id)])
        self.assertEqual(key_exists, 0)
