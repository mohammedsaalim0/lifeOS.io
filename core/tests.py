import json
from datetime import date
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import ChatMessage, DailyRecord
from diet.models import MealEntry
from exercise.models import ExerciseSession
from work.models import WorkTask

User = get_user_model()


class CoreDashboardAndAuthTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='dashuser', password='Password123!')

    def test_auth_required_for_pages_and_apis(self):
        for name in ('core:dashboard', 'diet:home', 'exercise:home', 'work:home'):
            resp = self.client.get(reverse(name))
            self.assertEqual(resp.status_code, 302)
            self.assertIn('/accounts/login/', resp['Location'])

    def test_overall_completion_percentage_across_all_sections(self):
        self.client.force_login(self.user)
        target = date(2026, 12, 2)

        # 2 meals (1 completed), 1 workout (1 completed), 1 task (0 completed) -> 2 / 4 = 50.0%
        MealEntry.objects.create(user=self.user, title='Eggs', meal_type='breakfast', scheduled_date=target, is_completed=True)
        MealEntry.objects.create(user=self.user, title='Salad', meal_type='lunch', scheduled_date=target, is_completed=False)
        ExerciseSession.objects.create(user=self.user, title='Run', scheduled_date=target, duration_minutes=30, is_completed=True)
        WorkTask.objects.create(user=self.user, title='Code review', scheduled_date=target, is_completed=False)

        resp = self.client.get(reverse('core:dashboard_api'), {
            'period': 'daily',
            'date': target.isoformat(),
            'granularity': 'weekly',
        })
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['stats']['overall']['total'], 4)
        self.assertEqual(data['stats']['overall']['completed'], 2)
        self.assertEqual(data['stats']['overall']['percentage'], 50.0)
        self.assertEqual(len(data['agenda']), 4)
        self.assertEqual(len(data['series']), 6)

    def test_register_and_pages_render_with_no_sample_data(self):
        reg_resp = self.client.post(reverse('accounts:register'), {
            'username': 'newuser',
            'email': 'newuser@example.com',
            'password1': 'StrongPass!234',
            'password2': 'StrongPass!234',
        })
        self.assertEqual(reg_resp.status_code, 302)

        for url_name, expected_text in (
            ('core:dashboard', 'Overall Productivity Dashboard'),
            ('core:daily_records', 'Per Day Record'),
            ('core:chat', 'Chat with LifeOS'),
            ('diet:home', 'Diet Tracker'),
            ('exercise:home', 'Exercise Tracker'),
            ('work:home', 'Work Manager'),
            ('accounts:settings', 'Personal Goals'),
        ):
            page = self.client.get(reverse(url_name))
            self.assertEqual(page.status_code, 200)
            self.assertContains(page, expected_text)

        for api_name in (
            'core:dashboard_api',
            'core:daily_records_api',
            'core:chat_history_api',
            'diet:summary_api',
            'diet:events_api',
            'exercise:summary_api',
            'exercise:events_api',
            'work:summary_api',
            'work:events_api',
        ):
            resp = self.client.get(reverse(api_name))
            self.assertEqual(resp.status_code, 200)
            self.assertIn('no-store', resp['Cache-Control'])

    def test_per_day_record_persistence_missed_items_and_report_download(self):
        self.client.force_login(self.user)
        past_day = date(2026, 11, 28)

        MealEntry.objects.create(user=self.user, title='Oatmeal', meal_type='breakfast', scheduled_date=past_day, is_completed=True)
        MealEntry.objects.create(user=self.user, title='Missed Snack', meal_type='snack', scheduled_date=past_day, is_completed=False)
        ExerciseSession.objects.create(user=self.user, title='Missed Yoga', scheduled_date=past_day, duration_minutes=20, is_completed=False)
        WorkTask.objects.create(user=self.user, title='Ship report', scheduled_date=past_day, is_completed=True)

        # Save reflection note
        note_resp = self.client.post(
            reverse('core:save_daily_note_api'),
            data=json.dumps({'date': past_day.isoformat(), 'reflection_note': 'Solid morning, skipped afternoon snack & yoga.'}),
            content_type='application/json',
        )
        self.assertEqual(note_resp.status_code, 200)

        # Fetch Per Day Record API
        rec_resp = self.client.get(reverse('core:daily_records_api'), {'date': past_day.isoformat()})
        self.assertEqual(rec_resp.status_code, 200)
        payload = rec_resp.json()
        self.assertEqual(payload['selected']['stats']['overall']['percentage'], 50.0)
        self.assertEqual(len(payload['selected']['missed_items']), 2)
        self.assertEqual(payload['selected']['reflection_note'], 'Solid morning, skipped afternoon snack & yoga.')
        self.assertTrue(DailyRecord.objects.filter(user=self.user, record_date=past_day).exists())

        # Download report contains completion rate, missed items, and SVG statistic bar graphs
        dl_resp = self.client.get(reverse('core:download_daily_report'), {'date': past_day.isoformat()})
        self.assertEqual(dl_resp.status_code, 200)
        self.assertIn('attachment; filename="lifeos-daily-report-2026-11-28.html"', dl_resp['Content-Disposition'])
        body = dl_resp.content.decode('utf-8')
        self.assertIn('50.0%', body)
        self.assertIn('Missed Snack', body)
        self.assertIn('Missed Yoga', body)
        self.assertIn('Statistic Bars', body)
        self.assertIn('<svg', body)

    def test_chat_with_lifeos_and_voice_mode(self):
        from django.utils import timezone
        self.client.force_login(self.user)
        today = timezone.localdate()
        MealEntry.objects.create(user=self.user, title='Missed Dinner', meal_type='dinner', scheduled_date=today, is_completed=False)

        with self.settings(OLLAMA_API_KEY=''):
            resp = self.client.post(
                reverse('core:chat_send_api'),
                data=json.dumps({
                    'message': 'What did I miss today?',
                    'voice_mode': True,
                }),
                content_type='application/json',
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['user_message']['is_voice'])
        self.assertTrue(data['assistant_message']['is_voice'])
        self.assertIn('Missed Dinner', data['assistant_message']['content'])
        self.assertEqual(ChatMessage.objects.filter(user=self.user).count(), 2)

        clr = self.client.post(reverse('core:chat_clear_api'))
        self.assertEqual(clr.status_code, 200)
        self.assertEqual(ChatMessage.objects.filter(user=self.user).count(), 0)

        # Test meal suggestions & task prioritization & AI settings endpoint
        WorkTask.objects.create(user=self.user, title='Deploy API patch', priority='urgent', scheduled_date=today, is_completed=False)
        with self.settings(OLLAMA_API_KEY=''):
            prio_resp = self.client.post(
                reverse('core:chat_send_api'),
                data=json.dumps({'message': 'What should I do next?'}),
                content_type='application/json',
            )
            self.assertEqual(prio_resp.status_code, 200)
            self.assertIn('Deploy API patch', prio_resp.json()['assistant_message']['content'])

            meal_resp = self.client.post(
                reverse('core:chat_send_api'),
                data=json.dumps({'message': 'What should I eat for dinner?'}),
                content_type='application/json',
            )
            self.assertEqual(meal_resp.status_code, 200)
            self.assertIn('kcal', meal_resp.json()['assistant_message']['content'])

        settings_resp = self.client.post(
            reverse('core:chat_settings_api'),
            data=json.dumps({'ai_provider': 'gemini', 'ai_model': 'gemini-2.5-flash'}),
            content_type='application/json',
        )
        self.assertEqual(settings_resp.status_code, 200)
        self.assertEqual(settings_resp.json()['ai_provider'], 'gemini')


