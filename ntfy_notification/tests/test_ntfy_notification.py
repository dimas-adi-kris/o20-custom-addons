# -*- coding: utf-8 -*-
from unittest.mock import MagicMock, patch
import requests

from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger

from ..models.ntfy_service import (
    PARAM_BASE_URL,
    PARAM_DEFAULT_TOPIC,
    PARAM_ENABLED,
    PARAM_TOKEN,
)

POST_PATCH_TARGET = 'odoo.addons.ntfy_notification.models.ntfy_service.requests.post'
SERVICE_LOGGER = 'odoo.addons.ntfy_notification.models.ntfy_service'


@tagged('post_install', '-at_install')
class TestNtfyNotification(TransactionCase):

    def setUp(self):
        super().setUp()
        self.icp = self.env['ir.config_parameter'].sudo()
        self.icp.set_bool(PARAM_ENABLED, True)
        self.icp.set_str(PARAM_BASE_URL, 'http://ntfy')
        self.icp.set_str(PARAM_TOKEN, 'tk_test_secret_token')
        self.icp.set_str(PARAM_DEFAULT_TOPIC, 'personal-odoo')
        self.service = self.env['ntfy.service']

    def _mock_response(self, status_code=200, text='{"id": "ok"}', reason='OK'):
        resp = MagicMock()
        resp.status_code = status_code
        resp.text = text
        resp.reason = reason
        return resp

    @patch(POST_PATCH_TARGET)
    def test_01_send_notification_success_and_headers(self, mock_post):
        """Verify URL, headers, UTF-8 body, timeout=10, and ntfy.log creation on 200 OK."""
        mock_post.return_value = self._mock_response(status_code=200)

        result = self.service.send_notification(
            title='Waktunya Workout',
            message='Jangan lupa sesi upper body hari ini!',
            priority=4,
            tags=['workout', 'muscle'],
            click='personalodoo://workout',
        )

        self.assertTrue(result['success'])
        self.assertEqual(result['status'], 'sent')
        self.assertEqual(result['http_status'], 200)
        self.assertFalse(result['error'])
        self.assertTrue(result['log_id'])

        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], 'http://ntfy/personal-odoo')
        self.assertEqual(kwargs['timeout'], 10)
        self.assertEqual(kwargs['data'], 'Jangan lupa sesi upper body hari ini!'.encode('utf-8'))
        self.assertEqual(kwargs['headers'], {
            'Authorization': 'Bearer tk_test_secret_token',
            'Title': 'Waktunya Workout',
            'Priority': '4',
            'Tags': 'workout,muscle',
            'Click': 'personalodoo://workout',
        })

        log = self.env['ntfy.log'].browse(result['log_id'])
        self.assertTrue(log.exists())
        self.assertEqual(log.topic, 'personal-odoo')
        self.assertEqual(log.title, 'Waktunya Workout')
        self.assertEqual(log.message, 'Jangan lupa sesi upper body hari ini!')
        self.assertEqual(log.priority, '4')
        self.assertEqual(log.tags, 'workout,muscle')
        self.assertEqual(log.click, 'personalodoo://workout')
        self.assertEqual(log.status, 'sent')
        self.assertEqual(log.http_status, 200)
        self.assertFalse(log.error_message)

    @patch(POST_PATCH_TARGET)
    def test_02_custom_topic_optional_headers_and_priority_normalization(self, mock_post):
        """Verify custom topic, omitted optional headers, and priority clamping."""
        self.icp.set_str(PARAM_BASE_URL, 'http://ntfy/')
        mock_post.return_value = self._mock_response(status_code=200)

        result = self.service.send_notification(
            title='Expense Alert',
            message='Budget hampir tercapai',
            topic='/personal-odoo-expense',
            priority=99,
        )

        self.assertTrue(result['success'])
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], 'http://ntfy/personal-odoo-expense')
        self.assertEqual(kwargs['headers']['Priority'], '5')
        self.assertNotIn('Tags', kwargs['headers'])
        self.assertNotIn('Click', kwargs['headers'])

        # Invalid priority falls back to 3; low priority clamps to 1
        self.assertEqual(self.service._normalize_priority('invalid'), '3')
        self.assertEqual(self.service._normalize_priority(0), '1')

    @patch(POST_PATCH_TARGET)
    def test_03_disabled_skips_request(self, mock_post):
        """When ntfy_notification.enabled is False, no HTTP request or log is made."""
        self.icp.set_bool(PARAM_ENABLED, False)
        before_count = self.env['ntfy.log'].search_count([])

        result = self.service.send_notification(
            title='Should Skip',
            message='Disabled test',
        )

        self.assertFalse(result['success'])
        self.assertEqual(result['status'], 'skipped')
        self.assertFalse(result['log_id'])
        mock_post.assert_not_called()
        self.assertEqual(self.env['ntfy.log'].search_count([]), before_count)

    @patch(POST_PATCH_TARGET)
    def test_04_http_error_does_not_raise_and_logs_failure(self, mock_post):
        """HTTP 403/500 must not raise an exception and must log failed status."""
        mock_post.return_value = self._mock_response(
            status_code=403,
            text='{"code":40301,"http":403,"error":"forbidden"}',
            reason='Forbidden',
        )

        with mute_logger(SERVICE_LOGGER):
            result = self.service.send_notification(
                title='Forbidden Topic',
                message='Test 403',
                topic='unauthorized-topic',
            )

        self.assertFalse(result['success'])
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['http_status'], 403)
        self.assertIn('forbidden', result['error'])

        log = self.env['ntfy.log'].browse(result['log_id'])
        self.assertEqual(log.status, 'failed')
        self.assertEqual(log.http_status, 403)
        self.assertIn('forbidden', log.error_message)

    @patch(POST_PATCH_TARGET)
    def test_05_network_timeout_preserves_business_transaction(self, mock_post):
        """Connection/timeout errors must be swallowed and recorded in ntfy.log."""
        mock_post.side_effect = requests.exceptions.Timeout('Connection timed out')

        partner = self.env['res.partner'].create({'name': 'Business Record Safe'})
        with mute_logger(SERVICE_LOGGER):
            result = self.service.send_notification(
                title='Timeout Test',
                message='Server down simulation',
                tags='screen',
            )

        self.assertTrue(partner.exists())
        self.assertFalse(result['success'])
        self.assertEqual(result['status'], 'failed')
        self.assertFalse(result['http_status'])
        self.assertIn('Connection timed out', result['error'])

        log = self.env['ntfy.log'].browse(result['log_id'])
        self.assertEqual(log.status, 'failed')
        self.assertEqual(log.http_status, 0)
        self.assertIn('Connection timed out', log.error_message)

    @patch(POST_PATCH_TARGET)
    def test_06_unicode_title_is_header_safe(self, mock_post):
        """Non-latin-1 characters in Title are RFC 2047 encoded so requests never crashes."""
        mock_post.return_value = self._mock_response(status_code=200)

        result = self.service.send_notification(
            title='Workout \U0001f525 Selesai',
            message='Mantap \u2705',
            tags=['workout'],
        )

        self.assertTrue(result['success'])
        _, kwargs = mock_post.call_args
        # Must be encodable as latin-1 for HTTP headers
        kwargs['headers']['Title'].encode('latin-1')
        self.assertTrue(kwargs['headers']['Title'].startswith('=?utf-8?'))

    @patch(POST_PATCH_TARGET)
    def test_07_settings_config_and_test_button(self, mock_post):
        """Settings persist to ir.config_parameter and test button uses current form values."""
        mock_post.return_value = self._mock_response(status_code=200)

        settings = self.env['res.config.settings'].create({
            'ntfy_enabled': False,
            'ntfy_base_url': 'http://ntfy-custom',
            'ntfy_token': 'tk_form_token',
            'ntfy_default_topic': 'personal-odoo-test',
        })
        settings.set_values()

        self.assertFalse(self.icp.get_bool(PARAM_ENABLED))
        self.assertEqual(self.icp.get_str(PARAM_BASE_URL), 'http://ntfy-custom')
        self.assertEqual(self.icp.get_str(PARAM_TOKEN), 'tk_form_token')
        self.assertEqual(self.icp.get_str(PARAM_DEFAULT_TOPIC), 'personal-odoo-test')

        action = settings.action_send_test_notification()
        self.assertEqual(action['tag'], 'display_notification')
        self.assertEqual(action['params']['type'], 'success')

        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], 'http://ntfy-custom/personal-odoo-test')
        self.assertEqual(kwargs['headers']['Authorization'], 'Bearer tk_form_token')

    @patch(POST_PATCH_TARGET)
    def test_08_manual_send_wizard(self, mock_post):
        """Manual wizard populates default topic, handles target_tab onchange, and sends."""
        mock_post.return_value = self._mock_response(status_code=200)

        wizard = self.env['ntfy.send.wizard'].create({
            'title': 'Catat Pengeluaran',
            'message': 'Jangan lupa catat makan siang',
            'priority': '4',
            'tags': 'money_with_wings',
            'target_tab': 'expense',
        })
        wizard._onchange_target_tab()
        self.assertEqual(wizard.topic, 'personal-odoo')
        self.assertEqual(wizard.tags, 'expense,money_with_wings')

        action = wizard.action_send()
        self.assertEqual(action['tag'], 'display_notification')
        self.assertEqual(action['params']['type'], 'success')

        _, kwargs = mock_post.call_args
        self.assertEqual(kwargs['headers']['Priority'], '4')
        self.assertEqual(kwargs['headers']['Tags'], 'expense,money_with_wings')

    @patch(POST_PATCH_TARGET)
    def test_09_server_action_ntfy_execution(self, mock_post):
        """Server Action of type 'ntfy' interpolates safe record placeholders and sends."""
        mock_post.return_value = self._mock_response(status_code=200)

        partner = self.env['res.partner'].create({'name': 'Dimas Runner'})
        partner_model = self.env['ir.model']._get('res.partner')

        server_action = self.env['ir.actions.server'].create({
            'name': 'Notify Partner Created',
            'model_id': partner_model.id,
            'state': 'ntfy',
            'ntfy_title': 'Halo {record.name}',
            'ntfy_message': 'Record: {record.display_name} / Unsafe: {record.__class__}',
            'ntfy_priority': '5',
            'ntfy_tags': 'workout,bell',
            'ntfy_click': 'personalodoo://workout',
        })

        server_action.with_context(
            active_model='res.partner',
            active_id=partner.id,
            active_ids=[partner.id],
        ).run()

        mock_post.assert_called_once()
        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], 'http://ntfy/personal-odoo')
        self.assertEqual(kwargs['headers']['Title'], 'Halo Dimas Runner')
        self.assertEqual(kwargs['headers']['Priority'], '5')
        self.assertEqual(kwargs['headers']['Tags'], 'workout,bell')
        self.assertEqual(kwargs['headers']['Click'], 'personalodoo://workout')
        self.assertIn(b'Record: Dimas Runner', kwargs['data'])
        self.assertIn(b'{record.__class__}', kwargs['data'])
