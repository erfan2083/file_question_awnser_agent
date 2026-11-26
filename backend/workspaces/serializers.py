"""
Serializers for authentication, workspaces, collections, invitations, activities, and notifications.
"""

from django.contrib.auth import get_user_model
from rest_framework import serializers

from workspaces.models import (
    ActivityLog,
    Collection,
    Notification,
    UserAIModelConnection,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMembership,
)
from workspaces.permissions import get_user_workspace_role

User = get_user_model()


class UserSummarySerializer(serializers.ModelSerializer):
    """Lightweight user representation."""

    full_name = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'email', 'first_name', 'last_name', 'full_name']
        read_only_fields = ['id', 'username']

    def get_full_name(self, obj):
        name = f"{obj.first_name} {obj.last_name}".strip()
        return name or obj.username


class RegisterSerializer(serializers.Serializer):
    """Serializer for user registration."""

    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, min_length=6)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True, default='')

    def validate_username(self, value):
        if User.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError("Username already exists.")
        return value

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Email already registered.")
        return value

    def create(self, validated_data):
        user = User.objects.create_user(
            username=validated_data['username'],
            email=validated_data['email'],
            password=validated_data['password'],
            first_name=validated_data.get('first_name', ''),
            last_name=validated_data.get('last_name', ''),
        )
        return user


class LoginSerializer(serializers.Serializer):
    """Serializer for username or email login."""

    username = serializers.CharField()
    password = serializers.CharField(write_only=True)


class CollectionSerializer(serializers.ModelSerializer):
    """Serializer for workspace collections."""

    parent = serializers.PrimaryKeyRelatedField(
        queryset=Collection.objects.all(),
        required=False,
        allow_null=True,
        default=None,
    )
    document_count = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Collection
        fields = [
            'id', 'workspace', 'name', 'description', 'parent', 'color',
            'created_by', 'created_by_name', 'document_count',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'workspace', 'created_by', 'created_at', 'updated_at']

    def get_document_count(self, obj):
        return obj.documents.count()

    def get_created_by_name(self, obj):
        return obj.created_by.username if obj.created_by else None


class WorkspaceMembershipSerializer(serializers.ModelSerializer):
    """Serializer for workspace members."""

    user = UserSummarySerializer(read_only=True)
    invited_by_username = serializers.SerializerMethodField()

    class Meta:
        model = WorkspaceMembership
        fields = ['id', 'workspace', 'user', 'role', 'invited_by_username', 'joined_at']
        read_only_fields = ['id', 'workspace', 'user', 'joined_at']

    def get_invited_by_username(self, obj):
        return obj.invited_by.username if obj.invited_by else None


class WorkspaceInvitationSerializer(serializers.ModelSerializer):
    """Serializer for workspace invitations."""

    workspace_name = serializers.CharField(source='workspace.name', read_only=True)
    invited_by_name = serializers.CharField(source='invited_by.username', read_only=True)

    class Meta:
        model = WorkspaceInvitation
        fields = [
            'id', 'workspace', 'workspace_name', 'email', 'invited_user',
            'role', 'token', 'status', 'invited_by', 'invited_by_name',
            'created_at', 'responded_at',
        ]
        read_only_fields = [
            'id', 'workspace', 'invited_user', 'token', 'status',
            'invited_by', 'created_at', 'responded_at',
        ]


class WorkspaceSerializer(serializers.ModelSerializer):
    """Serializer for workspaces with role and counts."""

    owner = UserSummarySerializer(read_only=True)
    my_role = serializers.SerializerMethodField()
    member_count = serializers.SerializerMethodField()
    document_count = serializers.SerializerMethodField()
    collection_count = serializers.SerializerMethodField()

    class Meta:
        model = Workspace
        fields = [
            'id', 'name', 'slug', 'description', 'color', 'icon',
            'is_personal', 'owner', 'ai_scope_mode', 'settings',
            'my_role', 'member_count', 'document_count', 'collection_count',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'slug', 'is_personal', 'owner', 'created_at', 'updated_at']

    def get_my_role(self, obj):
        request = self.context.get('request')
        if not request or not request.user.is_authenticated:
            return None
        return get_user_workspace_role(request.user, obj)

    def get_member_count(self, obj):
        return obj.memberships.count()

    def get_document_count(self, obj):
        return obj.documents.count()

    def get_collection_count(self, obj):
        return obj.collections.count()


class InviteMemberSerializer(serializers.Serializer):
    """Input serializer for inviting a user to a workspace."""

    email = serializers.EmailField(required=False)
    username = serializers.CharField(required=False)
    role = serializers.ChoiceField(
        choices=[
            WorkspaceMembership.Role.ADMIN,
            WorkspaceMembership.Role.EDITOR,
            WorkspaceMembership.Role.VIEWER,
        ],
        default=WorkspaceMembership.Role.EDITOR,
    )

    def validate(self, attrs):
        if not attrs.get('email') and not attrs.get('username'):
            raise serializers.ValidationError("Provide either email or username.")
        return attrs


