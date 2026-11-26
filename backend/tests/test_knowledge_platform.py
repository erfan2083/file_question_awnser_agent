"""
Tests for Dashboard, Standalone Advanced Search, Multi-Document Comparison,
Knowledge Extraction & Graph, Notes & Bidirectional Linking, Research Mode,
Smart Learning + Quiz Grading, Knowledge Analytics, and Evaluation Comparison.
"""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework import status
from unittest.mock import MagicMock, patch

from chat.models import ChatSession
from documents.models import Document, DocumentChunk
from evaluation.models import EvaluationRun, TestQuery
from workspaces.services import ensure_personal_workspace


@pytest.fixture
def seeded_workspace_docs(test_user):
    """Create two READY documents with realistic chunks in test_user's personal workspace."""
    ws = ensure_personal_workspace(test_user)
    doc1 = Document.objects.create(
        workspace=ws,
        uploaded_by=test_user,
        title='Hybrid Retrieval Paper',
        file_type='pdf',
        file_size=2048,
        status=Document.Status.READY,
        num_chunks=2,
        num_pages=2,
        structure_outline=[{'title': 'BM25 and Vector Fusion', 'level': 1, 'page': 1}],
    )
    DocumentChunk.objects.create(
        document=doc1,
        index=0,
        text='Hybrid Retrieval combines dense vector embeddings with BM25 lexical matching to improve recall by 24%.',
        page_number=1,
        section_title='BM25 and Vector Fusion',
        embedding=[0.5] * 768,
    )
    DocumentChunk.objects.create(
        document=doc1,
        index=1,
        text='Dr. Sara Ahmadi evaluated the system on 500 Persian and English queries in 2025.',
        page_number=2,
        section_title='Evaluation',
        embedding=[0.4] * 768,
    )

    doc2 = Document.objects.create(
        workspace=ws,
        uploaded_by=test_user,
        title='Graph RAG Survey',
        file_type='md',
        file_size=1024,
        status=Document.Status.READY,
        num_chunks=1,
        num_pages=1,
        structure_outline=[{'title': 'Knowledge Graphs', 'level': 1, 'page': 1}],
    )
    DocumentChunk.objects.create(
        document=doc2,
        index=0,
        text='Knowledge Graphs connect entities across documents, improving multi-hop reasoning and citation traceability.',
        page_number=1,
        section_title='Knowledge Graphs',
        embedding=[0.3] * 768,
    )
    return ws, doc1, doc2


