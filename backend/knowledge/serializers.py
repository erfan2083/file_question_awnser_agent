"""
Serializers for Notes, Knowledge Entries, Relations, Comparisons, Research, and Learning.
"""

from rest_framework import serializers

from documents.serializers import TagSerializer
from knowledge.models import (
    DocumentComparison,
    KnowledgeEntry,
    KnowledgeRelation,
    Note,
    QuizAttempt,
    ResearchReport,
    StudySet,
)


class NoteSerializer(serializers.ModelSerializer):
    """Serializer for Notes and Personal Knowledge Base pages."""

    tags = TagSerializer(many=True, read_only=True)
    author_name = serializers.CharField(source='author.username', read_only=True)
    linked_document_title = serializers.SerializerMethodField()
    linked_notes_summary = serializers.SerializerMethodField()

    class Meta:
        model = Note
        fields = [
            'id', 'workspace', 'author', 'author_name', 'title', 'content',
            'category', 'tags', 'linked_document', 'linked_document_title',
            'linked_chunk', 'source_message', 'linked_notes', 'linked_notes_summary',
            'parent_page', 'note_type', 'is_pinned', 'metadata',
            'created_at', 'updated_at',
        ]
        read_only_fields = ['id', 'author', 'created_at', 'updated_at']

    def get_linked_document_title(self, obj):
        return obj.linked_document.title if obj.linked_document else None

    def get_linked_notes_summary(self, obj):
        return [
            {'id': n.id, 'title': n.title, 'note_type': n.note_type}
            for n in obj.linked_notes.all()[:20]
        ]


class KnowledgeEntrySerializer(serializers.ModelSerializer):
    """Serializer for extracted structured knowledge entries."""

    document_title = serializers.CharField(source='document.title', read_only=True)

    class Meta:
        model = KnowledgeEntry
        fields = [
            'id', 'workspace', 'document', 'document_title', 'chunk',
            'entity_type', 'name', 'description', 'structured_data',
            'page_number', 'confidence', 'created_by', 'created_at',
        ]
        read_only_fields = fields


class KnowledgeRelationSerializer(serializers.ModelSerializer):
    """Serializer for knowledge graph relations."""

    source_name = serializers.CharField(source='source.name', read_only=True)
    target_name = serializers.CharField(source='target.name', read_only=True)

    class Meta:
        model = KnowledgeRelation
        fields = [
            'id', 'workspace', 'source', 'source_name', 'target', 'target_name',
            'relation_type', 'description', 'document', 'weight', 'created_at',
        ]
        read_only_fields = fields


class DocumentComparisonSerializer(serializers.ModelSerializer):
    """Serializer for multi-document comparisons."""

    document_titles = serializers.SerializerMethodField()

    class Meta:
        model = DocumentComparison
        fields = [
            'id', 'workspace', 'title', 'documents', 'document_titles',
            'focus_prompt', 'summary', 'similarities', 'differences',
            'methods_comparison', 'findings_comparison', 'strengths_limitations',
            'contradictions', 'comparison_table', 'citations',
            'created_by', 'created_at',
        ]
        read_only_fields = fields

    def get_document_titles(self, obj):
        return [{'id': d.id, 'title': d.title} for d in obj.documents.all()]


class ResearchReportSerializer(serializers.ModelSerializer):
    """Serializer for deep research reports."""

    document_titles = serializers.SerializerMethodField()

    class Meta:
        model = ResearchReport
        fields = [
            'id', 'workspace', 'collection', 'documents', 'document_titles',
            'topic', 'status', 'executive_summary', 'key_findings',
            'consensus_points', 'divergence_points', 'report_markdown',
            'citations', 'metadata', 'created_by', 'created_at',
        ]
        read_only_fields = fields

    def get_document_titles(self, obj):
        return [{'id': d.id, 'title': d.title} for d in obj.documents.all()]


class QuizAttemptSerializer(serializers.ModelSerializer):
    """Serializer for quiz attempts."""

    class Meta:
        model = QuizAttempt
        fields = [
            'id', 'study_set', 'user', 'score', 'total_questions',
            'correct_answers', 'answers_detail', 'created_at',
        ]
        read_only_fields = fields


class StudySetSerializer(serializers.ModelSerializer):
    """Serializer for Smart Learning study sets."""

    document_titles = serializers.SerializerMethodField()
    attempts = QuizAttemptSerializer(many=True, read_only=True)

    class Meta:
        model = StudySet
        fields = [
            'id', 'workspace', 'title', 'documents', 'document_titles',
            'educational_summary', 'simplified_explanations', 'key_takeaways',
            'flashcards', 'practice_questions', 'quiz_questions',
            'attempts', 'created_by', 'created_at',
        ]
        read_only_fields = fields

    def get_document_titles(self, obj):
        return [{'id': d.id, 'title': d.title} for d in obj.documents.all()]