class ActivityLogSerializer(serializers.ModelSerializer):
    """Serializer for workspace activity logs."""

    actor_name = serializers.SerializerMethodField()

    class Meta:
        model = ActivityLog
        fields = [
            'id', 'workspace', 'actor', 'actor_name', 'action_type',
            'target_type', 'target_id', 'target_title', 'metadata', 'created_at',
        ]
        read_only_fields = fields

    def get_actor_name(self, obj):
        return obj.actor.username if obj.actor else 'System'


class NotificationSerializer(serializers.ModelSerializer):
    """Serializer for user notifications."""

    actor_name = serializers.SerializerMethodField()
    workspace_name = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = [
            'id', 'recipient', 'actor', 'actor_name', 'workspace', 'workspace_name',
            'notification_type', 'title', 'message', 'target_type', 'target_id',
            'metadata', 'is_read', 'created_at',
        ]
        read_only_fields = fields

    def get_actor_name(self, obj):
        return obj.actor.username if obj.actor else None

    def get_workspace_name(self, obj):
        return obj.workspace.name if obj.workspace else None


class UserAIModelConnectionSerializer(serializers.ModelSerializer):
    """Serializer for per-user AI model provider connections (never leaks raw API keys)."""

    api_key = serializers.CharField(write_only=True, required=False, allow_blank=True)
    has_api_key = serializers.SerializerMethodField()
    provider_label = serializers.CharField(source='get_provider_display', read_only=True)

    class Meta:
        model = UserAIModelConnection
        fields = [
            'id', 'name', 'provider', 'provider_label',
            'api_key', 'api_key_masked', 'has_api_key', 'base_url',
            'chat_model', 'embedding_model', 'vision_model', 'temperature',
            'is_active', 'is_default_chat', 'is_default_embedding', 'extra_headers',
            'last_tested_at', 'last_test_status', 'last_test_error',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'api_key_masked', 'has_api_key', 'provider_label',
            'last_tested_at', 'last_test_status', 'last_test_error',
            'created_at', 'updated_at',
        ]

    def get_has_api_key(self, obj):
        return bool(obj.api_key_encrypted)

    def validate(self, attrs):
        from rag.providers import PROVIDER_MAP

        provider = attrs.get('provider') or (self.instance.provider if self.instance else None)
        meta = PROVIDER_MAP.get(provider)
        if not meta:
            raise serializers.ValidationError({'provider': f"Unsupported provider '{provider}'."})

        if self.instance is None:
            raw_key = (attrs.get('api_key') or '').strip()
            if meta.get('requires_api_key') and not raw_key:
                raise serializers.ValidationError(
                    {'api_key': f"An API key is required for {meta['label']}."}
                )

        base_url = attrs.get('base_url') if 'base_url' in attrs else (
            self.instance.base_url if self.instance else ''
        )
        if provider == 'openai_compatible' and not (base_url or '').strip():
            raise serializers.ValidationError(
                {'base_url': 'Base URL is required for OpenAI-Compatible Custom endpoints.'}
            )

        chat_model = attrs.get('chat_model') if 'chat_model' in attrs else (
            self.instance.chat_model if self.instance else ''
        )
        emb_model = attrs.get('embedding_model') if 'embedding_model' in attrs else (
            self.instance.embedding_model if self.instance else ''
        )
        if not (chat_model or '').strip() and not (emb_model or '').strip():
            raise serializers.ValidationError(
                'Provide at least one Chat Model or Embedding Model.'
            )

        return attrs

    def create(self, validated_data):
        from rag.providers import PROVIDER_MAP

        raw_key = validated_data.pop('api_key', '')
        user = self.context['request'].user
        provider = validated_data['provider']
        meta = PROVIDER_MAP.get(provider, {})

        if not validated_data.get('base_url'):
            validated_data['base_url'] = meta.get('default_base_url', '')

        # Auto-mark as default if user has no existing defaults for that capability
        if validated_data.get('chat_model') and not validated_data.get('is_default_chat'):
            if not UserAIModelConnection.objects.filter(
                user=user, is_active=True, is_default_chat=True
            ).exists():
                validated_data['is_default_chat'] = True

        if validated_data.get('embedding_model') and not validated_data.get('is_default_embedding'):
            if not UserAIModelConnection.objects.filter(
                user=user, is_active=True, is_default_embedding=True
            ).exists():
                validated_data['is_default_embedding'] = True

        if validated_data.get('is_default_chat'):
            UserAIModelConnection.objects.filter(user=user).update(is_default_chat=False)
        if validated_data.get('is_default_embedding'):
            UserAIModelConnection.objects.filter(user=user).update(is_default_embedding=False)

        conn = UserAIModelConnection(user=user, **validated_data)
        if raw_key:
            conn.set_api_key(raw_key)
        conn.save()
        return conn

    def update(self, instance, validated_data):
        raw_key = validated_data.pop('api_key', None)
        user = instance.user

        if validated_data.get('is_default_chat'):
            UserAIModelConnection.objects.filter(user=user).exclude(pk=instance.pk).update(
                is_default_chat=False
            )
        if validated_data.get('is_default_embedding'):
            UserAIModelConnection.objects.filter(user=user).exclude(pk=instance.pk).update(
                is_default_embedding=False
            )

        for attr, val in validated_data.items():
            setattr(instance, attr, val)

        if raw_key is not None and raw_key.strip():
            instance.set_api_key(raw_key)

        instance.save()
        return instance
