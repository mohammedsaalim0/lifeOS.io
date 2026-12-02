from django.contrib import admin
from .models import ChatMessage, DailyRecord


@admin.register(DailyRecord)
class DailyRecordAdmin(admin.ModelAdmin):
    list_display = ('user', 'record_date', 'overall_percentage', 'overall_completed', 'overall_total', 'updated_at')
    list_filter = ('record_date',)
    search_fields = ('user__username', 'reflection_note')


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'model_name', 'source', 'is_voice', 'created_at')
    list_filter = ('role', 'source', 'is_voice')
    search_fields = ('user__username', 'content')
