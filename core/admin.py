from django.contrib import admin
from .models import DailyRecord


@admin.register(DailyRecord)
class DailyRecordAdmin(admin.ModelAdmin):
    list_display = ('user', 'record_date', 'overall_percentage', 'overall_completed', 'overall_total', 'updated_at')
    list_filter = ('record_date',)
    search_fields = ('user__username', 'reflection_note')
