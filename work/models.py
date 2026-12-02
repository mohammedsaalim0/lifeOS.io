from datetime import time
from django.conf import settings
from django.db import models
from django.utils import timezone


class WorkTask(models.Model):
    """Scheduled task for the Work Manager."""

    PRIORITY_LOW = 'low'
    PRIORITY_MEDIUM = 'medium'
    PRIORITY_HIGH = 'high'
    PRIORITY_URGENT = 'urgent'

    PRIORITY_CHOICES = [
        (PRIORITY_LOW, 'Low'),
        (PRIORITY_MEDIUM, 'Medium'),
        (PRIORITY_HIGH, 'High'),
        (PRIORITY_URGENT, 'Urgent'),
    ]

    STATUS_PENDING = 'pending'
    STATUS_COMPLETED = 'completed'
    STATUS_OVERDUE = 'overdue'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='work_tasks',
    )
    title = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=60, default='General', blank=True)
    priority = models.CharField(max_length=15, choices=PRIORITY_CHOICES, default=PRIORITY_MEDIUM)
    scheduled_date = models.DateField(db_index=True)
    scheduled_time = models.TimeField(null=True, blank=True)
    deadline = models.DateTimeField(null=True, blank=True)
    reminder_at = models.DateTimeField(null=True, blank=True)
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['is_completed', 'scheduled_date', 'scheduled_time', '-id']

    def __str__(self) -> str:
        return f'{self.title} ({self.scheduled_date})'

    def effective_time(self) -> time:
        return self.scheduled_time or time(9, 0)

    def get_status(self, now=None) -> str:
        if self.is_completed:
            return self.STATUS_COMPLETED
        current_now = now or timezone.now()
        today = timezone.localdate(current_now)
        if self.deadline is not None:
            if self.deadline < current_now:
                return self.STATUS_OVERDUE
            return self.STATUS_PENDING
        if self.scheduled_date < today:
            return self.STATUS_OVERDUE
        return self.STATUS_PENDING

    @property
    def status(self) -> str:
        return self.get_status()

    @property
    def is_overdue(self) -> bool:
        return self.get_status() == self.STATUS_OVERDUE

    @property
    def is_reminder_due(self) -> bool:
        if self.is_completed or self.reminder_at is None:
            return False
        return self.reminder_at <= timezone.now()
