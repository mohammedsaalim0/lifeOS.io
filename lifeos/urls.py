from django.contrib import admin
from django.http import HttpResponse
from django.urls import include, path


def favicon_view(_request):
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
        '<rect width="32" height="32" rx="8" fill="#4f46e5"/>'
        '<path d="M9 17l5 5 9-11" stroke="#fff" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/>'
        '</svg>'
    )
    resp = HttpResponse(svg, content_type='image/svg+xml')
    resp['Cache-Control'] = 'public, max-age=86400'
    return resp


urlpatterns = [
    path('favicon.ico', favicon_view, name='favicon'),
    path('admin/', admin.site.urls),
    path('accounts/', include('accounts.urls')),
    path('diet/', include('diet.urls')),
    path('exercise/', include('exercise.urls')),
    path('work/', include('work.urls')),
    path('', include('core.urls')),
]
