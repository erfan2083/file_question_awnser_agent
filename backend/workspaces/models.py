"""
Models for Workspaces, Collections, Memberships, Invitations, Activity Logs, and Notifications.
"""

import uuid
from django.conf import settings
from django.db import models
from django.utils.text import slugify


class Workspace(models.Model):
    """Independent knowledge workspace for personal or team collaboration."""

    class AIScopeMode(models.TextChoices):
        STRICT_WORKSPACE = 'strict_workspace', 'Strict Workspace Only'
        SELECTED_ONLY = 'selected_only', 'Selected Sources Only'

    name = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    description = models.TextField(blank=True, default='')
    color = models.CharField(max_length=20, default='#4f46e5')
    icon = models.CharField(max_length=40, default='folder')
    is_personal = models.BooleanField(default=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='owned_workspaces',
    )
    ai_scope_mode = models.CharField(
        max_length=30,
        choices=AIScopeMode.choices,
        default=AIScopeMode.STRICT_WORKSPACE,
    )
    settings = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_personal', 'name']

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.name) or 'workspace'
            candidate = base
            idx = 1
            while Workspace.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f'{base}-{idx}'
                idx += 1
            self.slug = candidate
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.owner.username})"


class WorkspaceMembership(models.Model):
    """Role-based membership of a user in a workspace."""

    class Role(models.TextChoices):
        OWNER = 'OWNER', 'Owner'
        ADMIN = 'ADMIN', 'Admin'
        EDITOR = 'EDITOR', 'Editor'
        VIEWER = 'VIEWER', 'Viewer'

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='workspace_memberships',
    )
    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.VIEWER,
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sent_workspace_memberships',
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('workspace', 'user')
        ordering = ['joined_at']

    def __str__(self):
        return f"{self.user.username} in {self.workspace.name} ({self.role})"


class WorkspaceInvitation(models.Model):
    """Invitation to join a workspace with a specific role."""

    class Status(models.TextChoices):
        PENDING = 'PENDING', 'Pending'
        ACCEPTED = 'ACCEPTED', 'Accepted'
        DECLINED = 'DECLINED', 'Declined'
        REVOKED = 'REVOKED', 'Revoked'

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name='invitations',
    )
    email = models.EmailField()
    invited_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='workspace_invitations',
    )
    role = models.CharField(
        max_length=20,
        choices=WorkspaceMembership.Role.choices,
        default=WorkspaceMembership.Role.EDITOR,
    )
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='created_invitations',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Invite {self.email} -> {self.workspace.name} ({self.status})"


class Collection(models.Model):
    """Hierarchical collection for organizing documents inside a workspace."""

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        related_name='collections',
    )
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='children',
    )
    color = models.CharField(max_length=20, default='#6366f1')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_collections',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        unique_together = ('workspace', 'name', 'parent')

    def __str__(self):
        return f"{self.workspace.name} / {self.name}"


class ActivityLog(models.Model):
    """Audit trail of important workspace and user actions."""

    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='activities',
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activity_logs',
    )
    action_type = models.CharField(max_length=60, db_index=True)
    target_type = models.CharField(max_length=60, blank=True, default='')
    target_id = models.IntegerField(null=True, blank=True)
    target_title = models.CharField(max_length=255, blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['workspace', '-created_at']),
            models.Index(fields=['action_type']),
        ]

    def __str__(self):
        actor_name = self.actor.username if self.actor else 'system'
        return f"[{self.action_type}] {actor_name} -> {self.target_title}"


class Notification(models.Model):
    """User notifications for uploads, processing, invites, comments, and shares."""

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='sent_notifications',
    )
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='notifications',
    )
    notification_type = models.CharField(max_length=60)
    title = models.CharField(max_length=255)
    message = models.TextField(blank=True, default='')
    target_type = models.CharField(max_length=60, blank=True, default='')
    target_id = models.IntegerField(null=True, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    is_read = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['recipient', 'is_read', '-created_at']),
        ]

    def __str__(self):
        return f"Notification({self.recipient.username}: {self.title})"


class UserAIModelConnection(models.Model):
    """Per-user encrypted AI provider connection and model preferences (BYOK)."""

    class Provider(models.TextChoices):
        GEMINI = 'gemini', 'Google Gemini'
        OPENAI = 'openai', 'OpenAI'
        ANTHROPIC = 'anthropic', 'Anthropic Claude'
        OPENROUTER = 'openrouter', 'OpenRouter'
        GROQ = 'groq', 'Groq'
        OLLAMA = 'ollama', 'Ollama (Local)'
        OPENAI_COMPATIBLE = 'openai_compatible', 'OpenAI-Compatible Custom'

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='ai_connections',
    )
    name = models.CharField(max_length=120)
    provider = models.CharField(max_length=40, choices=Provider.choices)
    api_key_encrypted = models.TextField(blank=True, default='')
    api_key_masked = models.CharField(max_length=64, blank=True, default='')
    base_url = models.CharField(max_length=500, blank=True, default='')

    chat_model = models.CharField(max_length=120, blank=True, default='')
    embedding_model = models.CharField(max_length=120, blank=True, default='')
    vision_model = models.CharField(max_length=120, blank=True, default='')
    temperature = models.FloatField(default=0.2)

    is_active = models.BooleanField(default=True)
    is_default_chat = models.BooleanField(default=False)
    is_default_embedding = models.BooleanField(default=False)
    extra_headers = models.JSONField(default=dict, blank=True)

    last_tested_at = models.DateTimeField(null=True, blank=True)
    last_test_status = models.CharField(max_length=20, blank=True, default='')
    last_test_error = models.TextField(blank=True, default='')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_default_chat', '-is_default_embedding', '-updated_at']
        indexes = [
            models.Index(fields=['user', 'is_active']),
        ]

    def set_api_key(self, raw_key: str) -> None:
        from workspaces.crypto import encrypt_secret, mask_api_key

        cleaned = (raw_key or '').strip()
        if cleaned:
            self.api_key_encrypted = encrypt_secret(cleaned)
            self.api_key_masked = mask_api_key(cleaned)
        else:
            self.api_key_encrypted = ''
            self.api_key_masked = ''

    def get_api_key(self) -> str:
        from workspaces.crypto import decrypt_secret

        return decrypt_secret(self.api_key_encrypted)

    def __str__(self):
        return f"{self.user.username} • {self.name} ({self.provider})"
