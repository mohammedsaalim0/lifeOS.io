from django.contrib import admin
from .models import UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = (
        'user',
        'daily_calorie_goal',
        'daily_workout_minutes_goal',
        'daily_work_tasks_goal',
    )
