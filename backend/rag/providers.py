"""
Unified Multi-Provider AI Runtime for Per-User Model Connections (BYOK).

Supports:
- Google Gemini
- OpenAI
- Anthropic Claude
- OpenRouter
- Groq
- Ollama (Local)
- OpenAI-Compatible Custom Endpoints (DeepSeek, AvalAI, vLLM, LM Studio, etc.)
"""

import base64
import io
import json
import math
import time
from types import SimpleNamespace
from typing import Any, Dict, Iterator, List, Optional, Tuple

import requests
from django.utils import timezone


GEMINI_CHAT_FALLBACKS = [
    'gemini-3.5-flash-lite',
    'gemini-flash-lite-latest',
    'gemini-3.1-flash-lite',
    'gemini-3.8-flash',
]
GEMINI_EMBEDDING_FALLBACK = 'models/gemini-embedding-001'


PROVIDER_CATALOG: List[Dict[str, Any]] = [
    {
        'id': 'gemini',
        'label': 'Google Gemini',
        'description': 'Gemini 3.8 / 3.5 Flash & Flash-Lite, gemini-embedding-001, and multimodal OCR.',
        'requires_api_key': True,
        'supports_chat': True,
        'supports_embedding': True,
        'supports_vision': True,
        'default_base_url': 'https://generativelanguage.googleapis.com/v1beta',
        'chat_models': ['gemini-3.5-flash-lite', 'gemini-3.8-flash', 'gemini-flash-lite-latest', 'gemini-3.1-flash-lite'],
        'embedding_models': ['models/gemini-embedding-001'],
        'vision_models': ['gemini-3.5-flash-lite', 'gemini-3.8-flash', 'gemini-flash-lite-latest'],
    },
    {
        'id': 'openai',
        'label': 'OpenAI',
        'description': 'GPT-4o / GPT-4.1 / o3-mini chat, embeddings, and vision OCR.',
        'requires_api_key': True,
        'supports_chat': True,
        'supports_embedding': True,
        'supports_vision': True,
        'default_base_url': 'https://api.openai.com/v1',
        'chat_models': ['gpt-4o-mini', 'gpt-4o', 'gpt-4.1-mini', 'gpt-4.1', 'o3-mini'],
        'embedding_models': ['text-embedding-3-small', 'text-embedding-3-large'],
        'vision_models': ['gpt-4o-mini', 'gpt-4o'],
    },
    {
        'id': 'anthropic',
        'label': 'Anthropic Claude',
        'description': 'Claude 3.7 Sonnet / 3.5 Sonnet / Haiku reasoning and vision.',
        'requires_api_key': True,
        'supports_chat': True,
        'supports_embedding': False,
        'supports_vision': True,
        'default_base_url': 'https://api.anthropic.com/v1',
        'chat_models': ['claude-3-7-sonnet-latest', 'claude-3-5-sonnet-latest', 'claude-3-5-haiku-latest'],
        'embedding_models': [],
        'vision_models': ['claude-3-7-sonnet-latest', 'claude-3-5-sonnet-latest'],
    },
    {
        'id': 'openrouter',
        'label': 'OpenRouter',
        'description': 'Unified gateway to OpenAI, Claude, Gemini, DeepSeek, and Llama models.',
        'requires_api_key': True,
        'supports_chat': True,
        'supports_embedding': True,
        'supports_vision': True,
        'default_base_url': 'https://openrouter.ai/api/v1',
        'chat_models': [
            'openai/gpt-4o-mini',
            'anthropic/claude-3.5-sonnet',
            'google/gemini-2.5-flash',
            'deepseek/deepseek-chat',
            'meta-llama/llama-3.3-70b-instruct',
        ],
        'embedding_models': ['openai/text-embedding-3-small'],
        'vision_models': ['openai/gpt-4o-mini', 'google/gemini-2.5-flash'],
    },
    {
        'id': 'groq',
        'label': 'Groq',
        'description': 'Ultra-fast inference for Llama 3.3 and Mixtral models.',
        'requires_api_key': True,
        'supports_chat': True,
        'supports_embedding': False,
        'supports_vision': False,
        'default_base_url': 'https://api.groq.com/openai/v1',
        'chat_models': ['llama-3.3-70b-versatile', 'llama-3.1-8b-instant', 'mixtral-8x7b-32768'],
        'embedding_models': [],
        'vision_models': [],
    },
    {
        'id': 'ollama',
        'label': 'Ollama (Local)',
        'description': 'Self-hosted private models via local Ollama server (no API key needed).',
        'requires_api_key': False,
        'supports_chat': True,
        'supports_embedding': True,
        'supports_vision': False,
        'default_base_url': 'http://localhost:11434',
        'chat_models': ['llama3.2', 'qwen2.5', 'mistral', 'gemma2'],
        'embedding_models': ['nomic-embed-text', 'mxbai-embed-large'],
        'vision_models': [],
    },
    {
        'id': 'openai_compatible',
        'label': 'OpenAI-Compatible Custom',
        'description': 'Any custom OpenAI-compatible gateway (AvalAI, DeepSeek, vLLM, LM Studio).',
        'requires_api_key': False,
        'supports_chat': True,
        'supports_embedding': True,
        'supports_vision': True,
        'default_base_url': '',
        'chat_models': [],
        'embedding_models': [],
        'vision_models': [],
    },
]

