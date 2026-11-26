"""
Tests for Per-User AI Model Connections (BYOK Multi-Provider):
- Encrypted storage & masked API serialization
- Provider catalog & validation
- Strict per-user isolation (User B cannot access/test/delete User A's keys)
- Default model switching
- UnifiedChatLLM & Embedding dimension adaptation across Gemini, OpenAI, Anthropic, Ollama
- RAGOrchestrator & DocumentProcessor per-user model resolution & fallback control
"""

import pytest
from django.test import override_settings
from rest_framework import status
from unittest.mock import MagicMock, patch

from rag.providers import (
    UnifiedChatLLM,
    fit_embedding_dimensions,
    generate_embedding_for_connection,
    resolve_user_ai_connections,
)
from rag.services import RAGOrchestrator
from documents.services import DocumentProcessor
from workspaces.models import UserAIModelConnection


@pytest.mark.django_db
class TestUserAIModelConnectionsAPI:
    """Test CRUD, encryption, masking, isolation, and default switching."""

    def test_provider_catalog_lists_supported_providers(self, api_client):
        resp = api_client.get('/api/ai-models/catalog/')
        assert resp.status_code == status.HTTP_200_OK
        provider_ids = [p['id'] for p in resp.json()['providers']]
        for expected in ['gemini', 'openai', 'anthropic', 'openrouter', 'groq', 'ollama', 'openai_compatible']:
            assert expected in provider_ids

    def test_create_encrypts_key_and_isolates_users(self, api_client, second_client, test_user):
        raw_secret = 'sk-test-super-secret-value-9876'
        create_resp = api_client.post(
            '/api/ai-models/',
            {
                'name': 'My OpenAI',
                'provider': 'openai',
                'api_key': raw_secret,
                'chat_model': 'gpt-4o-mini',
                'embedding_model': 'text-embedding-3-small',
            },
            format='json',
        )
        assert create_resp.status_code == status.HTTP_201_CREATED
        data = create_resp.json()
        assert data['has_api_key'] is True
        assert raw_secret not in str(data)
        assert data['api_key_masked'].endswith('9876')
        assert data['is_default_chat'] is True
        assert data['is_default_embedding'] is True

        # Verify DB stores encrypted ciphertext, not plaintext
        conn = UserAIModelConnection.objects.get(id=data['id'])
        assert conn.api_key_encrypted != raw_secret
        assert conn.get_api_key() == raw_secret

        # User 2 cannot list, view, test, or delete User 1's connection
        assert second_client.get('/api/ai-models/').json()['results'] == [] if 'results' in second_client.get('/api/ai-models/').json() else second_client.get('/api/ai-models/').json() == []
        assert second_client.get(f'/api/ai-models/{conn.id}/').status_code == status.HTTP_404_NOT_FOUND
        assert second_client.post(f'/api/ai-models/{conn.id}/test/').status_code == status.HTTP_404_NOT_FOUND
        assert second_client.delete(f'/api/ai-models/{conn.id}/').status_code == status.HTTP_404_NOT_FOUND

    def test_ollama_allows_no_api_key_and_set_default(self, api_client):
        r1 = api_client.post(
            '/api/ai-models/',
            {
                'name': 'Cloud Anthropic',
                'provider': 'anthropic',
                'api_key': 'sk-ant-1234567890',
                'chat_model': 'claude-3-5-sonnet-latest',
            },
            format='json',
        )
        assert r1.status_code == status.HTTP_201_CREATED

        r2 = api_client.post(
            '/api/ai-models/',
            {
                'name': 'Local Ollama',
                'provider': 'ollama',
                'chat_model': 'llama3.2',
                'embedding_model': 'nomic-embed-text',
            },
            format='json',
        )
        assert r2.status_code == status.HTTP_201_CREATED
        id2 = r2.json()['id']

        set_resp = api_client.post(
            f'/api/ai-models/{id2}/set-default/',
            {'is_default_chat': True},
            format='json',
        )
        assert set_resp.status_code == status.HTTP_200_OK
        assert set_resp.json()['is_default_chat'] is True
        assert UserAIModelConnection.objects.get(id=r1.json()['id']).is_default_chat is False

    @patch('rag.providers.requests.post')
    def test_live_connection_test_endpoint(self, mock_post, api_client):
        mock_resp = MagicMock()
        mock_resp.ok = True
        mock_resp.json.return_value = {'choices': [{'message': {'content': 'OK'}}]}
        mock_post.return_value = mock_resp

        create_resp = api_client.post(
            '/api/ai-models/',
            {
                'name': 'Groq Fast',
                'provider': 'groq',
                'api_key': 'gsk_test_1234567890',
                'chat_model': 'llama-3.3-70b-versatile',
            },
            format='json',
        )
        conn_id = create_resp.json()['id']

        test_resp = api_client.post(f'/api/ai-models/{conn_id}/test/')
        assert test_resp.status_code == status.HTTP_200_OK
        assert test_resp.json()['test']['status'] == 'ok'
        assert test_resp.json()['connection']['last_test_status'] == 'ok'


