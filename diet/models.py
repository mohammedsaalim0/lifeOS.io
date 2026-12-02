from datetime import time
from django.conf import settings
from django.db import models


class MealEntry(models.Model):
    """Scheduled meal item for the Diet Tracker."""

    MEAL_BREAKFAST = 'breakfast'
    MEAL_LUNCH = 'lunch'
    MEAL_DINNER = 'dinner'
    MEAL_SNACK = 'snack'

    MEAL_CHOICES = [
        (MEAL_BREAKFAST, 'Breakfast'),
        (MEAL_LUNCH, 'Lunch'),
        (MEAL_DINNER, 'Dinner'),
        (MEAL_SNACK, 'Snack'),
    ]

    DEFAULT_MEAL_TIMES = {
        MEAL_BREAKFAST: time(8, 0),
        MEAL_LUNCH: time(13, 0),
        MEAL_SNACK: time(16, 30),
        MEAL_DINNER: time(19, 30),
    }

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='meal_entries',
    )
    title = models.CharField(max_length=150)
    meal_type = models.CharField(max_length=20, choices=MEAL_CHOICES, default=MEAL_BREAKFAST)
    scheduled_date = models.DateField(db_index=True)
    scheduled_time = models.TimeField(null=True, blank=True)
    calories = models.PositiveIntegerField(default=0)
    protein_grams = models.PositiveIntegerField(default=0)
    carbs_grams = models.PositiveIntegerField(default=0)
    fat_grams = models.PositiveIntegerField(default=0)
    notes = models.TextField(blank=True)
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['scheduled_date', 'scheduled_time', 'meal_type', 'id']
        verbose_name_plural = 'Meal entries'

    def __str__(self) -> str:
        return f'{self.get_meal_type_display()}: {self.title} ({self.scheduled_date})'

    def effective_time(self) -> time:
        if self.scheduled_time:
            return self.scheduled_time
        return self.DEFAULT_MEAL_TIMES.get(self.meal_type, time(12, 0))