PROVIDER_MAP: Dict[str, Dict[str, Any]] = {p['id']: p for p in PROVIDER_CATALOG}


def fit_embedding_dimensions(vector: List[float], target_dim: int = 768) -> List[float]:
    """Normalize any provider embedding vector to exact `target_dim` (768) for pgvector."""
    if not vector:
        return [0.0] * target_dim
    floats = [float(x) for x in vector]
    if len(floats) == target_dim:
        return floats
    if len(floats) > target_dim:
        sliced = floats[:target_dim]
    else:
        sliced = floats + [0.0] * (target_dim - len(floats))
    norm = math.sqrt(sum(v * v for v in sliced))
    if norm > 0:
        return [v / norm for v in sliced]
    return sliced


def _clean_base_url(connection) -> str:
    meta = PROVIDER_MAP.get(connection.provider, {})
    url = (connection.base_url or meta.get('default_base_url') or '').strip()
    return url.rstrip('/')


def _extract_error_message(response: requests.Response) -> str:
    try:
        payload = response.json()
        if isinstance(payload, dict):
            err = payload.get('error')
            if isinstance(err, dict):
                return err.get('message') or str(err)
            if err:
                return str(err)
            return payload.get('message') or response.text[:300]
    except Exception:
        pass
    return response.text[:300] or f'HTTP {response.status_code}'


