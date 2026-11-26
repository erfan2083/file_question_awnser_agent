"""
Role-based access control and workspace scoping helpers.
"""

from typing import Optional
from django.db.models import Q, QuerySet

from workspaces.models import Workspace, WorkspaceMembership

ROLE_LEVELS = {
    WorkspaceMembership.Role.VIEWER: 1,
    WorkspaceMembership.Role.EDITOR: 2,
    WorkspaceMembership.Role.ADMIN: 3,
    WorkspaceMembership.Role.OWNER: 4,
}


def get_user_workspace_role(user, workspace: Optional[Workspace]) -> Optional[str]:
    """Return user's role in workspace, or None if not a member."""
    if not user or not user.is_authenticated or not workspace:
        return None
    if workspace.owner_id == user.id:
        return WorkspaceMembership.Role.OWNER
    membership = WorkspaceMembership.objects.filter(
        workspace=workspace,
        user=user,
    ).values_list('role', flat=True).first()
    return membership


def user_has_workspace_role(
    user,
    workspace: Optional[Workspace],
    min_role: str = WorkspaceMembership.Role.VIEWER,
) -> bool:
    """Check if user has at least `min_role` in `workspace`."""
    if not user or not user.is_authenticated or not workspace:
        return False
    if getattr(user, 'is_superuser', False):
        return True
    role = get_user_workspace_role(user, workspace)
    if not role:
        return False
    return ROLE_LEVELS.get(role, 0) >= ROLE_LEVELS.get(min_role, 1)


def get_accessible_workspaces(user) -> QuerySet:
    """Return all workspaces where user is owner or member."""
    if not user or not user.is_authenticated:
        return Workspace.objects.none()
    return Workspace.objects.filter(
        Q(owner=user) | Q(memberships__user=user)
    ).distinct()


def get_accessible_documents(user, workspace_id: Optional[int] = None) -> QuerySet:
    """Return documents the user is authorized to access."""
    from documents.models import Document

    if not user or not user.is_authenticated:
        return Document.objects.none()

    accessible_ws_ids = get_accessible_workspaces(user).values_list('id', flat=True)
    qs = Document.objects.filter(
        Q(workspace_id__in=accessible_ws_ids)
        | Q(workspace__isnull=True, uploaded_by=user)
        | Q(workspace__isnull=True, uploaded_by__isnull=True)
    ).distinct()

    if workspace_id is not None:
        qs = qs.filter(workspace_id=workspace_id)

    return qs


def get_accessible_sessions(user, workspace_id: Optional[int] = None) -> QuerySet:
    """Return chat sessions the user is authorized to view."""
    from chat.models import ChatSession

    if not user or not user.is_authenticated:
        return ChatSession.objects.none()

    accessible_ws_ids = get_accessible_workspaces(user).values_list('id', flat=True)
    qs = ChatSession.objects.filter(
        Q(created_by=user)
        | Q(workspace_id__in=accessible_ws_ids, is_shared=True)
        | Q(workspace_id__in=accessible_ws_ids, created_by__isnull=True)
        | Q(workspace__isnull=True, created_by__isnull=True)
    ).distinct()

    if workspace_id is not None:
        qs = qs.filter(workspace_id=workspace_id)

    return qs


def can_edit_document(user, document) -> bool:
    """Check if user can modify/delete a document."""
    if not user or not user.is_authenticated:
        return False
    if document.workspace:
        return user_has_workspace_role(user, document.workspace, WorkspaceMembership.Role.EDITOR)
    return document.uploaded_by_id in (None, user.id)


def can_view_document(user, document) -> bool:
    """Check if user can view a document."""
    if not user or not user.is_authenticated:
        return False
    if document.workspace:
        return user_has_workspace_role(user, document.workspace, WorkspaceMembership.Role.VIEWER)
    return document.uploaded_by_id in (None, user.id)
