# -*- coding: utf-8 -*-
import base64
import json
import logging
import os
import re
import subprocess
import tempfile

import requests

from odoo import _, api, fields, models

_logger = logging.getLogger(__name__)

PARAM_AI_ENABLED = 'expense_tracker.ai_enabled'
PARAM_AI_MODE = 'expense_tracker.ai_mode'
PARAM_AI_BRIDGE_URL = 'expense_tracker.ai_bridge_url'
PARAM_AI_BRIDGE_TOKEN = 'expense_tracker.ai_bridge_token'
PARAM_AI_CLI_PATH = 'expense_tracker.ai_cli_path'
PARAM_AI_MODEL = 'expense_tracker.ai_model'
PARAM_AI_TIMEOUT = 'expense_tracker.ai_timeout'

DEFAULT_AI_MODE = 'http'
DEFAULT_AI_BRIDGE_URL = 'http://172.18.0.1:11435'
DEFAULT_AI_CLI_PATH = 'agy'
DEFAULT_AI_MODEL = 'gemini-4-hydrogen-low'
DEFAULT_AI_TIMEOUT = 90

VALID_PAYMENT_METHODS = ('cash', 'qris', 'transfer', 'card')
MAX_IMAGE_BYTES = 15 * 1024 * 1024  # 15 MB

DATA_URI_RE = re.compile(r'^data:image/([a-zA-Z0-9.+-]+);base64,', re.IGNORECASE)