class UnifiedChatLLM:
    """Provider-agnostic chat client bound to a specific UserAIModelConnection."""

    def __init__(self, connection, temperature: Optional[float] = None, timeout: int = 60):
        self.connection = connection
        self.provider = connection.provider
        self.model_name = (connection.chat_model or '').strip()
        self.temperature = (
            float(temperature)
            if temperature is not None
            else float(getattr(connection, 'temperature', 0.2))
        )
        self.timeout = timeout

    def invoke(self, prompt: str) -> SimpleNamespace:
        """Invoke the user's connected chat model and return an object with `.content`."""
        if not self.model_name:
            raise RuntimeError(f"No chat model configured for connection '{self.connection.name}'.")

        api_key = self.connection.get_api_key()
        base_url = _clean_base_url(self.connection)
        extra_headers = dict(getattr(self.connection, 'extra_headers', {}) or {})

        if self.provider == 'gemini':
            primary_id = self.model_name.replace('models/', '')
            candidates = [primary_id] + [m for m in GEMINI_CHAT_FALLBACKS if m != primary_id]
            headers = {'Content-Type': 'application/json', 'x-goog-api-key': api_key, **extra_headers}
            payload = {
                'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
                'generationConfig': {'temperature': self.temperature},
            }
            last_error = None
            for idx, model_id in enumerate(candidates):
                url = f"{base_url}/models/{model_id}:generateContent"
                req_timeout = self.timeout if idx == 0 else min(self.timeout, 20)
                try:
                    resp = requests.post(url, json=payload, headers=headers, timeout=req_timeout)
                except requests.exceptions.RequestException as exc:
                    last_error = f"Gemini request error ({model_id}): {exc}"
                    continue
                if resp.ok:
                    data = resp.json()
                    candidates_out = data.get('candidates') or []
                    if not candidates_out:
                        raise RuntimeError('Gemini returned no candidates.')
                    parts = (candidates_out[0].get('content') or {}).get('parts') or []
                    text = ''.join(p.get('text', '') for p in parts)
                    return SimpleNamespace(content=text)
                last_error = f"Gemini error ({resp.status_code}): {_extract_error_message(resp)}"
                if getattr(resp, 'status_code', None) not in (404, 429, 503):
                    raise RuntimeError(last_error)
            raise RuntimeError(last_error or 'Gemini request failed.')

        if self.provider in ('openai', 'openrouter', 'groq', 'openai_compatible'):
            if not base_url:
                raise RuntimeError(f"Base URL is required for provider '{self.provider}'.")
            url = f"{base_url}/chat/completions"
            headers = {'Content-Type': 'application/json', **extra_headers}
            if api_key:
                headers['Authorization'] = f'Bearer {api_key}'
            payload = {
                'model': self.model_name,
                'messages': [{'role': 'user', 'content': prompt}],
                'temperature': self.temperature,
            }
            resp = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
            if not resp.ok:
                raise RuntimeError(f"{self.provider} error ({resp.status_code}): {_extract_error_message(resp)}")
            data = resp.json()
            choices = data.get('choices') or []
            if not choices:
                raise RuntimeError(f'{self.provider} returned no choices.')
            content = (choices[0].get('message') or {}).get('content', '')
            return SimpleNamespace(content=content)

        if self.provider == 'anthropic':
            url = f"{base_url}/messages"
            headers = {
                'Content-Type': 'application/json',
                'x-api-key': api_key,
                'anthropic-version': '2023-06-01',
                **extra_headers,
            }
            payload = {
                'model': self.model_name,
                'max_tokens': 4096,
                'temperature': self.temperature,
                'messages': [{'role': 'user', 'content': prompt}],
            }
            resp = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
            if not resp.ok:
                raise RuntimeError(f"Anthropic error ({resp.status_code}): {_extract_error_message(resp)}")
            data = resp.json()
            blocks = data.get('content') or []
            text = ''.join(b.get('text', '') for b in blocks if b.get('type') == 'text')
            return SimpleNamespace(content=text)

        if self.provider == 'ollama':
            url = f"{base_url}/api/chat"
            headers = {'Content-Type': 'application/json', **extra_headers}
            payload = {
                'model': self.model_name,
                'messages': [{'role': 'user', 'content': prompt}],
                'stream': False,
                'options': {'temperature': self.temperature},
            }
            resp = requests.post(url, json=payload, headers=headers, timeout=self.timeout)
            if not resp.ok:
                raise RuntimeError(f"Ollama error ({resp.status_code}): {_extract_error_message(resp)}")
            data = resp.json()
            content = (data.get('message') or {}).get('content', '')
            return SimpleNamespace(content=content)

        raise RuntimeError(f"Unsupported provider: {self.provider}")

    def stream(self, prompt: str) -> Iterator[str]:
        """Stream response text deltas from the user's connected chat model."""
        if not self.model_name:
            raise RuntimeError(f"No chat model configured for connection '{self.connection.name}'.")

        api_key = self.connection.get_api_key()
        base_url = _clean_base_url(self.connection)
        extra_headers = dict(getattr(self.connection, 'extra_headers', {}) or {})

        if self.provider == 'gemini':
            primary_id = self.model_name.replace('models/', '')
            candidates = [primary_id] + [m for m in GEMINI_CHAT_FALLBACKS if m != primary_id]
            headers = {'Content-Type': 'application/json', 'x-goog-api-key': api_key, **extra_headers}
            payload = {
                'contents': [{'role': 'user', 'parts': [{'text': prompt}]}],
                'generationConfig': {'temperature': self.temperature},
            }
            last_error = None
            for idx, model_id in enumerate(candidates):
                url = f"{base_url}/models/{model_id}:streamGenerateContent?alt=sse"
                req_timeout = self.timeout if idx == 0 else min(self.timeout, 20)
                resp = None
                try:
                    resp = requests.post(
                        url, json=payload, headers=headers, stream=True, timeout=req_timeout
                    )
                except requests.exceptions.RequestException as exc:
                    last_error = f"Gemini request error ({model_id}): {exc}"
                    continue

                if not resp.ok:
                    status_code = getattr(resp, 'status_code', None)
                    last_error = f"Gemini error ({status_code}): {_extract_error_message(resp)}"
                    resp.close()
                    if status_code not in (404, 429, 503):
                        raise RuntimeError(last_error)
                    continue

                try:
                    for raw_line in resp.iter_lines(decode_unicode=True):
                        if not raw_line or not raw_line.startswith('data: '):
                            continue
                        raw_json = raw_line[6:].strip()
                        if not raw_json or raw_json == '[DONE]':
                            continue
                        try:
                            data = json.loads(raw_json)
                        except json.JSONDecodeError:
                            continue
                        parts = ((data.get('candidates') or [{}])[0].get('content') or {}).get('parts') or []
                        text = ''.join(p.get('text', '') for p in parts)
                        if text:
                            yield text
                finally:
                    resp.close()
                return
            raise RuntimeError(last_error or 'Gemini stream failed.')

        if self.provider in ('openai', 'openrouter', 'groq', 'openai_compatible'):
            if not base_url:
                raise RuntimeError(f"Base URL is required for provider '{self.provider}'.")
            url = f"{base_url}/chat/completions"
            headers = {'Content-Type': 'application/json', **extra_headers}
            if api_key:
                headers['Authorization'] = f'Bearer {api_key}'
            payload = {
                'model': self.model_name,
                'messages': [{'role': 'user', 'content': prompt}],
                'temperature': self.temperature,
                'stream': True,
            }
            resp = requests.post(url, json=payload, headers=headers, stream=True, timeout=self.timeout)
            if not resp.ok:
                err_msg = f"{self.provider} error ({resp.status_code}): {_extract_error_message(resp)}"
                resp.close()
                raise RuntimeError(err_msg)
            try:
                for raw_line in resp.iter_lines(decode_unicode=True):
                    if not raw_line or not raw_line.startswith('data: '):
                        continue
                    raw_json = raw_line[6:].strip()
                    if raw_json == '[DONE]':
                        break
                    try:
                        data = json.loads(raw_json)
                    except json.JSONDecodeError:
                        continue
                    delta = ((data.get('choices') or [{}])[0].get('delta') or {}).get('content') or ''
                    if delta:
                        yield delta
            finally:
                resp.close()
            return

        # Fallback for providers without SSE wired (e.g., Anthropic / Ollama)
        res = self.invoke(prompt)
        full_text = res.content or ''
        pos = 0
        while pos < len(full_text):
            end = min(len(full_text), pos + 18)
            if end < len(full_text):
                space = full_text.find(' ', end)
                if space != -1 and space - pos <= 28:
                    end = space + 1
            yield full_text[pos:end]
            pos = end


