# -*- coding: utf-8 -*-
from email.header import Header
import logging
import requests

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

PARAM_BASE_URL = 'ntfy_notification.base_url'
PARAM_TOKEN = 'ntfy_notification.token'
PARAM_DEFAULT_TOPIC = 'ntfy_notification.default_topic'
PARAM_ENABLED = 'ntfy_notification.enabled'

DEFAULT_BASE_URL = 'http://ntfy'
DEFAULT_TOPIC = 'personal-odoo'
DEFAULT_PRIORITY = 3
REQUEST_TIMEOUT = 10


class NtfyService(models.AbstractModel):
    _name = 'ntfy.service'
    _description = 'ntfy Push Notification Service'

    @api.model
    def _get_config(self):
        icp = self.env['ir.config_parameter'].sudo()
        return {
            'enabled': icp.get_bool(PARAM_ENABLED, False),
            'base_url': (icp.get_str(PARAM_BASE_URL, DEFAULT_BASE_URL) or '').strip(),
            'token': (icp.get_str(PARAM_TOKEN, '') or '').strip(),
            'default_topic': (icp.get_str(PARAM_DEFAULT_TOPIC, DEFAULT_TOPIC) or '').strip(),
        }

    @api.model
    def _normalize_priority(self, priority):
        try:
            prio_int = int(priority)
        except (TypeError, ValueError):
            prio_int = DEFAULT_PRIORITY
        prio_int = max(1, min(5, prio_int))
        return str(prio_int)

    @api.model
    def _normalize_tags(self, tags):
        if not tags:
            return ''
        if isinstance(tags, str):
            items = tags.split(',')
        elif isinstance(tags, (list, tuple, set)):
            items = [str(tag) for tag in tags if tag is not None]
        else:
            items = [str(tags)]
        cleaned = [item.strip() for item in items if item and item.strip()]
        return ','.join(cleaned)

    @api.model
    def _encode_header_value(self, value):
        """Sanitize header value against CR/LF and encode non-latin-1 via RFC 2047."""
        if not value:
            return ''
        sanitized = ' '.join(str(value).replace('\r', ' ').replace('\n', ' ').split())
        try:
            sanitized.encode('latin-1')
            return sanitized
        except UnicodeEncodeError:
            return Header(sanitized, 'utf-8').encode()

    @api.model
    def _build_headers(self, title, priority, tags, click, token):
        headers = {
            'Priority': priority,
        }
        if token:
            headers['Authorization'] = f'Bearer {token}'
        if title:
            headers['Title'] = self._encode_header_value(title)
        if tags:
            headers['Tags'] = self._encode_header_value(tags)
        if click:
            headers['Click'] = self._encode_header_value(click)
        return headers

    @api.model
    def _create_log(self, vals):
        try:
            with self.env.cr.savepoint():
                return self.env['ntfy.log'].sudo().create(vals)
        except Exception as err:  # pylint: disable=broad-except
            _logger.exception("Failed to write ntfy.log record: %s", err)
            return self.env['ntfy.log']

    @api.model
    def _send_notification(
        self,
        title,
        message,
        topic=None,
        priority=DEFAULT_PRIORITY,
        tags=None,
        click=None,
        config_override=None,
        ignore_disabled=False,
    ):
        config = self._get_config()
        if config_override:
            for key, value in config_override.items():
                if value is not None:
                    config[key] = value.strip() if isinstance(value, str) else value

        if not ignore_disabled and not config.get('enabled'):
            _logger.debug("ntfy notification skipped because ntfy_notification.enabled is False.")
            return {
                'success': False,
                'status': 'skipped',
                'http_status': False,
                'error': 'ntfy notifications are disabled in Settings.',
                'log_id': False,
            }

        base_url = (config.get('base_url') or '').strip().rstrip('/')
        resolved_topic = (topic or config.get('default_topic') or '').strip().lstrip('/')
        token = (config.get('token') or '').strip()

        priority_str = self._normalize_priority(priority)
        tags_str = self._normalize_tags(tags)
        title_str = (str(title).strip() if title else '')
        message_str = (str(message) if message is not None else '')
        click_str = (str(click).strip() if click else '')

        status = 'failed'
        http_status = 0
        error_message = False

        if not base_url:
            error_message = 'ntfy server base URL is not configured.'
            _logger.warning("ntfy notification aborted: %s", error_message)
        elif not resolved_topic:
            error_message = 'ntfy topic is not configured.'
            _logger.warning("ntfy notification aborted: %s", error_message)
        else:
            url = f'{base_url}/{resolved_topic}'
            headers = self._build_headers(
                title=title_str,
                priority=priority_str,
                tags=tags_str,
                click=click_str,
                token=token,
            )
            try:
                response = requests.post(
                    url,
                    data=message_str.encode('utf-8'),
                    headers=headers,
                    timeout=REQUEST_TIMEOUT,
                )
                http_status = response.status_code
                if 200 <= response.status_code < 300:
                    status = 'sent'
                else:
                    body_preview = (response.text or response.reason or '').strip()
                    error_message = body_preview[:2000] or f'HTTP {response.status_code}'
                    _logger.warning(
                        "ntfy notification failed for topic '%s' with HTTP %s: %s",
                        resolved_topic,
                        response.status_code,
                        error_message,
                    )
            except requests.exceptions.RequestException as err:
                error_message = str(err)[:2000]
                _logger.warning(
                    "ntfy notification request error for topic '%s': %s",
                    resolved_topic,
                    error_message,
                )
            except Exception as err:  # pylint: disable=broad-except
                error_message = str(err)[:2000]
                _logger.exception(
                    "Unexpected error while sending ntfy notification to topic '%s': %s",
                    resolved_topic,
                    error_message,
                )

        log = self._create_log({
            'sent_at': fields.Datetime.now(),
            'topic': resolved_topic or DEFAULT_TOPIC,
            'title': title_str or False,
            'message': message_str or False,
            'priority': priority_str,
            'tags': tags_str or False,
            'click': click_str or False,
            'status': status,
            'http_status': http_status,
            'error_message': error_message,
            'user_id': self.env.uid,
        })

        return {
            'success': status == 'sent',
            'status': status,
            'http_status': http_status or False,
            'error': error_message,
            'log_id': log.id if log else False,
        }

    @api.model
    def send_notification(self, title, message, topic=None, priority=DEFAULT_PRIORITY, tags=None, click=None):
        """Send a push notification to the configured ntfy server.

        Never raises on HTTP/network/server failure so callers' business
        transactions are never rolled back.
        """
        return self._send_notification(
            title=title,
            message=message,
            topic=topic,
            priority=priority,
            tags=tags,
            click=click,
        )
