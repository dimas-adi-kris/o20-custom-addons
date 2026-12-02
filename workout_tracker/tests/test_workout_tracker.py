# -*- coding: utf-8 -*-
from datetime import date
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install')
class TestWorkoutTracker(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.user = cls.env.ref('base.user_admin')
        cls.bench_press = cls.env.ref('workout_tracker.exercise_barbell_bench_press')
        cls.running = cls.env.ref('workout_tracker.exercise_running_outdoor')
        cls.session_type_push = cls.env.ref('workout_tracker.session_type_push')

    def test_01_seed_data_loaded(self):
        """Verify that seed data is loaded completely and correctly."""
        exercise_count = self.env['workout.exercise'].search_count([])
        self.assertGreaterEqual(exercise_count, 45, "Should have loaded at least 45 exercises.")

        exercises_without_primary = self.env['workout.exercise'].search([
            ('primary_muscle_id', '=', False),
        ])
        self.assertFalse(exercises_without_primary, "Every exercise must have a primary_muscle_id.")

        muscle_group_count = self.env['workout.muscle.group'].search_count([])
        self.assertGreaterEqual(muscle_group_count, 10, "Should have loaded muscle groups.")

        equipment_count = self.env['workout.equipment'].search_count([])
        self.assertGreaterEqual(equipment_count, 10, "Should have loaded equipment.")

        session_type_count = self.env['workout.session.type'].search_count([])
        self.assertGreaterEqual(session_type_count, 5, "Should have loaded session types.")

    def test_02_volume_and_estimated_1rm(self):
        """Verify calculation of volume and estimated 1RM using Epley formula."""
        session = self.env['workout.session'].create({
            'session_type_id': self.session_type_push.id,
            'user_id': self.user.id,
            'date': date(2026, 1, 1),
        })

        # Strength set within 1-12 reps
        set_standard = self.env['workout.set'].create({
            'session_id': session.id,
            'exercise_id': self.bench_press.id,
            'weight': 100.0,
            'reps': 10,
        })
        self.assertEqual(set_standard.volume, 1000.0, "Volume should be 100 * 10 = 1000.0")
        # Epley formula: 100 * (1 + 10 / 30) = 133.33
        self.assertAlmostEqual(set_standard.estimated_1rm, 133.33, places=2)

        # Reps > 12 should have estimated_1rm = 0.0 per specification
        set_high_reps = self.env['workout.set'].create({
            'session_id': session.id,
            'exercise_id': self.bench_press.id,
            'weight': 60.0,
            'reps': 15,
        })
        self.assertEqual(set_high_reps.volume, 900.0)
        self.assertEqual(set_high_reps.estimated_1rm, 0.0, "Estimated 1RM must be 0 for reps > 12.")

        # Cardio set
        set_cardio = self.env['workout.set'].create({
            'session_id': session.id,
            'exercise_id': self.running.id,
            'distance_km': 10.0,
            'duration_minutes': 50.0,
        })
        self.assertEqual(set_cardio.volume, 0.0, "Cardio set volume should be 0.0")
        self.assertEqual(set_cardio.estimated_1rm, 0.0, "Cardio set 1RM should be 0.0")
        self.assertEqual(set_cardio.pace_min_per_km, 5.0, "Pace should be 50 / 10 = 5.0 min/km")

    def test_03_constraints(self):
        """Verify data validation constraints on reps, weight, RPE, and body metrics."""
        session = self.env['workout.session'].create({
            'session_type_id': self.session_type_push.id,
            'user_id': self.user.id,
            'date': date(2026, 1, 2),
        })

        with self.assertRaises(ValidationError, msg="Negative reps must raise ValidationError"):
            self.env['workout.set'].create({
                'session_id': session.id,
                'exercise_id': self.bench_press.id,
                'weight': 50.0,
                'reps': -5,
            })

        with self.assertRaises(ValidationError, msg="Negative weight must raise ValidationError"):
            self.env['workout.set'].create({
                'session_id': session.id,
                'exercise_id': self.bench_press.id,
                'weight': -10.0,
                'reps': 5,
            })

        with self.assertRaises(ValidationError, msg="RPE > 10 must raise ValidationError"):
            self.env['workout.set'].create({
                'session_id': session.id,
                'exercise_id': self.bench_press.id,
                'weight': 50.0,
                'reps': 5,
                'rpe': 11.0,
            })

        # Body metric uniqueness per (user, date)
        self.env['workout.body.metric'].create({
            'user_id': self.user.id,
            'date': date(2026, 2, 1),
            'weight_kg': 75.5,
        })
        with self.assertRaises(Exception), self.cr.savepoint(), mute_logger('odoo.sql_db'):
            self.env['workout.body.metric'].create({
                'user_id': self.user.id,
                'date': date(2026, 2, 1),
                'weight_kg': 76.0,
            })

    def test_04_is_pr_progression_edit_and_unlink(self):
        """Verify PR detection across dates, and recomputation upon edit and delete."""
        session_1 = self.env['workout.session'].create({
            'session_type_id': self.session_type_push.id,
            'user_id': self.user.id,
            'date': date(2026, 3, 1),
        })
        session_2 = self.env['workout.session'].create({
            'session_type_id': self.session_type_push.id,
            'user_id': self.user.id,
            'date': date(2026, 3, 5),
        })
        session_3 = self.env['workout.session'].create({
            'session_type_id': self.session_type_push.id,
            'user_id': self.user.id,
            'date': date(2026, 3, 10),
        })

        # Day 1: 80kg x 5 -> 1RM = 93.33
        set_1 = self.env['workout.set'].create({
            'session_id': session_1.id,
            'exercise_id': self.bench_press.id,
            'weight': 80.0,
            'reps': 5,
        })
        self.assertTrue(set_1.is_pr, "First set should be a PR.")

        # Day 2: 70kg x 5 -> 1RM = 81.67 (lower than 93.33)
        set_2 = self.env['workout.set'].create({
            'session_id': session_2.id,
            'exercise_id': self.bench_press.id,
            'weight': 70.0,
            'reps': 5,
        })
        self.assertFalse(set_2.is_pr, "Lower 1RM than earlier record should NOT be a PR.")

        # Day 3: 90kg x 5 -> 1RM = 105.0 (higher than 93.33)
        set_3 = self.env['workout.set'].create({
            'session_id': session_3.id,
            'exercise_id': self.bench_press.id,
            'weight': 90.0,
            'reps': 5,
        })
        self.assertTrue(set_3.is_pr, "Higher 1RM than earlier records must be a PR.")

        # Edit: Increase Day 1 to 100kg x 5 -> 1RM = 116.67
        # Now Day 1 (116.67) is higher than Day 3 (105.0), so Day 3 must no longer be a PR!
        set_1.write({'weight': 100.0})
        self.assertTrue(set_1.is_pr, "Day 1 remains PR with 116.67 1RM.")
        self.assertFalse(set_3.is_pr, "Day 3 (105.0) should no longer be PR because Day 1 is 116.67.")

        # Delete: Unlink Day 1 (116.67)
        # Remaining sets: set_2 (Day 2: 81.67) and set_3 (Day 3: 105.0)
        # set_2 becomes earliest -> PR! set_3 (105.0 > 81.67) -> PR!
        set_1.unlink()
        self.assertTrue(set_2.is_pr, "Set 2 becomes first chronological set, so it should be PR.")
        self.assertTrue(set_3.is_pr, "Set 3 (105.0 > 81.67) should now be PR again.")

    def test_05_session_workflow_and_duplicate(self):
        """Verify session workflow transitions, aggregates, and duplication."""
        session = self.env['workout.session'].create({
            'session_type_id': self.session_type_push.id,
            'user_id': self.user.id,
            'date': date(2026, 4, 1),
        })
        self.assertEqual(session.state, 'draft')
        self.assertFalse(session.start_time)

        set_1 = self.env['workout.set'].create({
            'session_id': session.id,
            'exercise_id': self.bench_press.id,
            'weight': 80.0,
            'reps': 10,
        })
        set_2 = self.env['workout.set'].create({
            'session_id': session.id,
            'exercise_id': self.bench_press.id,
            'weight': 85.0,
            'reps': 8,
        })

        self.assertEqual(session.total_sets, 2)
        self.assertEqual(session.total_reps, 18)
        self.assertEqual(session.total_volume, (80.0 * 10) + (85.0 * 8))
        self.assertEqual(session.exercise_count, 1)

        # Start
        session.action_start()
        self.assertEqual(session.state, 'in_progress')
        self.assertTrue(session.start_time)

        # Finish
        session.action_finish()
        self.assertEqual(session.state, 'done')
        self.assertTrue(session.end_time)

        # Duplicate
        empty_session = self.env['workout.session'].create({
            'session_type_id': self.session_type_push.id,
            'user_id': self.user.id,
            'date': date(2026, 4, 2),
        })
        empty_session.action_duplicate_last_session()
        self.assertEqual(len(empty_session.set_ids), 2, "Duplicate should populate sets from last session.")