class ExpenseReceiptAIService(models.AbstractModel):
    _name = 'expense.receipt.ai.service'
    _description = 'Expense Receipt AI Extraction Service (Antigravity)'

    @api.model
    def _get_config(self):
        icp = self.env['ir.config_parameter'].sudo()
        timeout_val = icp.get_int(PARAM_AI_TIMEOUT, DEFAULT_AI_TIMEOUT)
        timeout = max(10, min(300, timeout_val or DEFAULT_AI_TIMEOUT))

        return {
            'enabled': icp.get_bool(PARAM_AI_ENABLED, True),
            'mode': (icp.get_str(PARAM_AI_MODE, DEFAULT_AI_MODE) or DEFAULT_AI_MODE).strip(),
            'bridge_url': (icp.get_str(PARAM_AI_BRIDGE_URL, DEFAULT_AI_BRIDGE_URL) or DEFAULT_AI_BRIDGE_URL).strip(),
            'bridge_token': (icp.get_str(PARAM_AI_BRIDGE_TOKEN, '') or '').strip(),
            'cli_path': (icp.get_str(PARAM_AI_CLI_PATH, DEFAULT_AI_CLI_PATH) or DEFAULT_AI_CLI_PATH).strip(),
            'model': (icp.get_str(PARAM_AI_MODEL, DEFAULT_AI_MODEL) or DEFAULT_AI_MODEL).strip(),
            'timeout': timeout,
        }

    @api.model
    def _clean_base64_image(self, image_input, filename=None):
        """Normalize base64 image input (str, bytes, data URI, or Odoo BinaryValue).

        Returns tuple: (clean_b64_str, raw_bytes, safe_filename).
        Raises ValueError on invalid input.
        """
        if not image_input:
            raise ValueError(_('Foto struk tidak boleh kosong.'))

        ext_from_uri = None
        if hasattr(image_input, 'content'):
            raw_bytes = image_input.content
            clean_b64 = base64.b64encode(raw_bytes).decode('ascii')
        else:
            if isinstance(image_input, bytes):
                b64_str = image_input.decode('ascii', errors='ignore').strip()
            else:
                b64_str = str(image_input).strip()

            match = DATA_URI_RE.match(b64_str)
            if match:
                ext_from_uri = match.group(1).lower().replace('jpeg', 'jpg')
                b64_str = b64_str[match.end():]

            b64_str = ''.join(b64_str.split())
            try:
                raw_bytes = base64.b64decode(b64_str, validate=True)
            except Exception as err:
                raise ValueError(_('Format base64 gambar tidak valid.')) from err
            clean_b64 = b64_str

        if not raw_bytes:
            raise ValueError(_('Data foto struk kosong.'))
        if len(raw_bytes) > MAX_IMAGE_BYTES:
            raise ValueError(_('Ukuran foto struk melebihi batas maksimal 15 MB.'))

        ext = self._detect_image_extension(raw_bytes, filename=filename, fallback=ext_from_uri)
        safe_filename = f'receipt.{ext}'
        return clean_b64, raw_bytes, safe_filename

    @api.model
    def _detect_image_extension(self, raw_bytes, filename=None, fallback=None):
        if raw_bytes.startswith(b'\x89PNG\r\n\x1a\n'):
            return 'png'
        if raw_bytes.startswith(b'\xff\xd8\xff'):
            return 'jpg'
        if raw_bytes.startswith(b'RIFF') and raw_bytes[8:12] == b'WEBP':
            return 'webp'
        if raw_bytes.startswith((b'GIF87a', b'GIF89a')):
            return 'gif'
        if filename and '.' in filename:
            ext = filename.rsplit('.', 1)[-1].lower()
            if ext in ('png', 'jpg', 'jpeg', 'webp', 'gif', 'heic', 'heif'):
                return 'jpg' if ext == 'jpeg' else ext
        if fallback in ('png', 'jpg', 'webp', 'gif', 'heic', 'heif'):
            return fallback
        return 'jpg'

    @api.model
    def _build_schema(self):
        return {
            'type': 'object',
            'properties': {
                'name': {
                    'type': 'string',
                    'description': 'Short merchant name or expense description',
                },
                'amount': {
                    'type': 'number',
                    'description': 'Final total amount paid as a plain positive number in IDR',
                },
                'date': {
                    'type': 'string',
                    'description': 'Transaction date in YYYY-MM-DD format, or empty string if not visible',
                },
                'payment_method': {
                    'type': 'string',
                    'enum': list(VALID_PAYMENT_METHODS),
                    'description': 'Payment method used on receipt',
                },
                'category_name': {
                    'type': 'string',
                    'description': 'Best matching category name from the provided list',
                },
                'notes': {
                    'type': 'string',
                    'description': 'Brief item summary or extra details from receipt',
                },
            },
            'required': ['name', 'amount'],
        }

    @api.model
    def _build_prompt(self, image_path, category_names):
        categories_str = ', '.join(category_names) if category_names else 'Lain-lain'
        today_str = fields.Date.to_string(fields.Date.context_today(self))
        return (
            f"Read the receipt or payment proof image at {image_path} and extract the expense details.\n"
            "Rules:\n"
            "- name: Concise merchant name or main expense description (in Indonesian or as printed).\n"
            "- amount: The FINAL grand total paid in IDR as a plain number without currency symbol or "
            "thousand separators (e.g. Rp 40.000 -> 40000). Ignore subtotals/change if a grand total exists.\n"
            f"- date: Transaction date in YYYY-MM-DD format. If no date is visible, return \"{today_str}\".\n"
            "- payment_method: Must be one of: cash, qris, transfer, card. Default to \"qris\" if unclear.\n"
            f"- category_name: Pick the single best matching category from this exact list: [{categories_str}].\n"
            "- notes: Brief comma-separated list of purchased items and prices (or merchant/transaction reference)."
        )

    @api.model
    def _parse_amount(self, value):
        if isinstance(value, (int, float)):
            return float(value)
        if not value:
            return 0.0
        text = str(value).strip()
        text = re.sub(r'(?i)(rp|idr|\s)', '', text)
        # Indonesian thousands separator e.g. "40.000" or "1.250.000"
        if re.match(r'^\d{1,3}(\.\d{3})+(,\d+)?$', text):
            text = text.replace('.', '').replace(',', '.')
        elif re.match(r'^\d{1,3}(,\d{3})+(\.\d+)?$', text):
            text = text.replace(',', '')
        else:
            text = text.replace(',', '.')
        try:
            return float(text)
        except ValueError:
            return 0.0

    @api.model
    def _resolve_category(self, category_name, categories):
        if not categories:
            return self.env['expense.category']

        target = (category_name or '').strip().lower()
        if target:
            for cat in categories:
                if (cat.name or '').strip().lower() == target:
                    return cat
            for cat in categories:
                cat_lower = (cat.name or '').strip().lower()
                if target in cat_lower or cat_lower in target:
                    return cat

        fallback = categories.filtered(lambda c: 'lain' in (c.name or '').lower())
        return fallback[:1] or categories[:1]

    @api.model
    def _normalize_parsed_data(self, raw_data, categories):
        if not isinstance(raw_data, dict):
            raise ValueError(_('Respons AI tidak berbentuk objek JSON yang valid.'))

        name = (str(raw_data.get('name') or '').strip()) or _('Pengeluaran dari Struk')
        amount = self._parse_amount(raw_data.get('amount'))
        if amount <= 0:
            raise ValueError(_('Nominal total pengeluaran tidak dapat dibaca dari foto struk.'))

        raw_date = (str(raw_data.get('date') or '').strip())
        today_str = fields.Date.to_string(fields.Date.context_today(self))
        parsed_date = today_str
        if raw_date:
            match = re.search(r'\d{4}-\d{2}-\d{2}', raw_date)
            if match:
                try:
                    parsed_date = fields.Date.to_string(fields.Date.from_string(match.group(0)))
                except ValueError:
                    parsed_date = today_str

        payment_method = (str(raw_data.get('payment_method') or 'qris').strip().lower())
        if payment_method not in VALID_PAYMENT_METHODS:
            payment_method = 'qris'

        category = self._resolve_category(raw_data.get('category_name'), categories)
        notes = str(raw_data.get('notes') or '').strip()

        return {
            'name': name,
            'amount': amount,
            'date': parsed_date,
            'category_id': category.id if category else False,
            'category_name': category.name if category else '',
            'payment_method': payment_method,
            'notes': notes,
        }

    @api.model
    def _extract_structured_output(self, payload):
        """Extract the structured JSON object from agy CLI or bridge JSON response."""
        if not isinstance(payload, dict):
            raise ValueError(_('Respons AI tidak valid.'))

        structured = payload.get('structured_output')
        if isinstance(structured, dict):
            return structured

        response_text = payload.get('response')
        if isinstance(response_text, str) and response_text.strip():
            text = response_text.strip()
            # Try direct JSON or fenced JSON block
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict):
                    return parsed
            except json.JSONDecodeError:
                pass
            match = re.search(r'\{[\s\S]*\}', text)
            if match:
                try:
                    parsed = json.loads(match.group(0))
                    if isinstance(parsed, dict):
                        return parsed
                except json.JSONDecodeError:
                    pass

        raise ValueError(_('AI tidak mengembalikan data terstruktur yang valid.'))

    @api.model
    def _call_http_bridge(self, clean_b64, safe_filename, category_names, config):
        base_url = (config.get('bridge_url') or '').rstrip('/')
        if not base_url:
            raise ValueError(_('URL Antigravity Bridge belum dikonfigurasi di Settings.'))

        url = base_url if base_url.endswith('/parse-receipt') else f'{base_url}/parse-receipt'
        headers = {'Content-Type': 'application/json'}
        token = config.get('bridge_token') or ''
        if token:
            headers['Authorization'] = f'Bearer {token}'

        # Placeholder {{IMAGE_PATH}} is replaced by the bridge with its temp file path.
        prompt_template = self._build_prompt('{{IMAGE_PATH}}', category_names)
        body = {
            'image_base64': clean_b64,
            'filename': safe_filename,
            'prompt': prompt_template,
            'json_schema': self._build_schema(),
            'model': config.get('model') or DEFAULT_AI_MODEL,
            'timeout': config.get('timeout') or DEFAULT_AI_TIMEOUT,
        }

        http_timeout = (config.get('timeout') or DEFAULT_AI_TIMEOUT) + 15
        try:
            resp = requests.post(url, json=body, headers=headers, timeout=http_timeout)
        except requests.exceptions.RequestException as err:
            raise RuntimeError(
                _('Gagal menghubungi Antigravity Bridge (%s): %s') % (url, err)
            ) from err

        if resp.status_code >= 400:
            detail = (resp.text or resp.reason or '')[:500]
            raise RuntimeError(
                _('Antigravity Bridge mengembalikan HTTP %s: %s') % (resp.status_code, detail)
            )

        try:
            payload = resp.json()
        except ValueError as err:
            raise RuntimeError(_('Respons Antigravity Bridge bukan JSON yang valid.')) from err

        if payload.get('success') is False:
            raise RuntimeError(payload.get('error') or _('Gagal memproses struk di Antigravity Bridge.'))

        return self._extract_structured_output(payload)

    @api.model
    def _call_local_cli(self, raw_bytes, safe_filename, category_names, config):
        cli_path = config.get('cli_path') or DEFAULT_AI_CLI_PATH
        model = config.get('model') or DEFAULT_AI_MODEL
        timeout = config.get('timeout') or DEFAULT_AI_TIMEOUT

        with tempfile.TemporaryDirectory(prefix='odoo_expense_receipt_') as tmpdir:
            image_path = os.path.join(tmpdir, safe_filename)
            schema_path = os.path.join(tmpdir, 'schema.json')
            with open(image_path, 'wb') as f_img:
                f_img.write(raw_bytes)
            with open(schema_path, 'w', encoding='utf-8') as f_schema:
                json.dump(self._build_schema(), f_schema)

            prompt = self._build_prompt(image_path, category_names)
            cmd = [
                cli_path,
                '-p', prompt,
                '--add-dir', tmpdir,
                '--dangerously-skip-permissions',
                '--disable-slash-commands',
                '--output-format', 'json',
                '--json-schema', schema_path,
                '--model', model,
                '--print-timeout', f'{timeout}s',
            ]
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout + 15,
                    check=False,
                )
            except FileNotFoundError as err:
                raise RuntimeError(
                    _('Binary Antigravity CLI "%s" tidak ditemukan.') % cli_path
                ) from err
            except subprocess.TimeoutExpired as err:
                raise RuntimeError(
                    _('Waktu analisis Antigravity CLI habis (>%s detik).') % timeout
                ) from err

            if proc.returncode != 0:
                err_text = (proc.stderr or proc.stdout or '').strip()[:500]
                raise RuntimeError(
                    _('Antigravity CLI gagal (exit %s): %s') % (proc.returncode, err_text)
                )

            try:
                payload = json.loads(proc.stdout)
            except ValueError as err:
                raise RuntimeError(
                    _('Output Antigravity CLI bukan JSON yang valid.')
                ) from err

            if payload.get('status') and payload.get('status') != 'SUCCESS':
                raise RuntimeError(
                    _('Antigravity CLI mengembalikan status: %s') % payload.get('status')
                )

            return self._extract_structured_output(payload)

    @api.model
    def parse_receipt(self, image_base64, filename=None, config_override=None):
        """Parse a base64 receipt image via Antigravity AI.

        Returns:
            dict: {'success': bool, 'data': dict, 'error': str | False}
        """
        config = self._get_config()
        if config_override:
            for key, val in config_override.items():
                if val is not None:
                    config[key] = val.strip() if isinstance(val, str) else val

        if not config.get('enabled'):
            return {
                'success': False,
                'data': {},
                'error': _('Fitur AI Scan Struk sedang dinonaktifkan di Pengaturan.'),
            }

        try:
            clean_b64, raw_bytes, safe_filename = self._clean_base64_image(image_base64, filename=filename)
            categories = self.env['expense.category'].search([('active', '=', True)])
            category_names = [cat.name for cat in categories if cat.name]

            if config.get('mode') == 'cli':
                raw_result = self._call_local_cli(raw_bytes, safe_filename, category_names, config)
            else:
                raw_result = self._call_http_bridge(clean_b64, safe_filename, category_names, config)

            normalized = self._normalize_parsed_data(raw_result, categories)
            return {
                'success': True,
                'data': normalized,
                'error': False,
            }
        except Exception as err:  # pylint: disable=broad-except
            _logger.warning('Expense receipt AI parse failed: %s', err)
            return {
                'success': False,
                'data': {},
                'error': str(err),
            }

    @api.model
    def test_connection(self, config_override=None):
        """Test connectivity to Antigravity Bridge or local CLI."""
        config = self._get_config()
        if config_override:
            for key, val in config_override.items():
                if val is not None:
                    config[key] = val.strip() if isinstance(val, str) else val

        if config.get('mode') == 'cli':
            cli_path = config.get('cli_path') or DEFAULT_AI_CLI_PATH
            try:
                proc = subprocess.run(
                    [cli_path, '--version'],
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )
                if proc.returncode == 0:
                    version = (proc.stdout or proc.stderr or '').strip()
                    return {
                        'success': True,
                        'message': _('Antigravity CLI aktif (versi %s).') % (version or 'unknown'),
                    }
                return {
                    'success': False,
                    'message': _('Antigravity CLI gagal: %s') % ((proc.stderr or proc.stdout or '').strip()[:300]),
                }
            except Exception as err:  # pylint: disable=broad-except
                return {'success': False, 'message': str(err)}

        base_url = (config.get('bridge_url') or '').rstrip('/')
        if not base_url:
            return {'success': False, 'message': _('URL Antigravity Bridge belum diisi.')}

        health_url = base_url[:-len('/parse-receipt')] + '/health' if base_url.endswith('/parse-receipt') else f'{base_url}/health'
        headers = {}
        token = config.get('bridge_token') or ''
        if token:
            headers['Authorization'] = f'Bearer {token}'

        try:
            resp = requests.get(health_url, headers=headers, timeout=10)
            if 200 <= resp.status_code < 300:
                info = {}
                try:
                    info = resp.json()
                except ValueError:
                    pass
                ver = info.get('agy_version') or 'ok'
                return {
                    'success': True,
                    'message': _('Koneksi ke Antigravity Bridge berhasil (agy %s).') % ver,
                }
            return {
                'success': False,
                'message': _('HTTP %s: %s') % (resp.status_code, (resp.text or resp.reason or '')[:300]),
            }
        except requests.exceptions.RequestException as err:
            return {'success': False, 'message': str(err)}
