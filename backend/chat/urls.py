"""
URL configuration for chat app.
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from chat.views import ChatMessageViewSet, ChatSessionViewSet, SharedSessionView

router = DefaultRouter()
router.register(r'sessions', ChatSessionViewSet, basename='chatsession')
router.register(r'messages', ChatMessageViewSet, basename='chatmessage')

urlpatterns = [
    path('shared/<uuid:share_token>/', SharedSessionView.as_view(), name='shared-chat-session'),
    path('', include(router.urls)),
]
