"""
Views for authentication, workspaces, collections, invitations, activities, and notifications.
"""

from django.contrib.auth import authenticate, get_user_model
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from workspaces.models import (
    ActivityLog,
    Collection,
    Notification,
    UserAIModelConnection,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
)
from workspaces.permissions import (
    get_accessible_workspaces,
    get_user_workspace_role,
    user_has_workspace_role,
)
from workspaces.serializers import (
    ActivityLogSerializer,
    CollectionSerializer,
    InviteMemberSerializer,
    LoginSerializer,
    NotificationSerializer,
    RegisterSerializer,
    UserAIModelConnectionSerializer,
    UserSummarySerializer,
    WorkspaceInvitationSerializer,
    WorkspaceMembershipSerializer,
    WorkspaceSerializer,
)
from workspaces.services import (
    ensure_personal_workspace,
    log_activity,
    notify_users,
)

User = get_user_model()


def _build_auth_payload(user):
    workspace = ensure_personal_workspace(user)
    refresh = RefreshToken.for_user(user)
    return {
        'access': str(refresh.access_token),
        'refresh': str(refresh),
        'user': UserSummarySerializer(user).data,
        'default_workspace_id': workspace.id,
    }


class RegisterView(APIView):
    """Register a new user account and provision a personal workspace."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        # Attach any pending invitations addressed to this user's email
        WorkspaceInvitation.objects.filter(
            email__iexact=user.email,
            status=WorkspaceInvitation.Status.PENDING,
            invited_user__isnull=True,
        ).update(invited_user=user)

        return Response(_build_auth_payload(user), status=status.HTTP_201_CREATED)


class LoginView(APIView):
    """Authenticate with username or email and return JWT tokens."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        identifier = serializer.validated_data['username'].strip()
        password = serializer.validated_data['password']

        user = authenticate(request, username=identifier, password=password)
        if not user and '@' in identifier:
            matched_user = User.objects.filter(email__iexact=identifier).first()
            if matched_user:
                user = authenticate(request, username=matched_user.username, password=password)

        if not user:
            return Response(
                {'error': 'Invalid credentials.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        return Response(_build_auth_payload(user), status=status.HTTP_200_OK)


class DemoLoginView(APIView):
    """Provide instant demo workspace access for evaluation and onboarding."""

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        user, created = User.objects.get_or_create(
            username='demo_user',
            defaults={
                'email': 'demo@knowflow.local',
                'first_name': 'Demo',
                'last_name': 'Analyst',
            },
        )
        if created:
            user.set_unusable_password()
            user.save()
        return Response(_build_auth_payload(user), status=status.HTTP_200_OK)


class CurrentUserView(APIView):
    """Get or update the currently authenticated user's profile."""

    def get(self, request):
        workspace = ensure_personal_workspace(request.user)
        pending_invites = WorkspaceInvitation.objects.filter(
            Q(invited_user=request.user) | Q(email__iexact=request.user.email),
            status=WorkspaceInvitation.Status.PENDING,
        ).select_related('workspace', 'invited_by')

        user_conns = UserAIModelConnection.objects.filter(user=request.user, is_active=True)
        return Response(
            {
                'user': UserSummarySerializer(request.user).data,
                'default_workspace_id': workspace.id,
                'connected_models_count': user_conns.count(),
                'has_default_chat_model': user_conns.exclude(chat_model='').exists(),
                'pending_invitations': WorkspaceInvitationSerializer(
                    pending_invites, many=True
                ).data,
            }
        )

    def patch(self, request):
        serializer = UserSummarySerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({'user': serializer.data})


class UserSearchView(APIView):
    """Search registered users by username or email for workspace invitations."""

    def get(self, request):
        q = request.query_params.get('q', '').strip()
        if len(q) < 2:
            return Response([])
        users = User.objects.filter(
            Q(username__icontains=q) | Q(email__icontains=q)
        ).exclude(id=request.user.id)[:10]
        return Response(UserSummarySerializer(users, many=True).data)


class WorkspaceViewSet(viewsets.ModelViewSet):
    """CRUD and collaboration management for workspaces."""

    serializer_class = WorkspaceSerializer

    def get_queryset(self):
        ensure_personal_workspace(self.request.user)
        return get_accessible_workspaces(self.request.user)

    def perform_create(self, serializer):
        workspace = serializer.save(owner=self.request.user, is_personal=False)
        WorkspaceMembership.objects.create(
            workspace=workspace,
            user=self.request.user,
            role=WorkspaceMembership.Role.OWNER,
        )
        Collection.objects.create(
            workspace=workspace,
            name='General',
            description='Default collection',
            created_by=self.request.user,
        )
        log_activity(
            action_type='WORKSPACE_CREATED',
            workspace=workspace,
            actor=self.request.user,
            target_type='workspace',
            target_id=workspace.id,
            target_title=workspace.name,
        )

    def update(self, request, *args, **kwargs):
        workspace = self.get_object()
        if not user_has_workspace_role(request.user, workspace, WorkspaceMembership.Role.ADMIN):
            return Response(
                {'error': 'Admin or Owner role required to update workspace.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        response = super().update(request, *args, **kwargs)
        log_activity(
            action_type='WORKSPACE_UPDATED',
            workspace=workspace,
            actor=request.user,
            target_type='workspace',
            target_id=workspace.id,
            target_title=workspace.name,
        )
        return response

    def destroy(self, request, *args, **kwargs):
        workspace = self.get_object()
        if workspace.is_personal:
            return Response(
                {'error': 'Personal workspace cannot be deleted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not user_has_workspace_role(request.user, workspace, WorkspaceMembership.Role.OWNER):
            return Response(
                {'error': 'Only workspace owner can delete the workspace.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['get'], url_path='members')
    def members(self, request, pk=None):
        workspace = self.get_object()
        memberships = workspace.memberships.select_related('user', 'invited_by').all()
        return Response(WorkspaceMembershipSerializer(memberships, many=True).data)

    @action(detail=True, methods=['patch', 'delete'], url_path=r'members/(?P<member_id>\d+)')
    def manage_member(self, request, pk=None, member_id=None):
        workspace = self.get_object()
        if not user_has_workspace_role(request.user, workspace, WorkspaceMembership.Role.ADMIN):
            return Response(
                {'error': 'Admin or Owner role required to manage members.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        membership = get_object_or_404(WorkspaceMembership, workspace=workspace, id=member_id)
        if membership.user_id == workspace.owner_id:
            return Response(
                {'error': 'Workspace owner role cannot be modified or removed.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        actor_role = get_user_workspace_role(request.user, workspace)
        if request.method == 'DELETE':
            removed_user = membership.user
            membership.delete()
            log_activity(
                action_type='MEMBER_REMOVED',
                workspace=workspace,
                actor=request.user,
                target_type='user',
                target_id=removed_user.id,
                target_title=removed_user.username,
            )
            return Response(status=status.HTTP_204_NO_CONTENT)

        new_role = request.data.get('role')
        if new_role not in [
            WorkspaceMembership.Role.ADMIN,
            WorkspaceMembership.Role.EDITOR,
            WorkspaceMembership.Role.VIEWER,
        ]:
            return Response({'error': 'Invalid role.'}, status=status.HTTP_400_BAD_REQUEST)

        if new_role == WorkspaceMembership.Role.ADMIN and actor_role != WorkspaceMembership.Role.OWNER:
            return Response(
                {'error': 'Only the owner can assign Admin role.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        old_role = membership.role
        membership.role = new_role
        membership.save()

        log_activity(
            action_type='ROLE_CHANGED',
            workspace=workspace,
            actor=request.user,
            target_type='user',
            target_id=membership.user_id,
            target_title=membership.user.username,
            metadata={'old_role': old_role, 'new_role': new_role},
        )
        notify_users(
            recipients=[membership.user],
            notification_type='ROLE_CHANGED',
            title=f'Role updated in {workspace.name}',
            message=f'Your role was changed from {old_role} to {new_role}.',
            actor=request.user,
            workspace=workspace,
            target_type='workspace',
            target_id=workspace.id,
        )
        return Response(WorkspaceMembershipSerializer(membership).data)

    @action(detail=True, methods=['post'], url_path='invite')
    def invite(self, request, pk=None):
        workspace = self.get_object()
        if not user_has_workspace_role(request.user, workspace, WorkspaceMembership.Role.ADMIN):
            return Response(
                {'error': 'Admin or Owner role required to invite members.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = InviteMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data.get('email', '').strip()
        username = serializer.validated_data.get('username', '').strip()
        role = serializer.validated_data['role']

        target_user = None
        if username:
            target_user = User.objects.filter(username__iexact=username).first()
            if not target_user:
                return Response({'error': 'User not found.'}, status=status.HTTP_404_NOT_FOUND)
            email = email or target_user.email or f"{target_user.username}@local"
        elif email:
            target_user = User.objects.filter(email__iexact=email).first()

        if target_user and WorkspaceMembership.objects.filter(
            workspace=workspace, user=target_user
        ).exists():
            return Response(
                {'error': 'User is already a member of this workspace.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        invitation = WorkspaceInvitation.objects.create(
            workspace=workspace,
            email=email,
            invited_user=target_user,
            role=role,
            invited_by=request.user,
        )

        log_activity(
            action_type='MEMBER_INVITED',
            workspace=workspace,
            actor=request.user,
            target_type='invitation',
            target_id=invitation.id,
            target_title=email,
            metadata={'role': role},
        )
        if target_user:
            notify_users(
                recipients=[target_user],
                notification_type='WORKSPACE_INVITE',
                title=f'Invited to {workspace.name}',
                message=f'{request.user.username} invited you as {role}.',
                actor=request.user,
                workspace=workspace,
                target_type='invitation',
                target_id=invitation.id,
                metadata={'token': str(invitation.token), 'role': role},
            )

        return Response(
            WorkspaceInvitationSerializer(invitation).data,
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['get'], url_path='invitations')
    def invitations(self, request, pk=None):
        workspace = self.get_object()
        invites = workspace.invitations.all()
        return Response(WorkspaceInvitationSerializer(invites, many=True).data)

    @action(detail=True, methods=['get'], url_path='activities')
    def activities(self, request, pk=None):
        workspace = self.get_object()
        limit = int(request.query_params.get('limit', 50))
        logs = workspace.activities.select_related('actor')[:limit]
        return Response(ActivityLogSerializer(logs, many=True).data)

    @action(detail=True, methods=['get', 'post'], url_path='collections')
    def collections(self, request, pk=None):
        workspace = self.get_object()
        if request.method == 'GET':
            cols = workspace.collections.select_related('created_by').all()
            return Response(CollectionSerializer(cols, many=True).data)

        if not user_has_workspace_role(request.user, workspace, WorkspaceMembership.Role.EDITOR):
            return Response(
                {'error': 'Editor role or higher required to create collections.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = CollectionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        name = serializer.validated_data['name'].strip()
        parent = serializer.validated_data.get('parent')
        if Collection.objects.filter(
            workspace=workspace, parent=parent, name__iexact=name
        ).exists():
            return Response(
                {'error': f'Collection "{name}" already exists in this workspace.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        col = serializer.save(workspace=workspace, created_by=request.user, name=name)
        log_activity(
            action_type='COLLECTION_CREATED',
            workspace=workspace,
            actor=request.user,
            target_type='collection',
            target_id=col.id,
            target_title=col.name,
        )
        return Response(CollectionSerializer(col).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['patch', 'delete'], url_path=r'collections/(?P<collection_id>\d+)')
    def manage_collection(self, request, pk=None, collection_id=None):
        workspace = self.get_object()
        if not user_has_workspace_role(request.user, workspace, WorkspaceMembership.Role.EDITOR):
            return Response(
                {'error': 'Editor role or higher required to modify collections.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        col = get_object_or_404(Collection, workspace=workspace, id=collection_id)
        if request.method == 'DELETE':
            col.delete()
            return Response(status=status.HTTP_204_NO_CONTENT)
        serializer = CollectionSerializer(col, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class RespondInvitationView(APIView):
    """Accept or decline a pending workspace invitation by token."""

    def post(self, request, token):
        invitation = get_object_or_404(WorkspaceInvitation, token=token)
        if invitation.status != WorkspaceInvitation.Status.PENDING:
            return Response(
                {'error': f'Invitation is already {invitation.status}.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if invitation.invited_user_id and invitation.invited_user_id != request.user.id:
            return Response({'error': 'Invitation belongs to another user.'}, status=status.HTTP_403_FORBIDDEN)
        if not invitation.invited_user_id and invitation.email.lower() != (request.user.email or '').lower():
            return Response({'error': 'Invitation email does not match your account.'}, status=status.HTTP_403_FORBIDDEN)

        decision = request.data.get('decision', 'accept').lower()
        if decision not in ('accept', 'decline'):
            return Response({'error': 'Decision must be accept or decline.'}, status=status.HTTP_400_BAD_REQUEST)

        invitation.responded_at = timezone.now()
        invitation.invited_user = request.user

        if decision == 'accept':
            invitation.status = WorkspaceInvitation.Status.ACCEPTED
            invitation.save()
            WorkspaceMembership.objects.update_or_create(
                workspace=invitation.workspace,
                user=request.user,
                defaults={
                    'role': invitation.role,
                    'invited_by': invitation.invited_by,
                },
            )
            log_activity(
                action_type='MEMBER_JOINED',
                workspace=invitation.workspace,
                actor=request.user,
                target_type='workspace',
                target_id=invitation.workspace_id,
                target_title=invitation.workspace.name,
                metadata={'role': invitation.role},
            )
            notify_users(
                recipients=[invitation.invited_by],
                notification_type='INVITE_ACCEPTED',
                title=f'{request.user.username} joined {invitation.workspace.name}',
                message=f'Accepted invitation as {invitation.role}.',
                actor=request.user,
                workspace=invitation.workspace,
                target_type='workspace',
                target_id=invitation.workspace_id,
            )
        else:
            invitation.status = WorkspaceInvitation.Status.DECLINED
            invitation.save()

        return Response(WorkspaceInvitationSerializer(invitation).data)


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    """View and manage user notifications."""

    serializer_class = NotificationSerializer

    def get_queryset(self):
        qs = Notification.objects.filter(recipient=self.request.user).select_related(
            'actor', 'workspace'
        )
        unread_only = self.request.query_params.get('unread')
        if unread_only and unread_only.lower() == 'true':
            qs = qs.filter(is_read=False)
        return qs

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        unread_count = Notification.objects.filter(recipient=request.user, is_read=False).count()
        page = self.paginate_queryset(queryset)
        if page is not None:
            serializer = self.get_serializer(page, many=True)
            response = self.get_paginated_response(serializer.data)
            response.data['unread_count'] = unread_count
            return response
        serializer = self.get_serializer(queryset, many=True)
        return Response({'results': serializer.data, 'unread_count': unread_count})

    @action(detail=True, methods=['post'], url_path='read')
    def mark_read(self, request, pk=None):
        notification = self.get_object()
        notification.is_read = True
        notification.save(update_fields=['is_read'])
        return Response(NotificationSerializer(notification).data)

    @action(detail=False, methods=['post'], url_path='mark-all-read')
    def mark_all_read(self, request):
        updated = Notification.objects.filter(recipient=request.user, is_read=False).update(
            is_read=True
        )
        return Response({'marked_read': updated})


class UserAIModelConnectionViewSet(viewsets.ModelViewSet):
    """Per-user AI provider model connections (strictly scoped to request.user)."""

    serializer_class = UserAIModelConnectionSerializer

    def get_queryset(self):
        return UserAIModelConnection.objects.filter(user=self.request.user)

    @action(detail=False, methods=['get'], url_path='catalog')
    def catalog(self, request):
        """Return supported AI providers and recommended models."""
        from django.conf import settings
        from rag.providers import PROVIDER_CATALOG

        return Response(
            {
                'providers': PROVIDER_CATALOG,
                'allow_system_fallback': bool(
                    getattr(settings, 'ALLOW_SYSTEM_AI_FALLBACK', True)
                    and getattr(settings, 'GOOGLE_API_KEY', '')
                ),
            }
        )

    @action(detail=True, methods=['post'], url_path='test')
    def test_connection(self, request, pk=None):
        """Test connectivity of a specific user AI model connection."""
        from rag.providers import test_ai_connection

        conn = self.get_object()
        result = test_ai_connection(conn)
        return Response(
            {
                'test': result,
                'connection': UserAIModelConnectionSerializer(conn).data,
            },
            status=status.HTTP_200_OK if result['status'] == 'ok' else status.HTTP_400_BAD_REQUEST,
        )

    @action(detail=True, methods=['post'], url_path='set-default')
    def set_default(self, request, pk=None):
        """Mark a connection as default for chat and/or embedding."""
        conn = self.get_object()
        set_chat = request.data.get('is_default_chat')
        set_emb = request.data.get('is_default_embedding')

        if set_chat is None and set_emb is None:
            set_chat = bool(conn.chat_model)
            set_emb = bool(conn.embedding_model)

        if set_chat:
            if not conn.chat_model:
                return Response(
                    {'error': 'This connection has no chat model configured.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            UserAIModelConnection.objects.filter(user=request.user).update(is_default_chat=False)
            conn.is_default_chat = True

        if set_emb:
            if not conn.embedding_model:
                return Response(
                    {'error': 'This connection has no embedding model configured.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            UserAIModelConnection.objects.filter(user=request.user).update(
                is_default_embedding=False
            )
            conn.is_default_embedding = True

        conn.save()
        return Response(UserAIModelConnectionSerializer(conn).data)
