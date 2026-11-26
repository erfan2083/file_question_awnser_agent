"""
Models for Notes, Structured Knowledge Extraction, Knowledge Graph,
Document Comparison, Research Reports, Smart Learning, and Search Analytics.
"""

from django.conf import settings
from django.db import models


class Note(models.Model):
    """Personal & team knowledge notes, saved AI answers, and hierarchical knowledge pages."""

    class NoteType(models.TextChoices):
        NOTE = 'note', 'Note'
        AI_SAVED = 'ai_saved', 'Saved AI Response'
        EXTRACTED_INSIGHT = 'extracted_insight', 'Extracted Insight'
        KNOWLEDGE_PAGE = 'knowledge_page', 'Knowledge Page'

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        related_name='notes',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notes',
    )
    title = models.CharField(max_length=255)
    content = models.TextField()
    category = models.CharField(max_length=100, blank=True, default='')
    tags = models.ManyToManyField('documents.Tag', blank=True, related_name='notes')

    linked_document = models.ForeignKey(
        'documents.Document',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notes',
    )
    linked_chunk = models.ForeignKey(
        'documents.DocumentChunk',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='notes',
    )
    source_message = models.ForeignKey(
        'chat.ChatMessage',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='saved_notes',
    )
    linked_notes = models.ManyToManyField('self', symmetrical=True, blank=True)
    parent_page = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='subpages',
    )
    note_type = models.CharField(
        max_length=30,
        choices=NoteType.choices,
        default=NoteType.NOTE,
    )
    is_pinned = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_pinned', '-updated_at']
        indexes = [
            models.Index(fields=['workspace', '-updated_at']),
            models.Index(fields=['note_type']),
        ]

    def __str__(self):
        return f"{self.title} ({self.note_type})"


class KnowledgeEntry(models.Model):
    """Structured knowledge entities extracted from documents."""

    class EntityType(models.TextChoices):
        PERSON = 'PERSON', 'Person / Researcher'
        CONCEPT = 'CONCEPT', 'Concept'
        METHOD = 'METHOD', 'Method / Technique'
        ALGORITHM = 'ALGORITHM', 'Algorithm'
        METRIC_DATE = 'METRIC_DATE', 'Date / Number / Metric'
        FINDING = 'FINDING', 'Key Finding'
        PRO_CON = 'PRO_CON', 'Advantage / Limitation'
        DEFINITION = 'DEFINITION', 'Definition'

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        related_name='knowledge_entries',
    )
    document = models.ForeignKey(
        'documents.Document',
        on_delete=models.CASCADE,
        related_name='knowledge_entries',
    )
    chunk = models.ForeignKey(
        'documents.DocumentChunk',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='knowledge_entries',
    )
    entity_type = models.CharField(max_length=30, choices=EntityType.choices)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    structured_data = models.JSONField(default=dict, blank=True)
    page_number = models.IntegerField(null=True, blank=True)
    confidence = models.FloatField(default=0.85)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='knowledge_entries',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['workspace', 'entity_type']),
            models.Index(fields=['document', 'entity_type']),
        ]

    def __str__(self):
        return f"[{self.entity_type}] {self.name}"


class KnowledgeRelation(models.Model):
    """Directed semantic relationship between two extracted knowledge entries."""

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        related_name='knowledge_relations',
    )
    source = models.ForeignKey(
        KnowledgeEntry,
        on_delete=models.CASCADE,
        related_name='outgoing_relations',
    )
    target = models.ForeignKey(
        KnowledgeEntry,
        on_delete=models.CASCADE,
        related_name='incoming_relations',
    )
    relation_type = models.CharField(max_length=80)
    description = models.TextField(blank=True, default='')
    document = models.ForeignKey(
        'documents.Document',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='knowledge_relations',
    )
    weight = models.FloatField(default=1.0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.source.name} -[{self.relation_type}]-> {self.target.name}"


class DocumentComparison(models.Model):
    """Saved multi-document AI comparison report."""

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        related_name='comparisons',
    )
    title = models.CharField(max_length=255)
    documents = models.ManyToManyField('documents.Document', related_name='comparisons')
    focus_prompt = models.TextField(blank=True, default='')
    summary = models.TextField(blank=True, default='')
    similarities = models.JSONField(default=list, blank=True)
    differences = models.JSONField(default=list, blank=True)
    methods_comparison = models.JSONField(default=list, blank=True)
    findings_comparison = models.JSONField(default=list, blank=True)
    strengths_limitations = models.JSONField(default=list, blank=True)
    contradictions = models.JSONField(default=list, blank=True)
    comparison_table = models.JSONField(default=dict, blank=True)
    citations = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='document_comparisons',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class ResearchReport(models.Model):
    """Deep multi-document research synthesis report."""

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        related_name='research_reports',
    )
    collection = models.ForeignKey(
        'workspaces.Collection',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='research_reports',
    )
    documents = models.ManyToManyField(
        'documents.Document',
        blank=True,
        related_name='research_reports',
    )
    topic = models.CharField(max_length=500)
    status = models.CharField(max_length=30, default='COMPLETED')
    executive_summary = models.TextField(blank=True, default='')
    key_findings = models.JSONField(default=list, blank=True)
    consensus_points = models.JSONField(default=list, blank=True)
    divergence_points = models.JSONField(default=list, blank=True)
    report_markdown = models.TextField(blank=True, default='')
    citations = models.JSONField(default=list, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='research_reports',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Research: {self.topic[:60]}"


class StudySet(models.Model):
    """Smart Learning Mode study pack generated from documents."""

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        related_name='study_sets',
    )
    title = models.CharField(max_length=255)
    documents = models.ManyToManyField('documents.Document', related_name='study_sets')
    educational_summary = models.TextField(blank=True, default='')
    simplified_explanations = models.JSONField(default=list, blank=True)
    key_takeaways = models.JSONField(default=list, blank=True)
    flashcards = models.JSONField(default=list, blank=True)
    practice_questions = models.JSONField(default=list, blank=True)
    quiz_questions = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='study_sets',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class QuizAttempt(models.Model):
    """Recorded attempt on a StudySet interactive quiz."""

    study_set = models.ForeignKey(
        StudySet,
        on_delete=models.CASCADE,
        related_name='attempts',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='quiz_attempts',
    )
    score = models.FloatField(default=0.0)
    total_questions = models.IntegerField(default=0)
    correct_answers = models.IntegerField(default=0)
    answers_detail = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']


class SearchQueryLog(models.Model):
    """Log of standalone search queries for Knowledge Analytics."""

    workspace = models.ForeignKey(
        'workspaces.Workspace',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='search_logs',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='search_logs',
    )
    query = models.TextField()
    search_mode = models.CharField(max_length=20, default='hybrid')
    filters = models.JSONField(default=dict, blank=True)
    results_count = models.IntegerField(default=0)
    top_score = models.FloatField(default=0.0)
    response_time_ms = models.FloatField(default=0.0)
    was_unanswered = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['workspace', '-created_at']),
        ]
