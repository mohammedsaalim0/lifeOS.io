import json
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from work.models import WorkTask

User = get_user_model()


class WorkManagerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='pm', password='Password123!')
        self.client.force_login(self.user)

    def test_task_statuses_overdue_and_filtering(self):
        today = timezone.localdate()
        yesterday = today - timedelta(days=1)

        # Overdue task (past scheduled date & past deadline)
        r1 = self.client.post(
            reverse('work:create_api'),
            data=json.dumps({
                'title': 'Submit compliance report',
                'category': 'Ops',
                'priority': 'urgent',
                'scheduled_date': yesterday.isoformat(),
                'deadline': f'{yesterday.isoformat()}T10:00',
                'reminder_at': f'{yesterday.isoformat()}T09:00',
            }),
            content_type='application/json',
        )
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r1.json()['task']['status'], 'overdue')
        self.assertTrue(r1.json()['task']['is_reminder_due'])

        # Pending task today
        r2 = self.client.post(
            reverse('work:create_api'),
            data=json.dumps({
                'title': 'Sprint planning',
                'category': 'Engineering',
                'priority': 'high',
                'scheduled_date': today.isoformat(),
            }),
            content_type='application/json',
        )
        self.assertEqual(r2.status_code, 201)
        t2_id = r2.json()['task']['id']

        # Toggle t2 completed
        self.client.post(reverse('work:toggle_api', args=[t2_id]))

        summary = self.client.get(reverse('work:summary_api'), {'period': 'all', 'date': today.isoformat()}).json()
        self.assertEqual(summary['stats']['total'], 2)
        self.assertEqual(summary['stats']['completed'], 1)
        self.assertEqual(summary['stats']['overdue'], 1)
        self.assertEqual(summary['stats']['pending'], 0)
        self.assertEqual(summary['stats']['percentage'], 50.0)
        self.assertEqual(len(summary['due_reminders']), 1)

        # Search & status filter
        filtered = self.client.get(reverse('work:summary_api'), {
            'period': 'all',
            'status': 'overdue',
            'q': 'compliance',
        }).json()
        self.assertEqual(len(filtered['tasks']), 1)
        self.assertEqual(WorkTask.objects.count(), 2)
