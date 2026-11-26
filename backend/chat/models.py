"""
Models for chat sessions, messages, sharing, and feedback.
"""

import uuid
from django.conf import settings
from django.db import models


class ChatSession(models.Model):
    """Model for storing chat sessions."""

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='chat_sessions',
    )
    collection = models.ForeignKey(
        'workspaces.Collection',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='chat_sessions',
    )
    selected_documents = models.ManyToManyField(
        'documents.Document',
        blank=True,
        related_name='chat_sessions',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='chat_sessions',
    )
    title = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Optional session title",
    )
    assistant_mode = models.CharField(max_length=40, default='general')
    is_shared = models.BooleanField(default=False)
    share_token = models.UUIDField(null=True, blank=True, unique=True)
    is_pinned = models.BooleanField(default=False)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def ensure_share_token(self):
        if not self.share_token:
            self.share_token = uuid.uuid4()
        return self.share_token

    def __str__(self):
        return f"Session {self.id} - {self.title or 'Untitled'}"


class ChatMessage(models.Model):
    """Model for storing chat messages."""

    class Role(models.TextChoices):
        USER = 'user', 'User'
        ASSISTANT = 'assistant', 'Assistant'
        SYSTEM = 'system', 'System'

    session = models.ForeignKey(
        ChatSession,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    role = models.CharField(max_length=20, choices=Role.choices)
    content = models.TextField(help_text="Message content")

    # Metadata stored as JSON:
    # For assistant messages: citations, agent_type, retrieval_stats, response_time_ms, has_sufficient_evidence
    # For user messages: intent_classification, assistant_mode
    metadata = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['session', 'created_at']
        indexes = [
            models.Index(fields=['session', 'created_at']),
        ]

    def __str__(self):
        return f"{self.role}: {self.content[:50]}..."


class MessageFeedback(models.Model):
    """User quality feedback on assistant responses."""

    message = models.ForeignKey(
        ChatMessage,
        on_delete=models.CASCADE,
        related_name='feedbacks',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='message_feedbacks',
    )
    rating = models.IntegerField(default=5)
    is_helpful = models.BooleanField(default=True)
    issue_category = models.CharField(max_length=60, blank=True, default='')
    comment = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Feedback on message {self.message_id} ({'helpful' if self.is_helpful else 'unhelpful'})"
