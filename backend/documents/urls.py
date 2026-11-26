"""
URL configuration for documents app.
Specific sub-routes MUST be registered before the root DocumentViewSet ('').
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from documents.views import (
    DocumentChunkViewSet,
    DocumentCommentViewSet,
    DocumentViewSet,
    TagViewSet,
)

router = DefaultRouter()
router.register(r'chunks', DocumentChunkViewSet, basename='documentchunk')
router.register(r'tags', TagViewSet, basename='tag')
router.register(r'comments', DocumentCommentViewSet, basename='documentcomment')
router.register(r'', DocumentViewSet, basename='document')

urlpatterns = [
    path('', include(router.urls)),
]
