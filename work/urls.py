from django.urls import path
from . import views

app_name = 'work'

urlpatterns = [
    path('', views.work_home, name='home'),
    path('api/events/', views.work_events_api, name='events_api'),
    path('api/tasks/', views.work_summary_api, name='summary_api'),
    path('api/tasks/create/', views.task_create_api, name='create_api'),
    path('api/tasks/<int:pk>/update/', views.task_update_api, name='update_api'),
    path('api/tasks/<int:pk>/toggle/', views.task_toggle_api, name='toggle_api'),
    path('api/tasks/<int:pk>/delete/', views.task_delete_api, name='delete_api'),
]
