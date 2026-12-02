from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    """Stores per-user daily and weekly targets across LifeOS trackers."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='lifeos_profile',
    )
    daily_calorie_goal = models.PositiveIntegerField(default=2000)
    daily_protein_goal = models.PositiveIntegerField(default=120)
    daily_carbs_goal = models.PositiveIntegerField(default=220)
    daily_fat_goal = models.PositiveIntegerField(default=65)
    daily_workout_minutes_goal = models.PositiveIntegerField(default=45)
    weekly_workout_days_goal = models.PositiveIntegerField(default=5)
    daily_work_tasks_goal = models.PositiveIntegerField(default=5)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f'Profile({self.user.username})'

    @classmethod
    def for_user(cls, user):
        profile, _ = cls.objects.get_or_create(user=user)
        return profile
