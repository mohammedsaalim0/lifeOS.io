from django.urls import path
from . import views

app_name = 'core'

urlpatterns = [
    path('', views.dashboard_view, name='dashboard'),
    path('api/dashboard/', views.dashboard_stats_api, name='dashboard_api'),
    path('records/', views.daily_records_view, name='daily_records'),
    path('api/records/', views.daily_records_api, name='daily_records_api'),
    path('api/records/note/', views.save_daily_note_api, name='save_daily_note_api'),
    path('records/download/', views.download_daily_report, name='download_daily_report'),
    path('chat/', views.chat_view, name='chat'),
    path('api/chat/', views.chat_history_api, name='chat_history_api'),
    path('api/chat/send/', views.chat_send_api, name='chat_send_api'),
    path('api/chat/clear/', views.chat_clear_api, name='chat_clear_api'),
    path('api/chat/settings/', views.chat_settings_api, name='chat_settings_api'),
]
