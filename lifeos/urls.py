from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('diet/', include('diet.urls')),
    path('exercise/', include('exercise.urls')),
    path('work/', include('work.urls')),
    path('', include('core.urls')),
]
