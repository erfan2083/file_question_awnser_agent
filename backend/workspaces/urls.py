"""
URL configuration for auth, workspaces, invitations, and notifications.
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from workspaces.views import (
    CurrentUserView,
    DemoLoginView,
    LoginView,
    NotificationViewSet,
    RegisterView,
    RespondInvitationView,
    UserAIModelConnectionViewSet,
    UserSearchView,
    WorkspaceViewSet,
)

router = DefaultRouter()
router.register(r'workspaces', WorkspaceViewSet, basename='workspace')
router.register(r'notifications', NotificationViewSet, basename='notification')
router.register(r'ai-models', UserAIModelConnectionViewSet, basename='aimodel')

urlpatterns = [
    path('auth/register/', RegisterView.as_view(), name='auth-register'),
    path('auth/login/', LoginView.as_view(), name='auth-login'),
    path('auth/refresh/', TokenRefreshView.as_view(), name='auth-refresh'),
    path('auth/demo/', DemoLoginView.as_view(), name='auth-demo'),
    path('auth/me/', CurrentUserView.as_view(), name='auth-me'),
    path('auth/users/search/', UserSearchView.as_view(), name='auth-user-search'),
    path('invitations/<uuid:token>/respond/', RespondInvitationView.as_view(), name='invitation-respond'),
    path('', include(router.urls)),
]