def generate_embedding_for_connection(
    connection, text: str, task_type: str = 'retrieval_document', timeout: int = 45
) -> List[float]:
    """Generate a 768-dim embedding vector using the user's connected embedding provider."""
    model_name = (connection.embedding_model or '').strip()
    if not model_name:
        raise RuntimeError(f"No embedding model configured for connection '{connection.name}'.")

    api_key = connection.get_api_key()
    base_url = _clean_base_url(connection)
    extra_headers = dict(getattr(connection, 'extra_headers', {}) or {})

    if connection.provider == 'gemini':
        primary_path = model_name if model_name.startswith('models/') else f'models/{model_name}'
        candidates = [primary_path]
        if primary_path != GEMINI_EMBEDDING_FALLBACK:
            candidates.append(GEMINI_EMBEDDING_FALLBACK)
        headers = {'Content-Type': 'application/json', 'x-goog-api-key': api_key, **extra_headers}
        gemini_task = 'RETRIEVAL_QUERY' if 'query' in task_type.lower() else 'RETRIEVAL_DOCUMENT'
        last_error = None
        for idx, model_path in enumerate(candidates):
            url = f"{base_url}/{model_path}:embedContent"
            payload: Dict[str, Any] = {
                'model': model_path,
                'content': {'parts': [{'text': text}]},
                'taskType': gemini_task,
            }
            if 'gemini-embedding' in model_path:
                payload['outputDimensionality'] = 768
            req_timeout = timeout if idx == 0 else min(timeout, 20)
            try:
                resp = requests.post(url, json=payload, headers=headers, timeout=req_timeout)
            except requests.exceptions.RequestException as exc:
                last_error = f"Gemini embedding error ({model_path}): {exc}"
                continue
            if resp.ok:
                values = (resp.json().get('embedding') or {}).get('values') or []
                return fit_embedding_dimensions(values, 768)
            last_error = f"Gemini embedding error ({resp.status_code}): {_extract_error_message(resp)}"
            if getattr(resp, 'status_code', None) not in (404, 429, 503):
                raise RuntimeError(last_error)
        raise RuntimeError(last_error or 'Gemini embedding failed.')

    if connection.provider in ('openai', 'openrouter', 'openai_compatible'):
        if not base_url:
            raise RuntimeError(f"Base URL is required for provider '{connection.provider}'.")
        url = f"{base_url}/embeddings"
        headers = {'Content-Type': 'application/json', **extra_headers}
        if api_key:
            headers['Authorization'] = f'Bearer {api_key}'
        payload: Dict[str, Any] = {'model': model_name, 'input': text}
        if 'text-embedding-3' in model_name:
            payload['dimensions'] = 768
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
        if not resp.ok:
            raise RuntimeError(f"{connection.provider} embedding error ({resp.status_code}): {_extract_error_message(resp)}")
        items = resp.json().get('data') or []
        if not items:
            raise RuntimeError('Embedding response returned empty data.')
        return fit_embedding_dimensions(items[0].get('embedding') or [], 768)

    if connection.provider == 'ollama':
        url = f"{base_url}/api/embeddings"
        headers = {'Content-Type': 'application/json', **extra_headers}
        payload = {'model': model_name, 'prompt': text}
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
        if not resp.ok:
            raise RuntimeError(f"Ollama embedding error ({resp.status_code}): {_extract_error_message(resp)}")
        values = resp.json().get('embedding') or []
        return fit_embedding_dimensions(values, 768)

    raise RuntimeError(f"Provider '{connection.provider}' does not support embeddings.")


