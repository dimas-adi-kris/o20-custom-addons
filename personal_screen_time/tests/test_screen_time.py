# -*- coding: utf-8 -*-
from datetime import date
from odoo.exceptions import AccessError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestPersonalScreenTime(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        group_user = cls.env.ref('base.group_user')
        cls.user_a = cls.env['res.users'].create({
            'name': 'Screen Time User A',
            'login': 'screen_time_user_a',
            'email': 'user_a@example.com',
            'group_ids': [(6, 0, [group_user.id])],
        })
        cls.user_b = cls.env['res.users'].create({
            'name': 'Screen Time User B',
            'login': 'screen_time_user_b',
            'email': 'user_b@example.com',
            'group_ids': [(6, 0, [group_user.id])],
        })

    def test_01_sync_daily_batch_creates_records_and_apps(self):
        """sync_daily_batch creates daily summary, lines, and master apps with >32-bit epoch ms safely."""
        payload = [
            {
                'date': '2026-12-24',
                'total_screen_time_ms': 12450000,
                'unlock_count': 48,
                'app_count': 3,
                'captured_until_ms': 1798123456000,
                'is_complete': True,
                'updated_at_ms': 1798123456000,
                'apps': [
                    {
                        'package_name': 'com.notion.id',
                        'app_name': 'Notion',
                        'category': 'productivity',
                        'foreground_time_ms': 5400000,  # 90 min
                        'launch_count': 12,
                        'last_time_used_ms': 1798123400000,
                    },
                    {
                        'package_name': 'com.whatsapp',
                        'app_name': 'WhatsApp',
                        'category': 'social',
                        'foreground_time_ms': 2100000,  # 35 min
                        'launch_count': 19,
                        'last_time_used_ms': 1798123410000,
                    },
                    {
                        'package_name': 'com.google.android.apps.maps',
                        'app_name': 'Google Maps',
                        'category': 'maps',
                        'foreground_time_ms': 900000,  # 15 min
                        'launch_count': 4,
                        'last_time_used_ms': 1798123420000,
                    },
                ],
            }
        ]

        Daily = self.env['screen.time.daily'].with_user(self.user_a)
        result = Daily.sync_daily_batch(payload, device_id=42)

        self.assertEqual(result['synced_dates'], ['2026-12-24'])
        self.assertEqual(result['created_count'], 1)
        self.assertEqual(result['updated_count'], 0)

        daily = Daily.search([
            ('user_id', '=', self.user_a.id),
            ('device_id', '=', 42),
            ('date', '=', date(2026, 12, 24)),
        ])
        self.assertEqual(len(daily), 1)
        # Total is recomputed from sum of lines: 5400000 + 2100000 + 900000 = 8400000 ms (140 min = 2j 20m)
        self.assertEqual(daily.total_screen_time_ms, 8400000.0)
        self.assertEqual(daily.total_minutes, 140.0)
        self.assertAlmostEqual(daily.total_hours, 2.33, places=2)
        self.assertEqual(daily.total_duration_display, '2j 20m')
        self.assertEqual(daily.unlock_count, 48)
        self.assertEqual(daily.app_count, 3)
        self.assertEqual(daily.captured_until_ms, 1798123456000.0)
        self.assertEqual(daily.android_updated_at_ms, 1798123456000.0)
        self.assertTrue(daily.is_complete)
        self.assertEqual(daily.sync_state, 'complete')

        # Auto-created master apps & default natures
        App = self.env['screen.time.app'].with_user(self.user_a)
        notion = App.search([('package_name', '=', 'com.notion.id')], limit=1)
        whatsapp = App.search([('package_name', '=', 'com.whatsapp')], limit=1)
        maps = App.search([('package_name', '=', 'com.google.android.apps.maps')], limit=1)
        self.assertEqual(notion.nature, 'productive')
        self.assertEqual(whatsapp.nature, 'distraction')
        self.assertEqual(maps.nature, 'neutral')

        # Character metrics
        self.assertEqual(daily.productive_ms, 5400000.0)
        self.assertEqual(daily.distraction_ms, 2100000.0)
        self.assertEqual(daily.neutral_ms, 900000.0)
        self.assertAlmostEqual(daily.productive_pct, 64.29, places=2)
        self.assertGreater(daily.focus_score, 80.0)
        self.assertLessEqual(daily.focus_score, 100.0)

        # Standard search_read works cleanly for Android history queries
        rows = Daily.search_read(
            [('date', '=', '2026-12-24')],
            ['date', 'total_screen_time_ms', 'total_duration_display', 'focus_score', 'device_id'],
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['total_duration_display'], '2j 20m')

    def test_02_monotonic_guard_and_nature_override_preserved(self):
        """Re-syncing with lower values must never decrease stored metrics or overwrite manual nature."""
        Daily = self.env['screen.time.daily'].with_user(self.user_a)
        App = self.env['screen.time.app'].with_user(self.user_a)

        initial_payload = [
            {
                'date': '2026-12-23',
                'total_screen_time_ms': 7200000,
                'unlock_count': 50,
                'app_count': 2,
                'captured_until_ms': 1798037000000,
                'is_complete': True,
                'updated_at_ms': 1798037000000,
                'apps': [
                    {
                        'package_name': 'com.google.android.youtube',
                        'app_name': 'YouTube',
                        'category': 'video',
                        'foreground_time_ms': 3600000,
                        'launch_count': 15,
                        'last_time_used_ms': 1798036900000,
                    },
                    {
                        'package_name': 'com.whatsapp',
                        'app_name': 'WhatsApp',
                        'category': 'social',
                        'foreground_time_ms': 1800000,
                        'launch_count': 20,
                        'last_time_used_ms': 1798036800000,
                    },
                ],
            }
        ]
        res1 = Daily.sync_daily_batch(initial_payload, device_id=0)
        self.assertEqual(res1['created_count'], 1)
        self.assertEqual(res1['updated_count'], 0)

        # User manually overrides YouTube nature to 'productive' (e.g., educational videos)
        yt_app = App.search([('package_name', '=', 'com.google.android.youtube')], limit=1)
        self.assertEqual(yt_app.nature, 'distraction')
        yt_app.write({'nature': 'productive'})

        # Re-sync with LOWER metrics and is_complete=False (e.g. partial/stale Android sync)
        lower_payload = [
            {
                'date': '2026-12-23',
                'total_screen_time_ms': 1000000,
                'unlock_count': 12,
                'app_count': 1,
                'captured_until_ms': 1798000000000,
                'is_complete': False,
                'updated_at_ms': 1798000000000,
                'apps': [
                    {
                        'package_name': 'com.google.android.youtube',
                        'app_name': 'YouTube',
                        'category': 'video',
                        'foreground_time_ms': 900000,  # lower than 3600000
                        'launch_count': 3,             # lower than 15
                        'last_time_used_ms': 1798000000000,
                    },
                ],
            }
        ]
        res2 = Daily.sync_daily_batch(lower_payload, device_id=0)
        self.assertEqual(res2['synced_dates'], ['2026-12-23'])
        self.assertEqual(res2['created_count'], 0)
        self.assertEqual(res2['updated_count'], 1)

        daily = Daily.search([
            ('user_id', '=', self.user_a.id),
            ('device_id', '=', 0),
            ('date', '=', date(2026, 12, 23)),
        ])
        yt_line = daily.line_ids.filtered(lambda l: l.package_name == 'com.google.android.youtube')
        wa_line = daily.line_ids.filtered(lambda l: l.package_name == 'com.whatsapp')

        # Monotonic guard checks
        self.assertEqual(yt_line.foreground_time_ms, 3600000.0)
        self.assertEqual(yt_line.launch_count, 15)
        self.assertEqual(yt_line.last_time_used_ms, 1798036900000.0)
        self.assertEqual(wa_line.foreground_time_ms, 1800000.0)
        self.assertEqual(daily.total_screen_time_ms, 5400000.0)
        self.assertEqual(daily.unlock_count, 50)
        self.assertEqual(daily.app_count, 2)
        self.assertEqual(daily.captured_until_ms, 1798037000000.0)
        self.assertTrue(daily.is_complete)

        # Manual nature override must still be intact
        yt_app.invalidate_recordset()
        self.assertEqual(yt_app.nature, 'productive')
        self.assertEqual(daily.productive_ms, 3600000.0)

        # Re-sync with HIGHER values updates monotonically
        higher_payload = [
            {
                'date': '2026-12-23',
                'total_screen_time_ms': 6000000,
                'unlock_count': 62,
                'app_count': 2,
                'captured_until_ms': 1798040000000,
                'is_complete': True,
                'updated_at_ms': 1798040000000,
                'apps': [
                    {
                        'package_name': 'com.google.android.youtube',
                        'app_name': 'YouTube',
                        'category': 'video',
                        'foreground_time_ms': 4200000,
                        'launch_count': 18,
                        'last_time_used_ms': 1798039900000,
                    },
                ],
            }
        ]
        Daily.sync_daily_batch(higher_payload, device_id=0)
        self.assertEqual(yt_line.foreground_time_ms, 4200000.0)
        self.assertEqual(yt_line.launch_count, 18)
        self.assertEqual(daily.total_screen_time_ms, 6000000.0)
        self.assertEqual(daily.unlock_count, 62)

    def test_03_record_rule_user_isolation(self):
        """User B must not be able to read, write, or unlink User A's screen time records or goals."""
        DailyA = self.env['screen.time.daily'].with_user(self.user_a)
        GoalA = self.env['screen.time.goal'].with_user(self.user_a)

        DailyA.sync_daily_batch([
            {
                'date': '2026-12-22',
                'total_screen_time_ms': 3000000,
                'unlock_count': 25,
                'app_count': 1,
                'captured_until_ms': 1797950000000,
                'is_complete': True,
                'updated_at_ms': 1797950000000,
                'apps': [
                    {
                        'package_name': 'com.obsidian.md',
                        'app_name': 'Obsidian',
                        'category': 'productivity',
                        'foreground_time_ms': 3000000,
                        'launch_count': 7,
                        'last_time_used_ms': 1797949000000,
                    },
                ],
            }
        ], device_id=1)

        daily_a = DailyA.search([('date', '=', date(2026, 12, 22))], limit=1)
        line_a = daily_a.line_ids[:1]
        goal_a = GoalA.create({
            'max_daily_minutes': 180,
            'min_productive_pct': 50.0,
            'max_distraction_minutes': 60,
        })

        DailyB = self.env['screen.time.daily'].with_user(self.user_b)
        LineB = self.env['screen.time.daily.line'].with_user(self.user_b)
        GoalB = self.env['screen.time.goal'].with_user(self.user_b)

        # Search isolation
        self.assertFalse(DailyB.search([('id', '=', daily_a.id)]))
        self.assertFalse(LineB.search([('id', '=', line_a.id)]))
        self.assertFalse(GoalB.search([('id', '=', goal_a.id)]))

        # Direct access by ID must raise AccessError
        with self.assertRaises(AccessError):
            daily_a.with_user(self.user_b).read(['total_screen_time_ms'])
        with self.assertRaises(AccessError):
            daily_a.with_user(self.user_b).write({'unlock_count': 999})
        with self.assertRaises(AccessError):
            daily_a.with_user(self.user_b).unlink()
        with self.assertRaises(AccessError):
            line_a.with_user(self.user_b).read(['foreground_time_ms'])
        with self.assertRaises(AccessError):
            goal_a.with_user(self.user_b).read(['max_daily_minutes'])

        # User B can sync their own data on the same date & device_id using the shared master app
        res_b = DailyB.sync_daily_batch([
            {
                'date': '2026-12-22',
                'total_screen_time_ms': 1200000,
                'unlock_count': 10,
                'app_count': 1,
                'captured_until_ms': 1797950000000,
                'is_complete': False,
                'updated_at_ms': 1797950000000,
                'apps': [
                    {
                        'package_name': 'com.obsidian.md',
                        'app_name': 'Obsidian',
                        'category': 'productivity',
                        'foreground_time_ms': 1200000,
                        'launch_count': 3,
                        'last_time_used_ms': 1797949000000,
                    },
                ],
            }
        ], device_id=1)
        self.assertEqual(res_b['created_count'], 1)
        self.assertEqual(DailyB.search_count([('date', '=', date(2026, 12, 22))]), 1)

    def test_04_constraints_and_goal_integration(self):
        """Verify SQL uniqueness constraints and focus_score recomputation with screen.time.goal."""
        DailyA = self.env['screen.time.daily'].with_user(self.user_a)
        AppA = self.env['screen.time.app'].with_user(self.user_a)
        GoalA = self.env['screen.time.goal'].with_user(self.user_a)

        # Unique package_name on screen.time.app
        AppA.create({
            'package_name': 'com.unique.test',
            'name': 'Unique Test',
            'category': 'other',
        })
        with self.assertRaises(Exception), self.cr.savepoint(), mute_logger('odoo.sql_db'):
            AppA.create({
                'package_name': 'com.unique.test',
                'name': 'Duplicate Test',
                'category': 'other',
            })

        # Unique (user_id, device_id, date) on screen.time.daily
        daily = DailyA.create({
            'device_id': 0,
            'date': date(2026, 12, 20),
            'total_screen_time_ms': 3600000,
        })
        self.assertEqual(daily.name, 'ST/2026-12-20')
        self.assertEqual(daily.device_name, 'Default Device')

        with self.assertRaises(Exception), self.cr.savepoint(), mute_logger('odoo.sql_db'):
            DailyA.create({
                'device_id': 0,
                'date': date(2026, 12, 20),
                'total_screen_time_ms': 1000,
            })

        # Goal integration updates focus_score when stricter goal is set
        DailyA.sync_daily_batch([
            {
                'date': '2026-12-21',
                'total_screen_time_ms': 10800000,  # 180 min
                'unlock_count': 30,
                'app_count': 2,
                'apps': [
                    {
                        'package_name': 'com.prod.app',
                        'app_name': 'Prod App',
                        'category': 'productivity',
                        'foreground_time_ms': 3600000,  # 60 min (33.33%)
                        'launch_count': 5,
                    },
                    {
                        'package_name': 'com.game.app',
                        'app_name': 'Game App',
                        'category': 'game',
                        'foreground_time_ms': 7200000,  # 120 min distraction
                        'launch_count': 10,
                    },
                ],
            }
        ], device_id=999999)

        daily_21 = DailyA.search([('date', '=', date(2026, 12, 21))], limit=1)
        # Non-existent device_id must gracefully fall back without crash
        self.assertEqual(daily_21.device_name, 'Device #999999')
        score_default = daily_21.focus_score

        # Set a stricter goal -> focus score should decrease
        GoalA.create({
            'max_daily_minutes': 120,
            'min_productive_pct': 60.0,
            'max_distraction_minutes': 30,
        })
        daily_21.invalidate_recordset(['focus_score'])
        self.assertLess(daily_21.focus_score, score_default)

        # If auth_gateway is installed, verify device_name resolves safely from auth.gateway.device
        if 'auth.gateway.device' in self.env:
            device = self.env['auth.gateway.device'].sudo().create({
                'name': 'Pixel 9 Pro',
                'user_id': self.user_a.id,
                'state': 'connected',
            })
            daily_dev = DailyA.create({
                'device_id': device.id,
                'date': date(2026, 12, 19),
                'total_screen_time_ms': 600000,
            })
            self.assertEqual(daily_dev.device_name, 'Pixel 9 Pro')
            self.assertEqual(daily_dev.name, 'ST/2026-12-19 - Pixel 9 Pro')
