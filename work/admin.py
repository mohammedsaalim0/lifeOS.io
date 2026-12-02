from django.contrib import admin
from .models import WorkTask


@admin.register(WorkTask)
class WorkTaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'user', 'priority', 'scheduled_date', 'deadline', 'is_completed')
    list_filter = ('priority', 'is_completed', 'scheduled_date', 'category')
    search_fields = ('title', 'description', 'category', 'user__username')
