#!/usr/bin/env python3
"""Lightweight HTTP bridge exposing Antigravity CLI (`agy`) to Dockerized Odoo.

Designed to run on the VPS host as user `dev` (where `/home/dev/.local/bin/agy`
is installed and authenticated), listening on the Docker bridge gateway IP
(default `172.18.0.1:11435`) so only local/Docker services can reach it.

Environment variables:
    AGY_BRIDGE_HOST   Bind address (default: 172.18.0.1)
    AGY_BRIDGE_PORT   Bind port (default: 11435)
    AGY_BRIDGE_TOKEN  Optional Bearer token for Authorization header
    AGY_BIN           Path to agy binary (default: /home/dev/.local/bin/agy)
    AGY_DEFAULT_MODEL Default model (default: gemini-4-hydrogen-low)
"""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import os
import subprocess
import tempfile

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
)
_logger = logging.getLogger('agy_bridge')

BIND_HOST = os.environ.get('AGY_BRIDGE_HOST', '172.18.0.1')
BIND_PORT = int(os.environ.get('AGY_BRIDGE_PORT', '11435'))
AUTH_TOKEN = os.environ.get('AGY_BRIDGE_TOKEN', '').strip()
AGY_BIN = os.environ.get('AGY_BIN', '/home/dev/.local/bin/agy')
DEFAULT_MODEL = os.environ.get('AGY_DEFAULT_MODEL', 'gemini-4-hydrogen-low')
MAX_BODY_BYTES = 25 * 1024 * 1024  # 25 MB


def _safe_filename(name):
    base = os.path.basename(name or 'receipt.jpg')
    cleaned = ''.join(ch for ch in base if ch.isalnum() or ch in ('-', '_', '.'))
    return cleaned or 'receipt.jpg'


class AgyBridgeHandler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, fmt, *args):
        _logger.info('%s - %s', self.address_string(), fmt % args)

    def _send_json(self, status_code, payload):
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _check_auth(self):
        if not AUTH_TOKEN:
            return True
        auth_header = (self.headers.get('Authorization') or '').strip()
        if auth_header == f'Bearer {AUTH_TOKEN}':
            return True
        self._send_json(401, {'success': False, 'error': 'Unauthorized'})
        return False

    def do_GET(self):
        if self.path.rstrip('/') != '/health':
            self._send_json(404, {'success': False, 'error': 'Not found'})
            return
        if not self._check_auth():
            return

        version = 'unknown'
        try:
            proc = subprocess.run(
                [AGY_BIN, '--version'],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0:
                version = (proc.stdout or proc.stderr or '').strip()
        except Exception as err:  # pylint: disable=broad-except
            self._send_json(500, {'status': 'error', 'error': str(err)})
            return

        self._send_json(200, {
            'status': 'ok',
            'agy_bin': AGY_BIN,
            'agy_version': version,
            'default_model': DEFAULT_MODEL,
        })

    def do_POST(self):
        if self.path.rstrip('/') != '/parse-receipt':
            self._send_json(404, {'success': False, 'error': 'Not found'})
            return
        if not self._check_auth():
            return

        try:
            content_length = int(self.headers.get('Content-Length') or '0')
        except ValueError:
            self._send_json(400, {'success': False, 'error': 'Invalid Content-Length'})
            return

        if content_length <= 0 or content_length > MAX_BODY_BYTES:
            self._send_json(413, {'success': False, 'error': 'Payload size out of range'})
            return

        try:
            raw_body = self.rfile.read(content_length)
            req = json.loads(raw_body.decode('utf-8'))
        except Exception as err:  # pylint: disable=broad-except
            self._send_json(400, {'success': False, 'error': f'Invalid JSON: {err}'})
            return

        image_b64 = req.get('image_base64') or ''
        if not image_b64:
            self._send_json(400, {'success': False, 'error': 'image_base64 is required'})
            return

        try:
            image_bytes = base64.b64decode(image_b64, validate=True)
        except Exception as err:  # pylint: disable=broad-except
            self._send_json(400, {'success': False, 'error': f'Invalid base64 image: {err}'})
            return

        filename = _safe_filename(req.get('filename'))
        model = (req.get('model') or DEFAULT_MODEL).strip()
        try:
            timeout = max(10, min(300, int(req.get('timeout') or 90)))
        except (TypeError, ValueError):
            timeout = 90

        json_schema = req.get('json_schema') or {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'amount': {'type': 'number'},
                'date': {'type': 'string'},
                'payment_method': {'type': 'string'},
                'category_name': {'type': 'string'},
                'notes': {'type': 'string'},
            },
            'required': ['name', 'amount'],
        }

        with tempfile.TemporaryDirectory(prefix='agy_receipt_') as tmpdir:
            image_path = os.path.join(tmpdir, filename)
            schema_path = os.path.join(tmpdir, 'schema.json')
            with open(image_path, 'wb') as f_img:
                f_img.write(image_bytes)
            with open(schema_path, 'w', encoding='utf-8') as f_schema:
                json.dump(json_schema, f_schema)

            prompt_tpl = req.get('prompt') or (
                f'Read the receipt image at {image_path} and extract expense details.'
            )
            prompt = prompt_tpl.replace('{{IMAGE_PATH}}', image_path)

            cmd = [
                AGY_BIN,
                '-p', prompt,
                '--add-dir', tmpdir,
                '--dangerously-skip-permissions',
                '--disable-slash-commands',
                '--output-format', 'json',
                '--json-schema', schema_path,
                '--model', model,
                '--print-timeout', f'{timeout}s',
            ]
            _logger.info('Invoking agy (model=%s, timeout=%ss, file=%s)', model, timeout, filename)
            try:
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    timeout=timeout + 15,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                self._send_json(504, {'success': False, 'error': f'agy timed out after {timeout}s'})
                return
            except Exception as err:  # pylint: disable=broad-except
                self._send_json(500, {'success': False, 'error': str(err)})
                return

            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout or '').strip()[:500]
                self._send_json(502, {
                    'success': False,
                    'error': f'agy exited with {proc.returncode}: {detail}',
                })
                return

            try:
                agy_out = json.loads(proc.stdout)
            except ValueError as err:
                self._send_json(502, {
                    'success': False,
                    'error': f'Invalid JSON from agy: {err}',
                    'raw': (proc.stdout or '')[:500],
                })
                return

            self._send_json(200, {
                'success': agy_out.get('status') == 'SUCCESS',
                'structured_output': agy_out.get('structured_output'),
                'response': agy_out.get('response'),
                'duration_seconds': agy_out.get('duration_seconds'),
                'error': False if agy_out.get('status') == 'SUCCESS' else agy_out.get('status'),
            })


def main():
    server = ThreadingHTTPServer((BIND_HOST, BIND_PORT), AgyBridgeHandler)
    _logger.info('Antigravity Receipt Bridge listening on http://%s:%s (agy=%s)', BIND_HOST, BIND_PORT, AGY_BIN)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