@pytest.mark.django_db
class TestMultiProviderRuntimeAndOrchestration:
    """Test UnifiedChatLLM, embedding dimension fitting, and RAG/Document resolution."""

    def test_fit_embedding_dimensions(self):
        exact = fit_embedding_dimensions([0.1] * 768, 768)
        assert len(exact) == 768

        larger = fit_embedding_dimensions([1.0] * 1536, 768)
        assert len(larger) == 768

        smaller = fit_embedding_dimensions([1.0] * 384, 768)
        assert len(smaller) == 768

    @patch('rag.providers.requests.post')
    def test_unified_llm_dispatches_per_provider(self, mock_post, test_user):
        # Anthropic
        ant_conn = UserAIModelConnection(
            user=test_user,
            name='Claude',
            provider='anthropic',
            chat_model='claude-3-5-sonnet-latest',
        )
        ant_conn.set_api_key('sk-ant-key-9999')
        ant_conn.save()

        mock_post.return_value = MagicMock(
            ok=True,
            json=lambda: {'content': [{'type': 'text', 'text': 'Claude answer'}]},
        )
        out = UnifiedChatLLM(ant_conn).invoke('Hello')
        assert out.content == 'Claude answer'
        assert mock_post.call_args[1]['headers']['x-api-key'] == 'sk-ant-key-9999'

        # Gemini
        gem_conn = UserAIModelConnection(
            user=test_user,
            name='Gemini',
            provider='gemini',
            base_url='https://generativelanguage.googleapis.com/v1beta',
            chat_model='gemini-2.5-flash',
            embedding_model='models/text-embedding-004',
        )
        gem_conn.set_api_key('AIzaUserPersonalKey12345')
        gem_conn.save()

        mock_post.return_value = MagicMock(
            ok=True,
            json=lambda: {'candidates': [{'content': {'parts': [{'text': 'Gemini answer'}]}}]},
        )
        out_gem = UnifiedChatLLM(gem_conn).invoke('Hi')
        assert out_gem.content == 'Gemini answer'
        assert mock_post.call_args[1]['headers']['x-goog-api-key'] == 'AIzaUserPersonalKey12345'

        # Embedding via OpenAI
        oa_conn = UserAIModelConnection(
            user=test_user,
            name='OpenAI',
            provider='openai',
            base_url='https://api.openai.com/v1',
            chat_model='gpt-4o-mini',
            embedding_model='text-embedding-3-small',
        )
        oa_conn.set_api_key('sk-oa-personal-12345')
        oa_conn.save()

        mock_post.return_value = MagicMock(
            ok=True,
            json=lambda: {'data': [{'embedding': [0.2] * 768}]},
        )
        vec = generate_embedding_for_connection(oa_conn, 'test text')
        assert len(vec) == 768
        assert mock_post.call_args[1]['headers']['Authorization'] == 'Bearer sk-oa-personal-12345'

    def test_rag_and_processor_resolve_user_models_and_respect_fallback_setting(self, test_user, second_user):
        conn = UserAIModelConnection(
            user=test_user,
            name='User1 OpenAI',
            provider='openai',
            base_url='https://api.openai.com/v1',
            chat_model='gpt-4o-mini',
            embedding_model='text-embedding-3-small',
            is_default_chat=True,
            is_default_embedding=True,
        )
        conn.set_api_key('sk-user1-key-1111')
        conn.save()

        orch = RAGOrchestrator(user=test_user)
        assert isinstance(orch.llm, UnifiedChatLLM)
        assert orch.active_chat_connection.id == conn.id
        assert orch.active_embedding_connection.id == conn.id

        proc = DocumentProcessor(user=test_user)
        assert proc.embedding_connection.id == conn.id

        # User 2 has NO models connected; with ALLOW_SYSTEM_AI_FALLBACK=False -> clear error
        with override_settings(ALLOW_SYSTEM_AI_FALLBACK=False):
            orch2 = RAGOrchestrator(user=second_user)
            assert orch2.llm is None
            chat_c, emb_c = resolve_user_ai_connections(second_user)
            assert chat_c is None
            assert emb_c is None

    @patch('rag.providers.requests.post')
    def test_gemini_chat_and_embedding_fallback_on_404_or_503(self, mock_post, test_user):
        gem_conn = UserAIModelConnection(
            user=test_user,
            name='Legacy Gemini',
            provider='gemini',
            base_url='https://generativelanguage.googleapis.com/v1beta',
            chat_model='gemini-2.5-flash',
            embedding_model='models/text-embedding-004',
        )
        gem_conn.set_api_key('AIzaTestFallbackKey12345')
        gem_conn.save()

        # Primary 404 -> fallback 503 -> next fallback 200
        mock_post.side_effect = [
            MagicMock(ok=False, status_code=404, json=lambda: {'error': {'message': 'not found'}}, text='not found'),
            MagicMock(ok=False, status_code=503, json=lambda: {'error': {'message': 'busy'}}, text='busy'),
            MagicMock(ok=True, status_code=200, json=lambda: {'candidates': [{'content': {'parts': [{'text': 'Fallback OK'}]}}]}),
        ]
        out = UnifiedChatLLM(gem_conn).invoke('Hi')
        assert out.content == 'Fallback OK'
        assert mock_post.call_count == 3

        # Embedding: primary 404 -> gemini-embedding-001 200
        mock_post.reset_mock()
        mock_post.side_effect = [
            MagicMock(ok=False, status_code=404, json=lambda: {'error': {'message': 'not found'}}, text='not found'),
            MagicMock(ok=True, status_code=200, json=lambda: {'embedding': {'values': [0.5] * 768}}),
        ]
        vec = generate_embedding_for_connection(gem_conn, 'hello')
        assert len(vec) == 768
        assert 'models/gemini-embedding-001:embedContent' in mock_post.call_args_list[1][0][0]
