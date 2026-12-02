from datetime import time
from django.conf import settings
from django.db import models


class WorkoutRoutine(models.Model):
    """Reusable workout routine template owned by a user."""

    CATEGORY_STRENGTH = 'strength'
    CATEGORY_CARDIO = 'cardio'
    CATEGORY_FLEXIBILITY = 'flexibility'
    CATEGORY_HIIT = 'hiit'
    CATEGORY_SPORTS = 'sports'
    CATEGORY_OTHER = 'other'

    CATEGORY_CHOICES = [
        (CATEGORY_STRENGTH, 'Strength'),
        (CATEGORY_CARDIO, 'Cardio'),
        (CATEGORY_FLEXIBILITY, 'Flexibility & Mobility'),
        (CATEGORY_HIIT, 'HIIT'),
        (CATEGORY_SPORTS, 'Sports'),
        (CATEGORY_OTHER, 'Other'),
    ]

    INTENSITY_LOW = 'low'
    INTENSITY_MODERATE = 'moderate'
    INTENSITY_HIGH = 'high'

    INTENSITY_CHOICES = [
        (INTENSITY_LOW, 'Low'),
        (INTENSITY_MODERATE, 'Moderate'),
        (INTENSITY_HIGH, 'High'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='workout_routines',
    )
    name = models.CharField(max_length=150)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default=CATEGORY_STRENGTH)
    default_duration_minutes = models.PositiveIntegerField(default=45)
    estimated_calories = models.PositiveIntegerField(default=300)
    intensity = models.CharField(max_length=20, choices=INTENSITY_CHOICES, default=INTENSITY_MODERATE)
    exercises_description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name', 'id']

    def __str__(self) -> str:
        return f'{self.name} ({self.get_category_display()})'


class ExerciseSession(models.Model):
    """Scheduled or logged exercise session on an exact date."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='exercise_sessions',
    )
    routine = models.ForeignKey(
        WorkoutRoutine,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='sessions',
    )
    title = models.CharField(max_length=150)
    category = models.CharField(
        max_length=20,
        choices=WorkoutRoutine.CATEGORY_CHOICES,
        default=WorkoutRoutine.CATEGORY_STRENGTH,
    )
    scheduled_date = models.DateField(db_index=True)
    scheduled_time = models.TimeField(null=True, blank=True)
    duration_minutes = models.PositiveIntegerField(default=30)
    calories_burned = models.PositiveIntegerField(default=0)
    intensity = models.CharField(
        max_length=20,
        choices=WorkoutRoutine.INTENSITY_CHOICES,
        default=WorkoutRoutine.INTENSITY_MODERATE,
    )
    notes = models.TextField(blank=True)
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['scheduled_date', 'scheduled_time', 'id']

    def __str__(self) -> str:
        return f'{self.title} ({self.scheduled_date})'

    def effective_time(self) -> time:
        return self.scheduled_time or time(7, 0)
