"""
Serializers for chat sessions, messages, sharing, and quality feedback.
"""

from rest_framework import serializers

from chat.models import ChatMessage, ChatSession, MessageFeedback


class MessageFeedbackSerializer(serializers.ModelSerializer):
    """Serializer for response quality feedback."""

    class Meta:
        model = MessageFeedback
        fields = [
            'id', 'message', 'user', 'rating', 'is_helpful',
            'issue_category', 'comment', 'created_at',
        ]
        read_only_fields = ['id', 'message', 'user', 'created_at']


class ChatMessageSerializer(serializers.ModelSerializer):
    """Serializer for chat messages."""

    feedbacks = MessageFeedbackSerializer(many=True, read_only=True)

    class Meta:
        model = ChatMessage
        fields = [
            'id', 'session', 'role', 'content',
            'metadata', 'feedbacks', 'created_at',
        ]
        read_only_fields = ['id', 'created_at']


class ChatSessionSerializer(serializers.ModelSerializer):
    """Serializer for chat sessions."""

    messages = ChatMessageSerializer(many=True, read_only=True)
    message_count = serializers.SerializerMethodField()
    workspace_name = serializers.SerializerMethodField()
    collection_name = serializers.SerializerMethodField()

    class Meta:
        model = ChatSession
        fields = [
            'id', 'workspace', 'workspace_name', 'collection', 'collection_name',
            'selected_documents', 'created_by', 'title', 'assistant_mode',
            'is_shared', 'share_token', 'is_pinned', 'created_at', 'updated_at',
            'messages', 'message_count',
        ]
        read_only_fields = ['id', 'created_by', 'share_token', 'created_at', 'updated_at']

    def get_message_count(self, obj):
        return obj.messages.count()

    def get_workspace_name(self, obj):
        return obj.workspace.name if obj.workspace else None

    def get_collection_name(self, obj):
        return obj.collection.name if obj.collection else None


class ChatSessionListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for listing sessions."""

    message_count = serializers.SerializerMethodField()
    last_message = serializers.SerializerMethodField()
    workspace_name = serializers.SerializerMethodField()

    class Meta:
        model = ChatSession
        fields = [
            'id', 'workspace', 'workspace_name', 'collection', 'selected_documents',
            'title', 'assistant_mode', 'is_shared', 'share_token', 'is_pinned',
            'created_at', 'updated_at', 'message_count', 'last_message',
        ]
        read_only_fields = fields

    def get_message_count(self, obj):
        return obj.messages.count()

    def get_workspace_name(self, obj):
        return obj.workspace.name if obj.workspace else None

    def get_last_message(self, obj):
        last_msg = obj.messages.order_by('-created_at').first()
        if last_msg:
            return {
                'role': last_msg.role,
                'content': last_msg.content[:100] + '...' if len(last_msg.content) > 100 else last_msg.content,
                'created_at': last_msg.created_at,
            }
        return None


class SendMessageSerializer(serializers.Serializer):
    """Serializer for sending a message with optional scope and mode overrides."""

    content = serializers.CharField(allow_blank=True)
    assistant_mode = serializers.CharField(max_length=40, required=False, default='general')
    search_mode = serializers.CharField(max_length=20, required=False, default='hybrid')
    workspace_id = serializers.IntegerField(required=False, allow_null=True)
    collection_id = serializers.IntegerField(required=False, allow_null=True)
    connection_id = serializers.IntegerField(required=False, allow_null=True)
    document_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_null=True,
        allow_empty=True,
    )


class MessageResponseSerializer(serializers.Serializer):
    """Serializer for message response with answer and citations."""

    answer = serializers.CharField()
    citations = serializers.ListField()
    session_id = serializers.IntegerField()
    message_id = serializers.IntegerField()
    metadata = serializers.DictField()
