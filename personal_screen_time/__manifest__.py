# -*- coding: utf-8 -*-
{
    'name': 'Personal Screen Time',
    'version': '20.0.1.0.0',
    'category': 'Productivity',
    'summary': 'Android screen time analytics & character development tracker for Personal Odoo',
    'description': """
Personal Screen Time for Personal Odoo
======================================
* Syncs daily Android screen time summaries and per-app foreground usage idempotently via JSON-RPC execute_kw.
* Monotonic merge guard prevents data loss on partial or repeated re-syncs.
* Classifies apps by category and character development nature (Productive / Neutral / Distraction) with manual override.
* Computes daily productivity percentage and 0-100 Focus Score integrated with configurable personal goals.
* Provides List, Form, Search, Graph, and Pivot analytics views with per-user record isolation.
    """,
    'author': 'Personal Odoo',
    'license': 'LGPL-3',
    'depends': ['base'],
    'data': [
        'security/ir.access.csv',
        'views/screen_time_app_views.xml',
        'views/screen_time_goal_views.xml',
        'views/screen_time_daily_line_views.xml',
        'views/screen_time_daily_views.xml',
        'views/screen_time_menus.xml',
    ],
    'installable': True,
    'application': True,
}
