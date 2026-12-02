# -*- coding: utf-8 -*-
{
    'name': 'Auth Gateway',
    'version': '20.0.1.0.0',
    'category': 'Technical',
    'summary': 'Secure QR & API Key mobile authentication gateway for Personal Odoo',
    'description': """
Auth Gateway for Personal Odoo Mobile App
==========================================
* Generates 90-second single-use QR authentication tokens for logged-in users.
* QR payload contains ONLY {server_url, db, token} without exposing passwords or keys.
* External endpoint exchanges token for a permanent RPC API Key.
* Tracks connected devices and allows immediate one-click revocation.
    """,
    'author': 'Personal Odoo',
    'depends': ['base', 'web'],
    'data': [
        'security/ir.access.csv',
        'views/auth_gateway_qr_views.xml',
        'views/auth_gateway_device_views.xml',
        'views/auth_gateway_menus.xml',
    ],
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
