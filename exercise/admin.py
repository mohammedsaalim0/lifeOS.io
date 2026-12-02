from django.contrib import admin
from .models import ExerciseSession, WorkoutRoutine


@admin.register(WorkoutRoutine)
class WorkoutRoutineAdmin(admin.ModelAdmin):
    list_display = ('name', 'user', 'category', 'default_duration_minutes', 'intensity')
    list_filter = ('category', 'intensity')
    search_fields = ('name', 'exercises_description', 'user__username')


@admin.register(ExerciseSession)
class ExerciseSessionAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'category', 'scheduled_date', 'duration_minutes', 'is_completed')
    list_filter = ('category', 'intensity', 'is_completed', 'scheduled_date')
    search_fields = ('title', 'notes', 'user__username')
