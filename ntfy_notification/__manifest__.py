# -*- coding: utf-8 -*-
{
    'name': 'ntfy Push Notification',
    'version': '20.0.1.0.0',
    'category': 'Technical',
    'summary': 'Send push notifications from Odoo to a self-hosted ntfy server',
    'description': """
ntfy Push Notification for Odoo 20
==================================
* Configure self-hosted ntfy server URL, Bearer access token, and default topic in Settings.
* Send test notifications directly from the Settings page.
* Reusable ``ntfy.service`` AbstractModel for calling from any module, cron, or Server Action.
* Native "Send ntfy Notification" action type for Server Actions and Automation Rules.
* Read-only ``ntfy.log`` delivery history with HTTP status codes and error diagnostics.
* Manual push notification wizard for quick backend dispatch with Android deep-link tags.
    """,
    'author': 'Personal Odoo',
    'license': 'LGPL-3',
    'depends': ['base'],
    'external_dependencies': {
        'python': ['requests'],
    },
    'data': [
        'security/ir.access.csv',
        'views/ntfy_log_views.xml',
        'wizard/ntfy_send_wizard_views.xml',
        'views/res_config_settings_views.xml',
        'views/ir_actions_server_views.xml',
        'views/ntfy_menus.xml',
    ],
    'installable': True,
    'application': False,
}
