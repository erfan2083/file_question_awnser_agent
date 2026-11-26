"""
Serializers for evaluation and AI quality benchmarking.
"""

from rest_framework import serializers

from evaluation.models import EvaluationRun, QueryResult, TestQuery


class TestQuerySerializer(serializers.ModelSerializer):
    """Serializer for test queries."""

    class Meta:
        model = TestQuery
        fields = [
            'id', 'workspace', 'target_document', 'query', 'expected_answer',
            'expected_keywords', 'category', 'language', 'is_active', 'created_at',
        ]
        read_only_fields = ['id', 'created_at']


class QueryResultSerializer(serializers.ModelSerializer):
    """Serializer for query results."""

    test_query = TestQuerySerializer(read_only=True)

    class Meta:
        model = QueryResult
        fields = [
            'id', 'test_query', 'generated_answer', 'score', 'similarity_score',
            'retrieval_score', 'relevance_score', 'citation_accuracy',
            'groundedness_score', 'response_time', 'metadata',
            'passed', 'error_message', 'created_at',
        ]
        read_only_fields = fields


class EvaluationRunSerializer(serializers.ModelSerializer):
    """Serializer for evaluation runs."""

    query_results = QueryResultSerializer(many=True, read_only=True)

    class Meta:
        model = EvaluationRun
        fields = [
            'id', 'workspace', 'created_by', 'run_name', 'system_version',
            'config_snapshot', 'total_queries', 'successful_queries', 'failed_queries',
            'average_score', 'average_similarity', 'average_response_time',
            'avg_retrieval_score', 'avg_citation_accuracy', 'avg_groundedness',
            'avg_relevance', 'results', 'started_at', 'completed_at', 'query_results',
        ]
        read_only_fields = fields


class EvaluationRunListSerializer(serializers.ModelSerializer):
    """Lightweight serializer for listing evaluation runs."""

    class Meta:
        model = EvaluationRun
        fields = [
            'id', 'workspace', 'run_name', 'system_version', 'total_queries',
            'successful_queries', 'failed_queries', 'average_score',
            'average_similarity', 'average_response_time', 'avg_retrieval_score',
            'avg_citation_accuracy', 'avg_groundedness', 'avg_relevance',
            'started_at', 'completed_at',
        ]
        read_only_fields = fields


class RunEvaluationSerializer(serializers.Serializer):
    """Serializer for running evaluation."""

    run_name = serializers.CharField(max_length=255, required=False)
    workspace_id = serializers.IntegerField(required=False, allow_null=True)
    system_version = serializers.CharField(max_length=60, required=False, default='v2.0-hybrid')
    search_mode = serializers.CharField(max_length=20, required=False, default='hybrid')
    test_query_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        help_text='Optional list of test query IDs to run. Defaults to all active queries.',
    )
