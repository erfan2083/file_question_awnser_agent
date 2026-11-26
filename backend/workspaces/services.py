"""
Services for workspace lifecycle, activity logging, and notifications.
"""

from typing import Iterable, Optional
from django.contrib.auth import get_user_model

from workspaces.models import (
    ActivityLog,
    Collection,
    Notification,
    Workspace,
    WorkspaceMembership,
)


def ensure_personal_workspace(user) -> Workspace:
    """Ensure every authenticated user has a personal workspace and OWNER membership."""
    workspace = Workspace.objects.filter(owner=user, is_personal=True).first()
    if workspace:
        WorkspaceMembership.objects.get_or_create(
            workspace=workspace,
            user=user,
            defaults={'role': WorkspaceMembership.Role.OWNER},
        )
        return workspace

    workspace = Workspace.objects.create(
        name=f"{user.username}'s Workspace",
        description="Personal knowledge workspace",
        is_personal=True,
        owner=user,
        color='#4f46e5',
        icon='sparkles',
    )
    WorkspaceMembership.objects.create(
        workspace=workspace,
        user=user,
        role=WorkspaceMembership.Role.OWNER,
    )
    Collection.objects.get_or_create(
        workspace=workspace,
        name='General',
        parent=None,
        defaults={
            'description': 'Default collection for general documents',
            'created_by': user,
        },
    )
    return workspace


def log_activity(
    action_type: str,
    workspace: Optional[Workspace] = None,
    actor=None,
    target_type: str = '',
    target_id: Optional[int] = None,
    target_title: str = '',
    metadata: Optional[dict] = None,
) -> ActivityLog:
    """Record an audit activity event."""
    return ActivityLog.objects.create(
        workspace=workspace,
        actor=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        target_title=(target_title or '')[:255],
        metadata=metadata or {},
    )


def notify_users(
    recipients: Iterable,
    notification_type: str,
    title: str,
    message: str = '',
    actor=None,
    workspace: Optional[Workspace] = None,
    target_type: str = '',
    target_id: Optional[int] = None,
    metadata: Optional[dict] = None,
    exclude_actor: bool = True,
) -> list:
    """Create notifications for a list of recipients."""
    actor_id = getattr(actor, 'id', None) if actor else None
    seen_ids = set()
    to_create = []

    for user in recipients:
        if not user or not getattr(user, 'id', None):
            continue
        if exclude_actor and actor_id and user.id == actor_id:
            continue
        if user.id in seen_ids:
            continue
        seen_ids.add(user.id)
        to_create.append(
            Notification(
                recipient=user,
                actor=actor if (actor and getattr(actor, 'is_authenticated', False)) else None,
                workspace=workspace,
                notification_type=notification_type,
                title=title[:255],
                message=message,
                target_type=target_type,
                target_id=target_id,
                metadata=metadata or {},
            )
        )

    if to_create:
        return Notification.objects.bulk_create(to_create)
    return []


def notify_workspace_members(
    workspace: Optional[Workspace],
    notification_type: str,
    title: str,
    message: str = '',
    actor=None,
    target_type: str = '',
    target_id: Optional[int] = None,
    metadata: Optional[dict] = None,
) -> list:
    """Send a notification to all members of a workspace except the actor."""
    if not workspace:
        return []
    User = get_user_model()
    member_ids = list(
        WorkspaceMembership.objects.filter(workspace=workspace).values_list('user_id', flat=True)
    )
    if workspace.owner_id not in member_ids:
        member_ids.append(workspace.owner_id)
    users = User.objects.filter(id__in=member_ids)
    return notify_users(
        recipients=users,
        notification_type=notification_type,
        title=title,
        message=message,
        actor=actor,
        workspace=workspace,
        target_type=target_type,
        target_id=target_id,
        metadata=metadata,
    )
