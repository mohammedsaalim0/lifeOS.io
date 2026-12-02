from django.urls import path
from . import views

app_name = 'diet'

urlpatterns = [
    path('', views.diet_home, name='home'),
    path('api/events/', views.meal_events_api, name='events_api'),
    path('api/entries/', views.meal_summary_api, name='summary_api'),
    path('api/entries/create/', views.meal_create_api, name='create_api'),
    path('api/entries/<int:pk>/update/', views.meal_update_api, name='update_api'),
    path('api/entries/<int:pk>/toggle/', views.meal_toggle_api, name='toggle_api'),
    path('api/entries/<int:pk>/delete/', views.meal_delete_api, name='delete_api'),
    path('api/goals/', views.diet_goals_api, name='goals_api'),
]
