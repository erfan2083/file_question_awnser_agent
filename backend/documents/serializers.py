"""
Serializers for documents, tags, chunks, versions, and comments.
"""

from django.conf import settings
from rest_framework import serializers

from documents.models import Document, DocumentChunk, DocumentComment, DocumentVersion, Tag


class TagSerializer(serializers.ModelSerializer):
    """Serializer for document/note tags."""

    document_count = serializers.SerializerMethodField()

    class Meta:
        model = Tag
        fields = ['id', 'workspace', 'name', 'color', 'document_count', 'created_at']
        read_only_fields = ['id', 'created_at']

    def get_document_count(self, obj):
        return obj.documents.count()


class DocumentChunkSerializer(serializers.ModelSerializer):
    """Serializer for document chunks."""

    class Meta:
        model = DocumentChunk
        fields = [
            'id', 'index', 'text', 'page_number', 'section_title',
            'chunk_type', 'char_start', 'char_end', 'metadata',
            'char_count', 'token_count', 'created_at',
        ]
        read_only_fields = fields


class DocumentVersionSerializer(serializers.ModelSerializer):
    """Serializer for document version history."""

    uploaded_by_name = serializers.SerializerMethodField()

    class Meta:
        model = DocumentVersion
        fields = [
            'id', 'document', 'version_number', 'file_path', 'file_size',
            'file_hash', 'change_note', 'num_pages', 'num_chunks',
            'uploaded_by', 'uploaded_by_name', 'created_at',
        ]
        read_only_fields = fields

    def get_uploaded_by_name(self, obj):
        return obj.uploaded_by.username if obj.uploaded_by else None


class DocumentCommentSerializer(serializers.ModelSerializer):
    """Serializer for threaded document comments."""

    author_name = serializers.CharField(source='author.username', read_only=True)
    replies = serializers.SerializerMethodField()

    class Meta:
        model = DocumentComment
        fields = [
            'id', 'document', 'author', 'author_name', 'parent',
            'content', 'page_number', 'chunk', 'is_resolved',
            'replies', 'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'document', 'author', 'created_at', 'updated_at']

    def get_replies(self, obj):
        if obj.parent_id is not None:
            return []
        replies_qs = obj.replies.select_related('author').all()
        return DocumentCommentSerializer(replies_qs, many=True).data


class DocumentSerializer(serializers.ModelSerializer):
    """Serializer for documents."""

    tags = TagSerializer(many=True, read_only=True)
    tag_ids = serializers.PrimaryKeyRelatedField(
        queryset=Tag.objects.all(),
        many=True,
        write_only=True,
        required=False,
        source='tags',
    )
    collection_name = serializers.SerializerMethodField()
    workspace_name = serializers.SerializerMethodField()
    uploaded_by_name = serializers.SerializerMethodField()
    duplicate_of_title = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = [
            'id', 'workspace', 'workspace_name', 'collection', 'collection_name',
            'uploaded_by', 'uploaded_by_name', 'title', 'description', 'category',
            'tags', 'tag_ids', 'file_path', 'file_type', 'file_size', 'file_hash',
            'is_duplicate', 'duplicate_of', 'duplicate_of_title', 'current_version',
            'language', 'status', 'processing_progress', 'processing_stage',
            'error_message', 'num_chunks', 'num_pages', 'structure_outline',
            'doc_metadata', 'citation_count', 'view_count', 'is_shared',
            'created_at', 'updated_at', 'processed_at',
        ]
        read_only_fields = [
            'id', 'uploaded_by', 'file_size', 'file_hash', 'is_duplicate',
            'duplicate_of', 'current_version', 'status', 'processing_progress',
            'processing_stage', 'error_message', 'num_chunks', 'num_pages',
            'structure_outline', 'doc_metadata', 'citation_count', 'view_count',
            'created_at', 'updated_at', 'processed_at',
        ]

    def get_collection_name(self, obj):
        return obj.collection.name if obj.collection else None

    def get_workspace_name(self, obj):
        return obj.workspace.name if obj.workspace else None

    def get_uploaded_by_name(self, obj):
        return obj.uploaded_by.username if obj.uploaded_by else None

    def get_duplicate_of_title(self, obj):
        return obj.duplicate_of.title if obj.duplicate_of else None


def _validate_uploaded_file_obj(value):
    """Validate file extension, size, and basic header safety."""
    if '.' not in value.name:
        raise serializers.ValidationError("File must have an extension.")
    file_ext = value.name.rsplit('.', 1)[-1].lower()
    if file_ext not in settings.ALLOWED_FILE_TYPES:
        raise serializers.ValidationError(
            f"File type '{file_ext}' not supported. "
            f"Allowed types: {', '.join(settings.ALLOWED_FILE_TYPES)}"
        )

    max_size = getattr(settings, 'MAX_FILE_SIZE', 100 * 1024 * 1024)
    if value.size > max_size:
        raise serializers.ValidationError(
            f"File size ({value.size} bytes) exceeds limit of {max_size} bytes."
        )

    # Basic binary header check against disguised executables
    head = value.read(16)
    if hasattr(value, 'seek'):
        value.seek(0)
    if head.startswith(b'MZ') or head.startswith(b'\x7fELF'):
        raise serializers.ValidationError("Executable binary files are not allowed.")
    if file_ext == 'pdf' and head and not head.lstrip().startswith(b'%PDF'):
        raise serializers.ValidationError("Invalid PDF file header.")
    return value


class DocumentUploadSerializer(serializers.Serializer):
    """Serializer for single or multi-file document upload."""

    file = serializers.FileField(required=False)
    files = serializers.ListField(
        child=serializers.FileField(),
        required=False,
    )
    title = serializers.CharField(max_length=255, required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True, default='')
    category = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    language = serializers.CharField(max_length=10, required=False, allow_blank=True, default='')
    workspace_id = serializers.IntegerField(required=False, allow_null=True)
    collection_id = serializers.IntegerField(required=False, allow_null=True)
    tag_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
    )

    def validate_file(self, value):
        return _validate_uploaded_file_obj(value)

    def validate_files(self, values):
        return [_validate_uploaded_file_obj(v) for v in values]

    def validate(self, attrs):
        if not attrs.get('file') and not attrs.get('files'):
            raise serializers.ValidationError({'file': 'At least one file must be uploaded.'})
        return attrs


class DocumentDetailSerializer(DocumentSerializer):
    """Detailed serializer for documents with chunks and version history."""

    chunks = DocumentChunkSerializer(many=True, read_only=True)
    versions = DocumentVersionSerializer(many=True, read_only=True)

    class Meta(DocumentSerializer.Meta):
        fields = DocumentSerializer.Meta.fields + ['chunks', 'versions']