def extract_ocr_for_connection(connection, pil_image, timeout: int = 60) -> str:
    """Perform multimodal OCR on a PIL Image using the user's connected vision model."""
    model_name = (connection.vision_model or connection.chat_model or '').strip()
    if not model_name:
        raise RuntimeError(f"No vision model configured for connection '{connection.name}'.")

    buf = io.BytesIO()
    pil_image.convert('RGB').save(buf, format='PNG')
    b64_img = base64.b64encode(buf.getvalue()).decode('utf-8')
    prompt_text = 'Extract all text from this image accurately, preserving headings and lists. Return only the extracted text.'

    api_key = connection.get_api_key()
    base_url = _clean_base_url(connection)
    extra_headers = dict(getattr(connection, 'extra_headers', {}) or {})

    if connection.provider == 'gemini':
        primary_id = model_name.replace('models/', '')
        candidates = [primary_id] + [m for m in GEMINI_CHAT_FALLBACKS if m != primary_id]
        headers = {'Content-Type': 'application/json', 'x-goog-api-key': api_key, **extra_headers}
        payload = {
            'contents': [
                {
                    'role': 'user',
                    'parts': [
                        {'text': prompt_text},
                        {'inline_data': {'mime_type': 'image/png', 'data': b64_img}},
                    ],
                }
            ]
        }
        last_error = None
        for idx, model_id in enumerate(candidates):
            url = f"{base_url}/models/{model_id}:generateContent"
            req_timeout = timeout if idx == 0 else min(timeout, 20)
            try:
                resp = requests.post(url, json=payload, headers=headers, timeout=req_timeout)
            except requests.exceptions.RequestException as exc:
                last_error = f"Gemini OCR error ({model_id}): {exc}"
                continue
            if resp.ok:
                candidates_out = resp.json().get('candidates') or []
                parts = ((candidates_out[0].get('content') or {}).get('parts') or []) if candidates_out else []
                return ''.join(p.get('text', '') for p in parts)
            last_error = f"Gemini OCR error ({resp.status_code}): {_extract_error_message(resp)}"
            if getattr(resp, 'status_code', None) not in (404, 429, 503):
                raise RuntimeError(last_error)
        raise RuntimeError(last_error or 'Gemini OCR failed.')

    if connection.provider in ('openai', 'openrouter', 'openai_compatible'):
        url = f"{base_url}/chat/completions"
        headers = {'Content-Type': 'application/json', **extra_headers}
        if api_key:
            headers['Authorization'] = f'Bearer {api_key}'
        payload = {
            'model': model_name,
            'messages': [
                {
                    'role': 'user',
                    'content': [
                        {'type': 'text', 'text': prompt_text},
                        {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{b64_img}'}},
                    ],
                }
            ],
        }
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
        if not resp.ok:
            raise RuntimeError(f"{connection.provider} OCR error ({resp.status_code}): {_extract_error_message(resp)}")
        choices = resp.json().get('choices') or []
        return ((choices[0].get('message') or {}).get('content', '')) if choices else ''

    if connection.provider == 'anthropic':
        url = f"{base_url}/messages"
        headers = {
            'Content-Type': 'application/json',
            'x-api-key': api_key,
            'anthropic-version': '2023-06-01',
            **extra_headers,
        }
        payload = {
            'model': model_name,
            'max_tokens': 4096,
            'messages': [
                {
                    'role': 'user',
                    'content': [
                        {
                            'type': 'image',
                            'source': {'type': 'base64', 'media_type': 'image/png', 'data': b64_img},
                        },
                        {'type': 'text', 'text': prompt_text},
                    ],
                }
            ],
        }
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
        if not resp.ok:
            raise RuntimeError(f"Anthropic OCR error ({resp.status_code}): {_extract_error_message(resp)}")
        blocks = resp.json().get('content') or []
        return ''.join(b.get('text', '') for b in blocks if b.get('type') == 'text')

    raise RuntimeError(f"Provider '{connection.provider}' does not support vision OCR.")


def resolve_user_ai_connections(
    user, connection_id: Optional[int] = None
) -> Tuple[Optional[Any], Optional[Any]]:
    """
    Resolve (chat_connection, embedding_connection) strictly for `user`.
    Never falls back to another user's credentials.
    """
    from workspaces.models import UserAIModelConnection

    if not user or not getattr(user, 'is_authenticated', False):
        return None, None

    active_qs = UserAIModelConnection.objects.filter(user=user, is_active=True)

    chat_conn = None
    if connection_id is not None:
        explicit = active_qs.filter(id=connection_id).first()
        if explicit:
            chat_conn = explicit

    if chat_conn is None:
        chat_conn = (
            active_qs.filter(is_default_chat=True).exclude(chat_model='').first()
            or active_qs.exclude(chat_model='').order_by('-updated_at').first()
        )

    emb_conn = None
    if (
        chat_conn is not None
        and chat_conn.embedding_model
        and PROVIDER_MAP.get(chat_conn.provider, {}).get('supports_embedding', False)
    ):
        emb_conn = chat_conn
    else:
        emb_conn = (
            active_qs.filter(is_default_embedding=True).exclude(embedding_model='').first()
            or active_qs.exclude(embedding_model='').order_by('-updated_at').first()
        )

    return chat_conn, emb_conn


def test_ai_connection(connection) -> Dict[str, Any]:
    """Run a live connectivity test for a user's model connection and persist status."""
    start = time.time()
    status_val = 'ok'
    err_msg = ''
    preview = ''
    tested_model = connection.chat_model or connection.embedding_model

    try:
        if connection.chat_model:
            llm = UnifiedChatLLM(connection, timeout=20)
            res = llm.invoke('Reply with exactly: OK')
            preview = (res.content or '').strip()[:120]
        elif connection.embedding_model:
            vec = generate_embedding_for_connection(connection, 'Connectivity test', timeout=20)
            preview = f'Embedding vector generated ({len(vec)} dimensions)'
        else:
            raise RuntimeError('No chat or embedding model configured on this connection.')
    except Exception as exc:
        status_val = 'error'
        err_msg = str(exc)

    latency_ms = round((time.time() - start) * 1000, 1)
    connection.last_tested_at = timezone.now()
    connection.last_test_status = status_val
    connection.last_test_error = err_msg
    connection.save(update_fields=['last_tested_at', 'last_test_status', 'last_test_error'])

    return {
        'status': status_val,
        'latency_ms': latency_ms,
        'provider': connection.provider,
        'model': tested_model,
        'response_preview': preview,
        'error': err_msg,
    }
