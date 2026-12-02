import json
from datetime import date
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from diet.models import MealEntry

User = get_user_model()


class DietTrackerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='alice', password='Password123!')
        self.other = User.objects.create_user(username='bob', password='Password123!')
        self.client.force_login(self.user)

    def test_create_toggle_filter_and_delete_meal(self):
        create_url = reverse('diet:create_api')
        resp = self.client.post(
            create_url,
            data=json.dumps({
                'title': 'Avocado Toast',
                'meal_type': 'breakfast',
                'scheduled_date': '2026-12-02',
                'scheduled_time': '08:15',
                'calories': 450,
                'protein_grams': 18,
                'carbs_grams': 42,
                'fat_grams': 22,
            }),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 201)
        meal_id = resp.json()['entry']['id']

        # Create a second meal (lunch)
        resp2 = self.client.post(
            create_url,
            data=json.dumps({
                'title': 'Salmon Bowl',
                'meal_type': 'lunch',
                'scheduled_date': '2026-12-02',
                'calories': 650,
            }),
            content_type='application/json',
        )
        self.assertEqual(resp2.status_code, 201)

        # Toggle first meal completed -> 50% completion
        toggle_resp = self.client.post(reverse('diet:toggle_api', args=[meal_id]))
        self.assertEqual(toggle_resp.status_code, 200)
        self.assertTrue(toggle_resp.json()['entry']['is_completed'])

        summary = self.client.get(reverse('diet:summary_api'), {
            'period': 'daily',
            'date': '2026-12-02',
        })
        self.assertEqual(summary.status_code, 200)
        data = summary.json()
        self.assertEqual(data['stats']['total'], 2)
        self.assertEqual(data['stats']['completed'], 1)
        self.assertEqual(data['stats']['percentage'], 50.0)
        self.assertEqual(data['stats']['calories_completed'], 450)

        # Calendar events filter
        events = self.client.get(reverse('diet:events_api'), {
            'start': '2026-12-01',
            'end': '2026-12-05',
            'meal_type': 'breakfast',
        })
        self.assertEqual(events.status_code, 200)
        self.assertEqual(len(events.json()), 1)

        # Other user cannot toggle or delete Alice's meal
        self.client.force_login(self.other)
        forbidden_toggle = self.client.post(reverse('diet:toggle_api', args=[meal_id]))
        self.assertEqual(forbidden_toggle.status_code, 404)

        # Alice deletes meal
        self.client.force_login(self.user)
        del_resp = self.client.post(reverse('diet:delete_api', args=[meal_id]))
        self.assertEqual(del_resp.status_code, 200)
        self.assertFalse(MealEntry.objects.filter(pk=meal_id).exists())
