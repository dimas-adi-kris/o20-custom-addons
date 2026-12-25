# -*- coding: utf-8 -*-
import base64
import json
from unittest.mock import MagicMock, patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from ..models.expense_receipt_ai_service import (
    PARAM_AI_BRIDGE_TOKEN,
    PARAM_AI_BRIDGE_URL,
    PARAM_AI_ENABLED,
    PARAM_AI_MODE,
    PARAM_AI_MODEL,
)

# Minimal valid 1x1 transparent PNG
SAMPLE_PNG_BYTES = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII='
)
SAMPLE_PNG_B64 = base64.b64encode(SAMPLE_PNG_BYTES).decode('ascii')


@tagged('post_install', '-at_install', 'expense_tracker')
class TestExpenseReceiptAI(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cat_food = cls.env['expense.category'].search(
            [('name', 'ilike', 'Makanan')], limit=1
        ) or cls.env['expense.category'].create({'name': 'Makanan & Minuman'})
        cls.cat_other = cls.env['expense.category'].search(
            [('name', 'ilike', 'Lain')], limit=1
        ) or cls.env['expense.category'].create({'name': 'Lain-lain'})

        icp = cls.env['ir.config_parameter'].sudo()
        icp.set_bool(PARAM_AI_ENABLED, True)
        icp.set_str(PARAM_AI_MODE, 'http')
        icp.set_str(PARAM_AI_BRIDGE_URL, 'http://172.18.0.1:11435')
        icp.set_str(PARAM_AI_BRIDGE_TOKEN, 'test-token')
        icp.set_str(PARAM_AI_MODEL, 'gemini-4-hydrogen-low')

    def _mock_http_response(self, status_code=200, payload=None, text=''):
        resp = MagicMock()
        resp.status_code = status_code
        resp.text = text or (json.dumps(payload) if payload is not None else '')
        resp.reason = 'OK' if status_code < 400 else 'Error'
        resp.json.return_value = payload if payload is not None else {}
        return resp

    def test_parse_receipt_image_http_bridge_success(self):
        """parse_receipt_image normalizes bridge structured_output and matches category."""
        mock_payload = {
            'success': True,
            'structured_output': {
                'name': 'Warung Padang Sederhana',
                'amount': 40000,
                'date': '2026-12-25',
                'payment_method': 'qris',
                'category_name': 'Makanan & Minuman',
                'notes': 'Nasi Rendang Rp 35.000, Es Teh Rp 5.000',
            },
        }
        data_uri = f'data:image/png;base64,{SAMPLE_PNG_B64}'

        with patch('requests.post', return_value=self._mock_http_response(200, mock_payload)) as mock_post:
            result = self.env['expense.record'].parse_receipt_image(data_uri, filename='struk.png')

        self.assertTrue(result['success'])
        self.assertFalse(result['error'])
        data = result['data']
        self.assertEqual(data['name'], 'Warung Padang Sederhana')
        self.assertEqual(data['amount'], 40000.0)
        self.assertEqual(data['date'], '2026-12-25')
        self.assertEqual(data['category_id'], self.cat_food.id)
        self.assertEqual(data['payment_method'], 'qris')
        self.assertIn('Nasi Rendang', data['notes'])

        # Verify Authorization header and stripped base64 were sent
        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs['headers'].get('Authorization'), 'Bearer test-token')
        self.assertEqual(kwargs['json']['image_base64'], SAMPLE_PNG_B64)

    def test_parse_receipt_normalizes_indonesian_amount_and_fallbacks(self):
        """String IDR amounts, invalid payment_method, and unknown category fall back cleanly."""
        mock_payload = {
            'success': True,
            'structured_output': {
                'name': 'Toko Kelontong',
                'amount': 'Rp 125.500',
                'date': 'not-a-date',
                'payment_method': 'bitcoin',
                'category_name': 'Kategori Tidak Ada',
                'notes': '',
            },
        }

        with patch('requests.post', return_value=self._mock_http_response(200, mock_payload)):
            result = self.env['expense.record'].parse_receipt_image(SAMPLE_PNG_B64)

        self.assertTrue(result['success'])
        data = result['data']
        self.assertEqual(data['amount'], 125500.0)
        self.assertEqual(data['date'], fields.Date.to_string(fields.Date.context_today(self.env['expense.record'])))
        self.assertEqual(data['payment_method'], 'qris')
        self.assertEqual(data['category_id'], self.cat_other.id)

    def test_parse_receipt_disabled_returns_error(self):
        self.env['ir.config_parameter'].sudo().set_bool(PARAM_AI_ENABLED, False)
        result = self.env['expense.record'].parse_receipt_image(SAMPLE_PNG_B64)
        self.assertFalse(result['success'])
        self.assertTrue(result['error'])

    def test_parse_receipt_cli_mode(self):
        self.env['ir.config_parameter'].sudo().set_str(PARAM_AI_MODE, 'cli')
        proc = MagicMock()
        proc.returncode = 0
        proc.stdout = json.dumps({
            'status': 'SUCCESS',
            'structured_output': {
                'name': 'Kopi Kenangan',
                'amount': 28000,
                'date': '2026-12-25',
                'payment_method': 'cash',
                'category_name': 'Makanan & Minuman',
                'notes': 'Kopi Susu',
            },
        })
        proc.stderr = ''

        with patch('subprocess.run', return_value=proc):
            result = self.env['expense.record'].parse_receipt_image(SAMPLE_PNG_B64)

        self.assertTrue(result['success'])
        self.assertEqual(result['data']['name'], 'Kopi Kenangan')
        self.assertEqual(result['data']['amount'], 28000.0)
        self.assertEqual(result['data']['payment_method'], 'cash')

    def test_create_from_receipt_image_with_overrides(self):
        """create_from_receipt_image creates an expense.record with receipt_image attached."""
        mock_payload = {
            'success': True,
            'structured_output': {
                'name': 'Indomaret',
                'amount': 55000,
                'date': '2026-12-24',
                'payment_method': 'qris',
                'category_name': 'Makanan & Minuman',
                'notes': 'Air mineral, snack',
            },
        }

        with patch('requests.post', return_value=self._mock_http_response(200, mock_payload)):
            result = self.env['expense.record'].create_from_receipt_image(
                SAMPLE_PNG_B64,
                filename='indomaret.png',
                overrides={'amount': 60000, 'payment_method': 'card'},
            )

        self.assertTrue(result['success'])
        rec = self.env['expense.record'].browse(result['record_id'])
        self.assertTrue(rec.exists())
        self.assertEqual(rec.name, 'Indomaret')
        self.assertEqual(rec.amount, 60000.0)
        self.assertEqual(rec.payment_method, 'card')
        self.assertTrue(rec.has_receipt)
        self.assertEqual(rec.receipt_filename, 'indomaret.png')

    def test_wizard_analyze_and_create_expense(self):
        """Wizard upload -> analyze -> review -> create expense works end-to-end."""
        mock_payload = {
            'success': True,
            'structured_output': {
                'name': 'Sate Taichan',
                'amount': 32000,
                'date': '2026-12-25',
                'payment_method': 'cash',
                'category_name': 'Makanan & Minuman',
                'notes': '10 tusuk sate + lontong',
            },
        }
        wizard = self.env['expense.receipt.wizard'].create({
            'receipt_image': SAMPLE_PNG_B64,
            'receipt_filename': 'sate.png',
        })
        self.assertEqual(wizard.state, 'upload')

        with patch('requests.post', return_value=self._mock_http_response(200, mock_payload)):
            action = wizard.action_analyze_receipt()

        self.assertEqual(wizard.state, 'review')
        self.assertEqual(wizard.name, 'Sate Taichan')
        self.assertEqual(wizard.amount, 32000.0)
        self.assertEqual(action['res_model'], 'expense.receipt.wizard')

        create_action = wizard.action_create_expense()
        self.assertEqual(create_action['res_model'], 'expense.record')
        record = self.env['expense.record'].browse(create_action['res_id'])
        self.assertEqual(record.name, 'Sate Taichan')
        self.assertEqual(record.amount, 32000.0)
        self.assertTrue(record.has_receipt)

    def test_record_action_extract_from_receipt(self):
        """Re-extracting on an existing expense.record updates its fields."""
        record = self.env['expense.record'].create({
            'name': 'Draft Expense',
            'amount': 1000,
            'category_id': self.cat_other.id,
            'receipt_image': SAMPLE_PNG_B64,
            'receipt_filename': 'receipt.png',
        })
        mock_payload = {
            'success': True,
            'structured_output': {
                'name': 'Bakmi GM',
                'amount': 48000,
                'date': '2026-12-25',
                'payment_method': 'transfer',
                'category_name': 'Makanan & Minuman',
                'notes': 'Bakmi Spesial',
            },
        }

        with patch('requests.post', return_value=self._mock_http_response(200, mock_payload)):
            notif = record.action_extract_from_receipt()

        self.assertEqual(notif['tag'], 'display_notification')
        self.assertEqual(record.name, 'Bakmi GM')
        self.assertEqual(record.amount, 48000.0)
        self.assertEqual(record.category_id, self.cat_food)
        self.assertEqual(record.payment_method, 'transfer')

    def test_record_action_extract_without_image_raises(self):
        record = self.env['expense.record'].create({
            'name': 'No Receipt',
            'amount': 5000,
            'category_id': self.cat_other.id,
        })
        with self.assertRaises(UserError):
            record.action_extract_from_receipt()

    def test_settings_connection_test(self):
        settings = self.env['res.config.settings'].create({
            'expense_ai_mode': 'http',
            'expense_ai_bridge_url': 'http://172.18.0.1:11435',
            'expense_ai_bridge_token': 'test-token',
        })
        health_resp = self._mock_http_response(200, {'status': 'ok', 'agy_version': '1.6.4'})
        with patch('requests.get', return_value=health_resp):
            notif = settings.action_test_expense_ai_connection()

        self.assertEqual(notif['params']['type'], 'success')
        self.assertIn('1.6.4', notif['params']['message'])
