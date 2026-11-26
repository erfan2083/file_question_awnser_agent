"""
Views for AI quality evaluation, version comparison, and live telemetry metrics.
"""

import time
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from chat.models import ChatMessage, MessageFeedback
from evaluation.models import EvaluationRun, QueryResult, TestQuery
from evaluation.serializers import (
    EvaluationRunListSerializer,
    EvaluationRunSerializer,
    QueryResultSerializer,
    RunEvaluationSerializer,
    TestQuerySerializer,
)
from rag.services import RAGOrchestrator, tokenize_multilingual
from workspaces.permissions import get_accessible_workspaces


class TestQueryViewSet(viewsets.ModelViewSet):
    """ViewSet for test query management."""

    queryset = TestQuery.objects.all()
    serializer_class = TestQuerySerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        is_active = self.request.query_params.get('is_active')
        workspace_id = self.request.query_params.get('workspace_id')

        if is_active is not None:
            queryset = queryset.filter(is_active=is_active.lower() == 'true')
        if workspace_id:
            queryset = queryset.filter(Q(workspace_id=workspace_id) | Q(workspace__isnull=True))

        return queryset


class EvaluationRunViewSet(viewsets.ReadOnlyModelViewSet):
    """ViewSet for evaluation runs, quality metrics, and version comparisons."""

    queryset = EvaluationRun.objects.all()
    serializer_class = EvaluationRunSerializer

    def get_queryset(self):
        qs = super().get_queryset()
        workspace_id = self.request.query_params.get('workspace_id')
        if workspace_id:
            qs = qs.filter(Q(workspace_id=workspace_id) | Q(workspace__isnull=True))
        return qs

    def get_serializer_class(self):
        if self.action == 'list':
            return EvaluationRunListSerializer
        return EvaluationRunSerializer

    @action(detail=False, methods=['post'], url_path='run')
    def run_evaluation(self, request):
        """Run evaluation on test queries with multi-dimensional RAG quality metrics."""
        serializer = RunEvaluationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        run_name = serializer.validated_data.get('run_name', f"Run {timezone.now().strftime('%Y-%m-%d %H:%M')}")
        workspace_id = serializer.validated_data.get('workspace_id')
        system_version = serializer.validated_data.get('system_version', 'v2.0-hybrid')
        search_mode = serializer.validated_data.get('search_mode', 'hybrid')
        test_query_ids = serializer.validated_data.get('test_query_ids')

        if test_query_ids:
            test_queries = TestQuery.objects.filter(id__in=test_query_ids)
        else:
            test_queries = TestQuery.objects.filter(is_active=True)
            if workspace_id:
                test_queries = test_queries.filter(Q(workspace_id=workspace_id) | Q(workspace__isnull=True))

        if not test_queries.exists():
            return Response(
                {'error': 'No test queries found'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        with transaction.atomic():
            eval_run = EvaluationRun.objects.create(
                workspace_id=workspace_id,
                created_by=request.user if request.user.is_authenticated else None,
                run_name=run_name,
                system_version=system_version,
                config_snapshot={'search_mode': search_mode, 'workspace_id': workspace_id},
                total_queries=test_queries.count(),
            )

            try:
                orchestrator = RAGOrchestrator(user=request.user)
            except TypeError:
                orchestrator = RAGOrchestrator()
            results = []
            successful = 0
            failed = 0
            total_score = 0.0
            total_similarity = 0.0
            total_time = 0.0
            total_retrieval = 0.0
            total_citation_acc = 0.0
            total_groundedness = 0.0
            total_relevance = 0.0

            for test_query in test_queries:
                try:
                    start_time = time.time()
                    scope = {'user': request.user, 'workspace_id': workspace_id}
                    try:
                        result = orchestrator.process_query(
                            test_query.query,
                            scope=scope,
                            search_mode=search_mode,
                        )
                    except TypeError:
                        result = orchestrator.process_query(test_query.query)

                    response_time = time.time() - start_time
                    citations = result.get('citations', []) or []
                    meta = result.get('metadata', {}) or {}

                    if result.get('error'):
                        score = 0.0
                        passed = False
                        error_msg = result['error']
                        retrieval_score = 0.0
                        citation_acc = 0.0
                        groundedness = 0.0
                        relevance = 0.0
                    else:
                        answer = result.get('answer', '')
                        score = self._calculate_score(
                            answer,
                            test_query.expected_answer,
                            test_query.expected_keywords,
                        )
                        passed = score >= 0.5
                        error_msg = None

                        retrieval_score = self._compute_retrieval_score(citations)
                        citation_acc = self._compute_citation_accuracy(answer, citations)
                        groundedness = float(
                            meta.get(
                                'groundedness_estimate',
                                self._compute_groundedness(answer, citations),
                            )
                        )
                        relevance = self._compute_query_relevance(test_query.query, answer, citations)

                    similarity = self._calculate_similarity(
                        result.get('answer', ''),
                        test_query.expected_answer,
                    )

                    QueryResult.objects.create(
                        evaluation_run=eval_run,
                        test_query=test_query,
                        generated_answer=result.get('answer', ''),
                        score=round(score, 4),
                        similarity_score=round(similarity, 4),
                        retrieval_score=round(retrieval_score, 4),
                        relevance_score=round(relevance, 4),
                        citation_accuracy=round(citation_acc, 4),
                        groundedness_score=round(groundedness, 4),
                        response_time=round(response_time, 4),
                        metadata={'citations': citations, 'metadata': meta},
                        passed=passed,
                        error_message=error_msg,
                    )

                    if passed:
                        successful += 1
                    else:
                        failed += 1

                    total_score += score
                    total_similarity += similarity
                    total_time += response_time
                    total_retrieval += retrieval_score
                    total_citation_acc += citation_acc
                    total_groundedness += groundedness
                    total_relevance += relevance

                    results.append(
                        {
                            'test_query_id': test_query.id,
                            'score': round(score, 4),
                            'passed': passed,
                            'retrieval_score': round(retrieval_score, 4),
                            'citation_accuracy': round(citation_acc, 4),
                            'groundedness_score': round(groundedness, 4),
                        }
                    )
                except Exception as e:
                    failed += 1
                    QueryResult.objects.create(
                        evaluation_run=eval_run,
                        test_query=test_query,
                        generated_answer='',
                        score=0.0,
                        similarity_score=0.0,
                        response_time=0.0,
                        metadata={},
                        passed=False,
                        error_message=str(e),
                    )

            num_queries = test_queries.count()
            eval_run.successful_queries = successful
            eval_run.failed_queries = failed
            eval_run.average_score = round(total_score / num_queries, 4) if num_queries else 0.0
            eval_run.average_similarity = round(total_similarity / num_queries, 4) if num_queries else 0.0
            eval_run.average_response_time = round(total_time / num_queries, 4) if num_queries else 0.0
            eval_run.avg_retrieval_score = round(total_retrieval / num_queries, 4) if num_queries else 0.0
            eval_run.avg_citation_accuracy = round(total_citation_acc / num_queries, 4) if num_queries else 0.0
            eval_run.avg_groundedness = round(total_groundedness / num_queries, 4) if num_queries else 0.0
            eval_run.avg_relevance = round(total_relevance / num_queries, 4) if num_queries else 0.0
            eval_run.results = results
            eval_run.completed_at = timezone.now()
            eval_run.save()

        return Response(EvaluationRunSerializer(eval_run).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=['get'], url_path='compare')
    def compare_runs(self, request):
        """Compare two evaluation runs (versions/configs) side-by-side."""
        run_a_id = request.query_params.get('run_a')
        run_b_id = request.query_params.get('run_b')
        if not run_a_id or not run_b_id:
            return Response(
                {'error': 'Provide run_a and run_b query parameters.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        run_a = get_object_or_404(EvaluationRun, id=run_a_id)
        run_b = get_object_or_404(EvaluationRun, id=run_b_id)

        deltas = {
            'average_score': round(run_b.average_score - run_a.average_score, 4),
            'average_similarity': round(run_b.average_similarity - run_a.average_similarity, 4),
            'avg_retrieval_score': round(run_b.avg_retrieval_score - run_a.avg_retrieval_score, 4),
            'avg_citation_accuracy': round(run_b.avg_citation_accuracy - run_a.avg_citation_accuracy, 4),
            'avg_groundedness': round(run_b.avg_groundedness - run_a.avg_groundedness, 4),
            'avg_relevance': round(run_b.avg_relevance - run_a.avg_relevance, 4),
            'average_response_time': round(run_b.average_response_time - run_a.average_response_time, 4),
        }

        res_a = {r.test_query_id: r for r in run_a.query_results.select_related('test_query')}
        res_b = {r.test_query_id: r for r in run_b.query_results.select_related('test_query')}
        per_query = []
        for qid in sorted(set(res_a.keys()) | set(res_b.keys())):
            ra = res_a.get(qid)
            rb = res_b.get(qid)
            per_query.append(
                {
                    'test_query_id': qid,
                    'query': (rb or ra).test_query.query,
                    'score_a': ra.score if ra else None,
                    'score_b': rb.score if rb else None,
                    'delta': round((rb.score if rb else 0) - (ra.score if ra else 0), 4),
                }
            )

        return Response(
            {
                'run_a': EvaluationRunListSerializer(run_a).data,
                'run_b': EvaluationRunListSerializer(run_b).data,
                'deltas': deltas,
                'per_query': per_query,
            }
        )

    @action(detail=False, methods=['get'], url_path='live-metrics')
    def live_metrics(self, request):
        """Aggregate real production AI quality telemetry from chat messages & user feedback."""
        workspace_id = request.query_params.get('workspace_id')
        ws_ids = get_accessible_workspaces(request.user).values_list('id', flat=True)
        msgs = ChatMessage.objects.filter(
            role=ChatMessage.Role.ASSISTANT,
            session__workspace_id__in=ws_ids,
        )
        if workspace_id:
            msgs = msgs.filter(session__workspace_id=workspace_id)

        total_responses = msgs.count()
        cited_count = 0
        insufficient_count = 0
        latencies = []
        groundedness_scores = []

        for m in msgs[:500]:
            meta = m.metadata or {}
            if meta.get('citations'):
                cited_count += 1
            if meta.get('has_sufficient_evidence') is False:
                insufficient_count += 1
            if meta.get('response_time_ms') is not None:
                latencies.append(float(meta['response_time_ms']))
            if meta.get('groundedness_estimate') is not None:
                groundedness_scores.append(float(meta['groundedness_estimate']))

        fb_qs = MessageFeedback.objects.filter(message__in=msgs)
        fb_agg = fb_qs.aggregate(
            total=Count('id'),
            helpful=Count('id', filter=Q(is_helpful=True)),
            avg_rating=Avg('rating'),
        )

        return Response(
            {
                'total_ai_responses': total_responses,
                'citation_coverage_rate': round(cited_count / total_responses, 4) if total_responses else 0.0,
                'insufficient_evidence_count': insufficient_count,
                'avg_response_time_ms': round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
                'avg_groundedness': round(sum(groundedness_scores) / len(groundedness_scores), 4) if groundedness_scores else 0.0,
                'feedback_total': fb_agg['total'] or 0,
                'helpful_rate': round((fb_agg['helpful'] or 0) / fb_agg['total'], 4) if fb_agg['total'] else 0.0,
                'avg_user_rating': round(float(fb_agg['avg_rating']), 2) if fb_agg['avg_rating'] else None,
            }
        )

    def _compute_retrieval_score(self, citations: list) -> float:
        scores = [float(c.get('score', 0.0)) for c in citations if c.get('score') is not None]
        if not scores:
            return 1.0 if citations else 0.0
        return min(1.0, sum(scores) / len(scores))

    def _compute_citation_accuracy(self, answer: str, citations: list) -> float:
        if not citations:
            return 0.0
        ans_tokens = set(tokenize_multilingual(answer))
        if not ans_tokens:
            return 0.0
        supported = 0
        for c in citations:
            snippet_tokens = set(tokenize_multilingual(c.get('full_text') or c.get('snippet', '')))
            if ans_tokens & snippet_tokens:
                supported += 1
        return supported / len(citations)

    def _compute_groundedness(self, answer: str, citations: list) -> float:
        ans_tokens = [t for t in tokenize_multilingual(answer) if len(t) > 3]
        if not ans_tokens or not citations:
            return 0.0
        ctx_tokens = set()
        for c in citations:
            ctx_tokens.update(tokenize_multilingual(c.get('full_text') or c.get('snippet', '')))
        return sum(1 for t in ans_tokens if t in ctx_tokens) / len(ans_tokens)

    def _compute_query_relevance(self, query: str, answer: str, citations: list) -> float:
        q_tokens = {t for t in tokenize_multilingual(query) if len(t) > 2}
        if not q_tokens:
            return 0.0
        combined = set(tokenize_multilingual(answer))
        for c in citations:
            combined.update(tokenize_multilingual(c.get('snippet', '')))
        return len(q_tokens & combined) / len(q_tokens)

    def _calculate_score(
        self,
        generated_answer: str,
        expected_answer: str,
        expected_keywords: list,
    ) -> float:
        """Calculate score based on keyword presence and answer quality."""
        if not generated_answer:
            return 0.0

        score = 0.0
        generated_lower = generated_answer.lower()

        if expected_keywords:
            keywords_found = sum(
                1 for keyword in expected_keywords if keyword.lower() in generated_lower
            )
            keyword_score = keywords_found / len(expected_keywords)
            score += keyword_score * 0.7

        if expected_answer:
            similarity = self._calculate_similarity(generated_answer, expected_answer)
            score += similarity * 0.3

        return min(score, 1.0)

    def _calculate_similarity(self, text1: str, text2: str) -> float:
        """Calculate simple word overlap similarity."""
        if not text1 or not text2:
            return 0.0

        words1 = set(text1.lower().split())
        words2 = set(text2.lower().split())

        if not words1 or not words2:
            return 0.0

        intersection = words1.intersection(words2)
        union = words1.union(words2)
        return len(intersection) / len(union) if union else 0.0


class QueryResultViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only ViewSet for query results."""

    queryset = QueryResult.objects.all()
    serializer_class = QueryResultSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        eval_run_id = self.request.query_params.get('evaluation_run_id')
        if eval_run_id:
            queryset = queryset.filter(evaluation_run_id=eval_run_id)
        return queryset
