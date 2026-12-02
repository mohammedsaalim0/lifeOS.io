from django.contrib import admin
from .models import MealEntry


@admin.register(MealEntry)
class MealEntryAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'meal_type', 'scheduled_date', 'calories', 'is_completed')
    list_filter = ('meal_type', 'is_completed', 'scheduled_date')
    search_fields = ('title', 'notes', 'user__username')