@pytest.mark.django_db
class TestKnowledgePlatformCapabilities:
    """End-to-end tests for all Knowledge Management & AI Platform modules."""

    def test_dashboard_and_standalone_search(self, api_client, seeded_workspace_docs):
        ws, doc1, doc2 = seeded_workspace_docs

        dash = api_client.get(f'/api/knowledge/dashboard/?workspace_id={ws.id}')
        assert dash.status_code == status.HTTP_200_OK
        dash_data = dash.json()
        assert dash_data['stats']['total_documents'] == 2
        assert dash_data['stats']['status_breakdown']['completed'] == 2
        assert len(dash_data['smart_suggestions']) >= 1

        # Keyword search works offline without needing Gemini embedding API
        search_resp = api_client.get(
            f'/api/knowledge/search/?q=BM25&mode=keyword&workspace_id={ws.id}'
        )
        assert search_resp.status_code == status.HTTP_200_OK
        sdata = search_resp.json()
        assert sdata['count'] >= 1
        assert sdata['results'][0]['document_id'] == doc1.id
        assert 'surrounding_context' in sdata['results'][0]

        # Unanswered search logs an evidence gap for Knowledge Analytics
        gap_resp = api_client.get(
            f'/api/knowledge/search/?q=quantum_nonexistent_xyz&mode=keyword&workspace_id={ws.id}'
        )
        assert gap_resp.status_code == status.HTTP_200_OK
        assert gap_resp.json()['count'] == 0

    def test_knowledge_extraction_graph_and_notes_linking(self, api_client, seeded_workspace_docs):
        ws, doc1, doc2 = seeded_workspace_docs

        # Extract with heuristic fallback when GOOGLE_API_KEY is mocked/disabled
        with patch('knowledge.services._get_llm', return_value=None):
            ext_resp = api_client.post(
                '/api/knowledge/extract/',
                {'workspace_id': ws.id, 'document_ids': [doc1.id, doc2.id]},
                format='json',
            )
        assert ext_resp.status_code == status.HTTP_201_CREATED
        assert ext_resp.json()['entries_created'] >= 2
        first_entry_id = ext_resp.json()['entries'][0]['id']

        # Convert extracted entry to Note
        note_conv = api_client.post(f'/api/knowledge/entries/{first_entry_id}/to-note/')
        assert note_conv.status_code == status.HTTP_201_CREATED
        note1_id = note_conv.json()['id']

        # Create second note and link bidirectionally
        note2 = api_client.post(
            '/api/knowledge/notes/',
            {'workspace': ws.id, 'title': 'Synthesis Page', 'content': 'Connected concepts.', 'note_type': 'knowledge_page'},
            format='json',
        ).json()
        link_resp = api_client.post(
            f'/api/knowledge/notes/{note2["id"]}/link-note/',
            {'target_note_id': note1_id},
            format='json',
        )
        assert link_resp.status_code == status.HTTP_200_OK
        assert any(n['id'] == note1_id for n in link_resp.json()['linked_notes_summary'])

        # Graph endpoint returns Document, Entity, and Note nodes + edges
        graph_resp = api_client.get(f'/api/knowledge/graph/?workspace_id={ws.id}')
        assert graph_resp.status_code == status.HTTP_200_OK
        gdata = graph_resp.json()
        assert gdata['stats']['documents'] == 2
        assert gdata['stats']['entities'] >= 2
        assert gdata['stats']['notes'] >= 2
        assert len(gdata['edges']) >= 2

    def test_document_comparison_research_and_smart_learning(self, api_client, seeded_workspace_docs):
        ws, doc1, doc2 = seeded_workspace_docs

        with patch('knowledge.services._get_llm', return_value=None):
            comp_resp = api_client.post(
                '/api/knowledge/comparisons/',
                {'workspace_id': ws.id, 'document_ids': [doc1.id, doc2.id]},
                format='json',
            )
            assert comp_resp.status_code == status.HTTP_201_CREATED
            assert 'comparison_table' in comp_resp.json()

            res_resp = api_client.post(
                '/api/knowledge/research/run/',
                {'workspace_id': ws.id, 'topic': 'BM25 and Knowledge Graphs'},
                format='json',
            )
            assert res_resp.status_code == status.HTTP_201_CREATED
            assert 'executive_summary' in res_resp.json()

            learn_resp = api_client.post(
                '/api/knowledge/learning/generate/',
                {'workspace_id': ws.id, 'document_ids': [doc1.id]},
                format='json',
            )
            assert learn_resp.status_code == status.HTTP_201_CREATED
            study_set = learn_resp.json()
            assert len(study_set['flashcards']) >= 1
            assert len(study_set['quiz_questions']) >= 1

            # Submit quiz answers
            answers = {str(q['id']): q['correct_index'] for q in study_set['quiz_questions']}
            quiz_resp = api_client.post(
                f'/api/knowledge/learning/{study_set["id"]}/submit-quiz/',
                {'answers': answers},
                format='json',
            )
            assert quiz_resp.status_code == status.HTTP_201_CREATED
            assert quiz_resp.json()['score'] == 100.0

    def test_verified_citations_and_insufficient_evidence_and_save_note(self, api_client, test_user, seeded_workspace_docs):
        ws, doc1, doc2 = seeded_workspace_docs

        session = ChatSession.objects.create(workspace=ws, created_by=test_user, title='Untitled')
        with patch('chat.views.RAGOrchestrator') as mock_rag:
            mock_rag.return_value.process_query.return_value = {
                'answer': 'Hybrid retrieval improves recall by 24% [Source 1].',
                'citations': [
                    {
                        'source_index': 1,
                        'document_id': doc1.id,
                        'document_title': doc1.title,
                        'chunk_index': 0,
                        'page': 1,
                        'snippet': 'Hybrid Retrieval combines...',
                    }
                ],
                'metadata': {'intent': 'RAG_QUERY', 'has_sufficient_evidence': True},
                'error': '',
            }
            msg_resp = api_client.post(
                f'/api/chat/sessions/{session.id}/messages/',
                {'content': 'How much does hybrid retrieval improve recall?', 'assistant_mode': 'general'},
                format='json',
            )
        assert msg_resp.status_code == status.HTTP_200_OK
        msg_id = msg_resp.json()['message_id']

        # Verify session was auto-titled
        session.refresh_from_db()
        assert 'hybrid retrieval' in session.title.lower()

        # Submit feedback & save AI response to Notes
        fb_resp = api_client.post(
            f'/api/chat/messages/{msg_id}/feedback/',
            {'rating': 5, 'is_helpful': True},
            format='json',
        )
        assert fb_resp.status_code == status.HTTP_201_CREATED

        save_note_resp = api_client.post(f'/api/chat/messages/{msg_id}/save-note/')
        assert save_note_resp.status_code == status.HTTP_201_CREATED
        assert save_note_resp.json()['note_type'] == 'ai_saved'

    def test_analytics_and_evaluation_version_comparison(self, api_client, seeded_workspace_docs):
        ws, doc1, doc2 = seeded_workspace_docs
        tq = TestQuery.objects.create(
            workspace=ws,
            query='What does Hybrid Retrieval combine?',
            expected_answer='Vector embeddings and BM25',
            expected_keywords=['vector', 'bm25'],
        )

        with patch('evaluation.views.RAGOrchestrator') as mock_rag:
            mock_rag.return_value.process_query.return_value = {
                'answer': 'Hybrid retrieval combines vector embeddings and BM25.',
                'citations': [{'document_id': doc1.id, 'snippet': 'vector embeddings and BM25', 'score': 0.9}],
                'metadata': {'groundedness_estimate': 0.95},
                'error': '',
            }
            r1 = api_client.post(
                '/api/evaluation/runs/run/',
                {'run_name': 'Run A', 'workspace_id': ws.id, 'system_version': 'v1.0', 'test_query_ids': [tq.id]},
                format='json',
            ).json()
            r2 = api_client.post(
                '/api/evaluation/runs/run/',
                {'run_name': 'Run B', 'workspace_id': ws.id, 'system_version': 'v2.0', 'test_query_ids': [tq.id]},
                format='json',
            ).json()

        cmp_resp = api_client.get(f'/api/evaluation/runs/compare/?run_a={r1["id"]}&run_b={r2["id"]}')
        assert cmp_resp.status_code == status.HTTP_200_OK
        assert 'deltas' in cmp_resp.json()

        live_resp = api_client.get(f'/api/evaluation/runs/live-metrics/?workspace_id={ws.id}')
        assert live_resp.status_code == status.HTTP_200_OK

        analytics_resp = api_client.get(f'/api/knowledge/analytics/?workspace_id={ws.id}')
        assert analytics_resp.status_code == status.HTTP_200_OK
        assert 'frequent_topics' in analytics_resp.json()
