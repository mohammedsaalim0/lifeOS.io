from django.urls import path
from . import views

app_name = 'exercise'

urlpatterns = [
    path('', views.exercise_home, name='home'),
    path('api/events/', views.exercise_events_api, name='events_api'),
    path('api/sessions/', views.exercise_summary_api, name='summary_api'),
    path('api/sessions/create/', views.session_create_api, name='session_create_api'),
    path('api/sessions/<int:pk>/update/', views.session_update_api, name='session_update_api'),
    path('api/sessions/<int:pk>/toggle/', views.session_toggle_api, name='session_toggle_api'),
    path('api/sessions/<int:pk>/delete/', views.session_delete_api, name='session_delete_api'),
    path('api/routines/create/', views.routine_create_api, name='routine_create_api'),
    path('api/routines/<int:pk>/update/', views.routine_update_api, name='routine_update_api'),
    path('api/routines/<int:pk>/delete/', views.routine_delete_api, name='routine_delete_api'),
]
