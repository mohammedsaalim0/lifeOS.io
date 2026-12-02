from django.conf import settings
from django.db import models


class DailyRecord(models.Model):
    """Persistent per-day performance snapshot and reflection record."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='daily_records',
    )
    record_date = models.DateField(db_index=True)

    overall_total = models.PositiveIntegerField(default=0)
    overall_completed = models.PositiveIntegerField(default=0)
    overall_percentage = models.FloatField(default=0.0)

    diet_total = models.PositiveIntegerField(default=0)
    diet_completed = models.PositiveIntegerField(default=0)
    diet_percentage = models.FloatField(default=0.0)
    calories_consumed = models.PositiveIntegerField(default=0)

    exercise_total = models.PositiveIntegerField(default=0)
    exercise_completed = models.PositiveIntegerField(default=0)
    exercise_percentage = models.FloatField(default=0.0)
    workout_minutes = models.PositiveIntegerField(default=0)

    work_total = models.PositiveIntegerField(default=0)
    work_completed = models.PositiveIntegerField(default=0)
    work_overdue = models.PositiveIntegerField(default=0)
    work_percentage = models.FloatField(default=0.0)

    missed_items = models.JSONField(default=list, blank=True)
    reflection_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-record_date', '-id']
        constraints = [
            models.UniqueConstraint(fields=['user', 'record_date'], name='unique_user_daily_record'),
        ]

    def __str__(self) -> str:
        return f'{self.user.username} - {self.record_date} ({self.overall_percentage}%)'


class ChatMessage(models.Model):
    """Stores per-user conversation history with LifeOS AI assistant."""

    ROLE_USER = 'user'
    ROLE_ASSISTANT = 'assistant'
    ROLE_CHOICES = [
        (ROLE_USER, 'User'),
        (ROLE_ASSISTANT, 'Assistant'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='lifeos_chat_messages',
    )
    role = models.CharField(max_length=15, choices=ROLE_CHOICES)
    content = models.TextField()
    model_name = models.CharField(max_length=80, blank=True, default='')
    source = models.CharField(max_length=30, blank=True, default='ollama')
    is_voice = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self) -> str:
        return f'{self.user.username} [{self.role}]: {self.content[:40]}'

