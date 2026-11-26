"""
Models for document management, versioning, tagging, comments, and storage.
"""

from django.conf import settings
from django.db import models
from pgvector.django import VectorField


class Tag(models.Model):
    """Workspace-scoped tag for organizing documents and notes."""

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='tags',
    )
    name = models.CharField(max_length=80)
    color = models.CharField(max_length=20, default='#6366f1')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        unique_together = ('workspace', 'name')

    def __str__(self):
        return self.name


class Document(models.Model):
    """Model for storing uploaded documents."""

    class Status(models.TextChoices):
        UPLOADED = 'UPLOADED', 'Uploaded'
        PROCESSING = 'PROCESSING', 'Processing'
        READY = 'READY', 'Ready'
        FAILED = 'FAILED', 'Failed'

    class FileType(models.TextChoices):
        PDF = 'pdf', 'PDF'
        DOCX = 'docx', 'DOCX'
        PPTX = 'pptx', 'PPTX'
        TXT = 'txt', 'TXT'
        MD = 'md', 'Markdown'
        JPG = 'jpg', 'JPG'
        JPEG = 'jpeg', 'JPEG'
        PNG = 'png', 'PNG'

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='documents',
    )
    collection = models.ForeignKey(
        'workspaces.Collection',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='documents',
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='uploaded_documents',
    )

    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    category = models.CharField(max_length=100, blank=True, default='')
    tags = models.ManyToManyField(Tag, blank=True, related_name='documents')

    file_path = models.FileField(upload_to='uploads/%Y/%m/%d/', max_length=500)
    file_type = models.CharField(max_length=10, choices=FileType.choices)
    file_size = models.BigIntegerField(help_text="File size in bytes")
    file_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    is_duplicate = models.BooleanField(default=False)
    duplicate_of = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='duplicates',
    )
    current_version = models.IntegerField(default=1)

    language = models.CharField(max_length=10, blank=True, null=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.UPLOADED,
    )
    processing_progress = models.IntegerField(default=0)
    processing_stage = models.CharField(max_length=50, blank=True, default='')
    error_message = models.TextField(blank=True, null=True)

    # Metadata & structure
    num_chunks = models.IntegerField(default=0)
    num_pages = models.IntegerField(default=0, help_text="Number of pages (if applicable)")
    structure_outline = models.JSONField(default=list, blank=True)
    doc_metadata = models.JSONField(default=dict, blank=True)

    # Usage telemetry
    citation_count = models.IntegerField(default=0)
    view_count = models.IntegerField(default=0)
    is_shared = models.BooleanField(default=False)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    processed_at = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['status']),
            models.Index(fields=['-created_at']),
            models.Index(fields=['workspace', 'status']),
            models.Index(fields=['file_hash']),
        ]

    def __str__(self):
        return f"{self.title} ({self.status})"


class DocumentChunk(models.Model):
    """Model for storing document chunks with embeddings and structural metadata."""

    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name='chunks',
    )
    index = models.IntegerField(help_text="Chunk index within the document")
    text = models.TextField(help_text="Chunk text content")
    page_number = models.IntegerField(
        blank=True,
        null=True,
        help_text="Page number if applicable",
    )
    section_title = models.CharField(max_length=255, blank=True, default='')
    chunk_type = models.CharField(max_length=30, default='paragraph')
    char_start = models.IntegerField(default=0)
    char_end = models.IntegerField(default=0)
    metadata = models.JSONField(default=dict, blank=True)

    # Vector embedding (768 dimensions for Gemini embeddings)
    embedding = VectorField(dimensions=768)

    # Metadata for better retrieval
    char_count = models.IntegerField(default=0)
    token_count = models.IntegerField(default=0)

    # Timestamps
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['document', 'index']
        indexes = [
            models.Index(fields=['document', 'index']),
            models.Index(fields=['document', 'page_number']),
        ]
        unique_together = ['document', 'index']

    def __str__(self):
        return f"{self.document.title} - Chunk {self.index}"


class DocumentVersion(models.Model):
    """Version history snapshot for documents."""

    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name='versions',
    )
    version_number = models.IntegerField()
    file_path = models.FileField(
        upload_to='uploads/versions/%Y/%m/%d/', blank=True, null=True, max_length=500
    )
    file_size = models.BigIntegerField(default=0)
    file_hash = models.CharField(max_length=64, blank=True, default='')
    change_note = models.CharField(max_length=500, blank=True, default='')
    content_snapshot = models.TextField(blank=True, default='')
    num_pages = models.IntegerField(default=0)
    num_chunks = models.IntegerField(default=0)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='document_versions',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-version_number']
        unique_together = ('document', 'version_number')

    def __str__(self):
        return f"{self.document.title} v{self.version_number}"


class DocumentComment(models.Model):
    """Threaded comments and annotations on documents."""

    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name='comments',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='document_comments',
    )
    parent = models.ForeignKey(
        'self',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='replies',
    )
    content = models.TextField()
    page_number = models.IntegerField(null=True, blank=True)
    chunk = models.ForeignKey(
        DocumentChunk,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='comments',
    )
    is_resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"Comment by {self.author.username} on {self.document.title}"
