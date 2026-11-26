"""
URL configuration for AI-Powered Knowledge Management Platform.
Exposes both /api/... (backward compatibility) and /api/v1/... endpoints.
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

api_patterns = [
    path('', include('workspaces.urls')),
    path('documents/', include('documents.urls')),
    path('chat/', include('chat.urls')),
    path('knowledge/', include('knowledge.urls')),
    path('evaluation/', include('evaluation.urls')),
]

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/', include(api_patterns)),
    path('api/v1/', include(api_patterns)),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
