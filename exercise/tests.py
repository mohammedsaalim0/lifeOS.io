import json
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from exercise.models import ExerciseSession, WorkoutRoutine

User = get_user_model()


class ExerciseTrackerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='runner', password='Password123!')
        self.client.force_login(self.user)

    def test_routine_and_session_lifecycle(self):
        r_resp = self.client.post(
            reverse('exercise:routine_create_api'),
            data=json.dumps({
                'name': 'Leg Day Strength',
                'category': 'strength',
                'intensity': 'high',
                'default_duration_minutes': 50,
                'estimated_calories': 400,
                'exercises_description': 'Squats 4x8, RDL 3x10',
            }),
            content_type='application/json',
        )
        self.assertEqual(r_resp.status_code, 201)
        routine_id = r_resp.json()['routine']['id']

        s_resp = self.client.post(
            reverse('exercise:session_create_api'),
            data=json.dumps({
                'routine_id': routine_id,
                'scheduled_date': '2026-12-02',
                'scheduled_time': '07:30',
            }),
            content_type='application/json',
        )
        self.assertEqual(s_resp.status_code, 201)
        session = s_resp.json()['session']
        self.assertEqual(session['title'], 'Leg Day Strength')
        self.assertEqual(session['duration_minutes'], 50)

        # Toggle completed and check duration summary
        self.client.post(reverse('exercise:session_toggle_api', args=[session['id']]))
        summary = self.client.get(reverse('exercise:summary_api'), {
            'period': 'daily',
            'date': '2026-12-02',
        }).json()
        self.assertEqual(summary['stats']['completed'], 1)
        self.assertEqual(summary['stats']['duration_completed'], 50)
        self.assertEqual(summary['stats']['percentage'], 100.0)

        # Reschedule via update
        upd = self.client.post(
            reverse('exercise:session_update_api', args=[session['id']]),
            data=json.dumps({'scheduled_date': '2026-12-03'}),
            content_type='application/json',
        )
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(ExerciseSession.objects.get(pk=session['id']).scheduled_date.isoformat(), '2026-12-03')
        self.assertTrue(WorkoutRoutine.objects.filter(pk=routine_id).exists())
