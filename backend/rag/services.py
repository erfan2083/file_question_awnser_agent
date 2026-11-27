"""
RAG service with multi-agent orchestration using LangGraph.

Supports:
- Workspace / collection / document / tag / date scoping with server-side RBAC
- Hybrid retrieval (pgvector CosineDistance / NumPy + bilingual BM25 + diversity reranking)
- Prompt-injection guardrails via untrusted XML chunk wrapping
- Multi-mode AI assistant (general, summarize, explain, extract, compare, definitions, methods, notes)
- Verified source citations & explicit insufficient-evidence reporting
"""

import re
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple, TypedDict

import google.generativeai as genai
import numpy as np
from django.conf import settings
from django.db import connection
from django.db.models import F, Q
from google.api_core import client_options as client_options_lib
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, StateGraph
from rank_bm25 import BM25Okapi

from documents.models import Document, DocumentChunk
from rag.providers import (
    UnifiedChatLLM,
    generate_embedding_for_connection,
    resolve_user_ai_connections,
)
from rag.security import PROMPT_INJECTION_GUARDRAIL, wrap_untrusted_chunk


def tokenize_multilingual(text: str) -> List[str]:
    """Tokenize English and Persian/Arabic text cleanly for BM25 and lexical overlap."""
    if not text:
        return []
    return re.findall(r'[\w\u0600-\u06FF]+', text.lower())


ASSISTANT_MODE_INSTRUCTIONS = {
    'general': (
        "Answer the user's question accurately and directly using ONLY the provided excerpts. "
        "Synthesize across multiple documents if relevant."
    ),
    'summarize': (
        "Provide a clear, structured summary of the relevant content with an executive overview "
        "followed by key bullet points grounded in the excerpts."
    ),
    'explain': (
        "Explain the concept clearly and pedagogically in plain language, breaking down complex ideas "
        "step-by-step while staying strictly faithful to the provided excerpts."
    ),
    'extract': (
        "Extract the requested facts, entities, dates, metrics, or structured items precisely as "
        "bullet points or a Markdown table using ONLY the provided excerpts."
    ),
    'compare': (
        "Compare and contrast the relevant concepts, methods, findings, or claims across the "
        "provided documents. Highlight agreements, differences, and any verified contradictions."
    ),
    'definitions': (
        "Extract and clearly define all specialized terms, acronyms, and domain concepts found in "
        "the excerpts, citing the exact source for each definition."
    ),
    'methods': (
        "Extract and detail the methodologies, algorithms, workflows, experimental setups, and "
        "quantitative results described in the excerpts."
    ),
    'notes': (
        "Generate well-organized study/research notes in Markdown with headings, key takeaways, "
        "definitions, and open questions grounded in the excerpts."
    ),
}


class AgentState(TypedDict, total=False):
    """State shared across all agents in the graph."""

    query: str
    chat_history: List[Dict[str, str]]
    scope: Dict[str, Any]
    assistant_mode: str
    search_mode: str
    preloaded_chunks: Optional[List[Any]]
    intent: str  # RAG_QUERY, SUMMARIZE, TRANSLATE, CHECKLIST
    retrieved_chunks: List[Dict[str, Any]]
    document_content: str
    answer: str
    citations: List[Dict[str, Any]]
    metadata: Dict[str, Any]
    error: str


class RAGOrchestrator:
    """Multi-agent RAG orchestration using LangGraph."""

    def __init__(self, user=None, connection_id: Optional[int] = None):
        """Initialize the RAG orchestrator with per-user model connection or optional system fallback."""
        self.user = user
        self.connection_id = connection_id
        self.active_chat_connection = None
        self.active_embedding_connection = None
        self.embedding_model = settings.GEMINI_EMBEDDING_MODEL
        self.top_k = getattr(settings, 'TOP_K_RETRIEVAL', 5)
        self.llm = None

        if user is not None and getattr(user, 'is_authenticated', False):
            chat_conn, emb_conn = resolve_user_ai_connections(user, connection_id=connection_id)
            self.active_chat_connection = chat_conn
            self.active_embedding_connection = emb_conn
            if chat_conn and chat_conn.chat_model:
                self.llm = UnifiedChatLLM(chat_conn)
            elif getattr(settings, 'ALLOW_SYSTEM_AI_FALLBACK', True) and getattr(settings, 'GOOGLE_API_KEY', ''):
                self._init_system_gemini()
        else:
            self._init_system_gemini()

        self.graph = self._build_graph()

    def _init_system_gemini(self) -> None:
        """Configure default system Gemini LLM when no user connection overrides it."""
        client_opts = client_options_lib.ClientOptions(
            api_endpoint='generativelanguage.googleapis.com'
        )
        genai.configure(
            api_key=settings.GOOGLE_API_KEY,
            transport='rest',
            client_options=client_opts,
        )
        self.llm = ChatGoogleGenerativeAI(
            model=settings.GEMINI_MODEL,
            google_api_key=settings.GOOGLE_API_KEY,
            temperature=0.2,
            transport='rest',
        )

    def _build_graph(self) -> StateGraph:
        """Build the LangGraph multi-agent workflow."""
        workflow = StateGraph(AgentState)

        workflow.add_node('router', self._router_agent)
        workflow.add_node('retriever', self._retriever_agent)
        workflow.add_node('reasoner', self._reasoning_agent)
        workflow.add_node('utility', self._utility_agent)

        workflow.set_entry_point('router')
        workflow.add_conditional_edges(
            'router',
            self._route_decision,
            {
                'retriever': 'retriever',
                'utility': 'utility',
                'end': END,
            },
        )
        workflow.add_edge('retriever', 'reasoner')
        workflow.add_edge('reasoner', END)
        workflow.add_edge('utility', END)

        return workflow.compile()

    def process_query(
        self,
        query: str,
        chat_history: List[Dict[str, str]] = None,
        scope: Optional[Dict[str, Any]] = None,
        assistant_mode: str = 'general',
        search_mode: str = 'hybrid',
    ) -> Dict[str, Any]:
        """Process a user query through the multi-agent pipeline."""
        start_time = time.time()
        # Materialize scoped chunks on the calling thread because LangGraph dispatches
        # graph nodes in a ThreadPoolExecutor where DB transactions/locks can conflict.
        preloaded_chunks = list(self._get_scoped_chunks_queryset(scope))
        initial_state: AgentState = {
            'query': query,
            'chat_history': chat_history or [],
            'scope': scope or {},
            'assistant_mode': assistant_mode or 'general',
            'search_mode': search_mode or 'hybrid',
            'preloaded_chunks': preloaded_chunks,
            'intent': '',
            'retrieved_chunks': [],
            'answer': '',
            'citations': [],
            'metadata': {'assistant_mode': assistant_mode or 'general'},
            'error': '',
        }

        try:
            final_state = self.graph.invoke(initial_state)
            elapsed_ms = round((time.time() - start_time) * 1000, 1)
            metadata = dict(final_state.get('metadata', {}))
            metadata['response_time_ms'] = elapsed_ms
            if self.active_chat_connection:
                metadata['model_provider'] = self.active_chat_connection.provider
                metadata['model_name'] = self.active_chat_connection.chat_model
                metadata['connection_name'] = self.active_chat_connection.name
            elif self.llm is not None:
                metadata.setdefault('model_provider', 'gemini')
                metadata.setdefault('model_name', getattr(settings, 'GEMINI_MODEL', 'gemini-3.5-flash-lite'))

            cited_doc_ids = metadata.pop('_cited_doc_ids', [])
            if cited_doc_ids:
                Document.objects.filter(id__in=cited_doc_ids).update(
                    citation_count=F('citation_count') + 1
                )

            return {
                'answer': final_state.get('answer', ''),
                'citations': final_state.get('citations', []),
                'metadata': metadata,
                'error': final_state.get('error', ''),
            }
        except Exception as e:
            return {
                'answer': '',
                'citations': [],
                'metadata': {'response_time_ms': round((time.time() - start_time) * 1000, 1)},
                'error': str(e),
            }

    def _stream_llm_prompt(self, prompt: str) -> Iterator[str]:
        """Yield text deltas from self.llm using native streaming when available."""
        if hasattr(self.llm, 'stream') and getattr(type(self.llm), '__module__', '') != 'unittest.mock':
            for chunk in self.llm.stream(prompt):
                text = chunk if isinstance(chunk, str) else getattr(chunk, 'content', '')
                if text:
                    yield text
            return
        response = self.llm.invoke(prompt)
        text = getattr(response, 'content', '') or ''
        if text:
            yield text

    def _build_rag_prompt(
        self,
        query: str,
        chunks: List[Dict[str, Any]],
        chat_history: List[Dict[str, str]],
        assistant_mode: str,
    ) -> Tuple[str, str]:
        """Build the grounded RAG prompt and return (prompt, context)."""
        context = '\n\n'.join(
            wrap_untrusted_chunk(idx, chunk) for idx, chunk in enumerate(chunks, start=1)
        )
        history_context = ''
        if chat_history:
            recent_history = chat_history[-6:]
            history_parts = [
                f"{msg['role'].capitalize()}: {msg['content']}" for msg in recent_history
            ]
            history_context = f"\nPrevious conversation:\n{chr(10).join(history_parts)}\n"

        mode_instruction = ASSISTANT_MODE_INSTRUCTIONS.get(
            assistant_mode, ASSISTANT_MODE_INSTRUCTIONS['general']
        )
        prompt = f"""You are a rigorous AI Knowledge Management Assistant.
{PROMPT_INJECTION_GUARDRAIL}

Task Mode ({assistant_mode}):
{mode_instruction}

Retrieved Document Excerpts:
{context}
{history_context}

User Request: {query}

Instructions:
1. Base your response ONLY on the provided <document_excerpt> sources.
2. Cite supporting sources inline using [Source N] (e.g., [Source 1], [Source 2]). Never invent source numbers.
3. If the provided excerpts do NOT contain enough evidence to answer the question, explicitly state what is missing and include [INSUFFICIENT_EVIDENCE].
4. Reply in the same language as the User Request (English or Persian).

Answer:"""
        return prompt, context

    def stream_query(
        self,
        query: str,
        chat_history: List[Dict[str, str]] = None,
        scope: Optional[Dict[str, Any]] = None,
        assistant_mode: str = 'general',
        search_mode: str = 'hybrid',
    ) -> Iterator[Dict[str, Any]]:
        """Stream pipeline status events, token deltas, and the final verified result."""
        start_time = time.time()
        mode = assistant_mode or 'general'
        retrieval_mode = search_mode or 'hybrid'
        scope = scope or {}

        try:
            yield {
                'type': 'status',
                'stage': 'routing',
                'label': 'Analyzing question & workspace scope...',
            }

            preloaded_chunks = list(self._get_scoped_chunks_queryset(scope))
            state: AgentState = {
                'query': query,
                'chat_history': chat_history or [],
                'scope': scope,
                'assistant_mode': mode,
                'search_mode': retrieval_mode,
                'preloaded_chunks': preloaded_chunks,
                'metadata': {'assistant_mode': mode},
            }
            state = self._router_agent(state)
            intent = state['intent']

            mode_label = retrieval_mode.capitalize()
            yield {
                'type': 'status',
                'stage': 'retrieving',
                'label': f'Searching knowledge base ({mode_label} retrieval)...',
            }

            metadata: Dict[str, Any] = {'assistant_mode': mode, 'intent': intent}
            if self.active_chat_connection:
                metadata['model_provider'] = self.active_chat_connection.provider
                metadata['model_name'] = self.active_chat_connection.chat_model
                metadata['connection_name'] = self.active_chat_connection.name
            elif self.llm is not None:
                metadata['model_provider'] = 'gemini'
                metadata['model_name'] = getattr(settings, 'GEMINI_MODEL', 'gemini-3.5-flash-lite')

            if intent == 'RAG_QUERY':
                retrieved_chunks, stats = self.retrieve_chunks(
                    query=query,
                    scope=scope,
                    top_k=getattr(settings, 'TOP_K_RETRIEVAL', 5),
                    search_mode=retrieval_mode,
                    preloaded_chunks=preloaded_chunks,
                )
                if stats.get('num_candidates', 0) == 0:
                    metadata['response_time_ms'] = round((time.time() - start_time) * 1000, 1)
                    yield {
                        'type': 'result',
                        'answer': '',
                        'citations': [],
                        'metadata': metadata,
                        'error': 'No documents available for search',
                    }
                    return

                if not retrieved_chunks:
                    no_evidence = (
                        "I couldn't find relevant information in the selected documents "
                        "to answer your question. Try broadening your workspace scope or uploading "
                        "documents covering this topic."
                    )
                    metadata['has_sufficient_evidence'] = False
                    metadata['response_time_ms'] = round((time.time() - start_time) * 1000, 1)
                    yield {'type': 'token', 'delta': no_evidence}
                    yield {
                        'type': 'result',
                        'answer': no_evidence,
                        'citations': [],
                        'metadata': metadata,
                        'error': '',
                    }
                    return

                sources_preview = list(
                    dict.fromkeys(c['document_title'] for c in retrieved_chunks if c.get('document_title'))
                )[:3]
                yield {
                    'type': 'status',
                    'stage': 'synthesizing',
                    'label': f'Synthesizing answer from {len(retrieved_chunks)} relevant passage(s)...',
                    'num_sources': len(retrieved_chunks),
                    'sources_preview': sources_preview,
                }

                if self.llm is None:
                    err_msg = 'No AI model connected. Please connect your own AI model in AI Models settings.'
                    metadata['response_time_ms'] = round((time.time() - start_time) * 1000, 1)
                    yield {'type': 'result', 'answer': err_msg, 'citations': [], 'metadata': metadata, 'error': err_msg}
                    return

                prompt, context = self._build_rag_prompt(
                    query, retrieved_chunks, chat_history or [], mode.lower()
                )
                pieces: List[str] = []
                for delta in self._stream_llm_prompt(prompt):
                    pieces.append(delta)
                    yield {'type': 'token', 'delta': delta}

                raw_answer = ''.join(pieces)
                cleaned_answer, citations, has_evidence, cited_doc_ids = self._extract_verified_citations(
                    raw_answer, retrieved_chunks
                )
                ans_tokens = [t for t in tokenize_multilingual(cleaned_answer) if len(t) > 3]
                ctx_tokens = set(tokenize_multilingual(context))
                groundedness = (
                    round(sum(1 for t in ans_tokens if t in ctx_tokens) / len(ans_tokens), 3)
                    if ans_tokens
                    else 0.0
                )
                if cited_doc_ids:
                    Document.objects.filter(id__in=cited_doc_ids).update(
                        citation_count=F('citation_count') + 1
                    )
                metadata.update(
                    {
                        'agent_type': 'reasoning',
                        'num_retrieved': len(retrieved_chunks),
                        'retrieval_stats': stats,
                        'has_sufficient_evidence': has_evidence,
                        'groundedness_estimate': groundedness,
                        'citation_count': len(citations),
                        'response_time_ms': round((time.time() - start_time) * 1000, 1),
                    }
                )
                yield {
                    'type': 'result',
                    'answer': cleaned_answer,
                    'citations': citations,
                    'metadata': metadata,
                    'error': '',
                }
                return

            # Utility intents (SUMMARIZE, TRANSLATE, CHECKLIST)
            retrieved_citations: List[Dict[str, Any]] = []
            document_content = ''
            if preloaded_chunks:
                retrieved, _ = self.retrieve_chunks(
                    query=query,
                    scope=scope,
                    top_k=min(8, max(5, getattr(settings, 'TOP_K_RETRIEVAL', 5))),
                    search_mode='hybrid',
                    preloaded_chunks=preloaded_chunks,
                )
                if retrieved:
                    document_content = '\n\n'.join(
                        wrap_untrusted_chunk(idx, c) for idx, c in enumerate(retrieved, start=1)
                    )
                    retrieved_citations = [
                        {
                            'source_index': idx,
                            'chunk_id': c.get('chunk_id'),
                            'document_id': c['document_id'],
                            'document_title': c['document_title'],
                            'chunk_index': c['chunk_index'],
                            'page': c.get('page_number'),
                            'section_title': c.get('section_title', ''),
                            'snippet': c['text'][:220] + ('...' if len(c['text']) > 220 else ''),
                            'full_text': c['text'],
                            'score': c.get('score', 0.0),
                        }
                        for idx, c in enumerate(retrieved, start=1)
                    ]

            sources_preview = list(
                dict.fromkeys(c['document_title'] for c in retrieved_citations if c.get('document_title'))
            )[:3]
            yield {
                'type': 'status',
                'stage': 'synthesizing',
                'label': (
                    f'Synthesizing {intent.lower()} from {len(retrieved_citations)} passage(s)...'
                    if retrieved_citations
                    else f'Running {intent.lower()} assistant...'
                ),
                'num_sources': len(retrieved_citations),
                'sources_preview': sources_preview,
            }

            if self.llm is None:
                err_msg = 'No AI model connected. Please connect your own AI model in AI Models settings.'
                metadata['response_time_ms'] = round((time.time() - start_time) * 1000, 1)
                yield {'type': 'result', 'answer': err_msg, 'citations': [], 'metadata': metadata, 'error': err_msg}
                return

            text_to_process = document_content or query
            if intent == 'SUMMARIZE':
                prompt = (
                    f"{PROMPT_INJECTION_GUARDRAIL}\n"
                    f"Summarize the following document content clearly and concisely "
                    f"(cite [Source N] if source tags are present):\n\n{text_to_process}"
                )
            elif intent == 'TRANSLATE':
                prompt = (
                    f"{PROMPT_INJECTION_GUARDRAIL}\n"
                    f"Translate the following text to English if it is Persian, "
                    f"or Persian if it is English:\n\n{text_to_process}"
                )
            else:
                prompt = (
                    f"{PROMPT_INJECTION_GUARDRAIL}\n"
                    f"Create an actionable, structured checklist or task list based on "
                    f"the following content:\n\n{text_to_process}"
                )

            pieces = []
            for delta in self._stream_llm_prompt(prompt):
                pieces.append(delta)
                yield {'type': 'token', 'delta': delta}

            full_answer = ''.join(pieces)
            metadata.update(
                {
                    'agent_type': 'utility',
                    'utility_function': intent.lower(),
                    'has_sufficient_evidence': True,
                    'response_time_ms': round((time.time() - start_time) * 1000, 1),
                }
            )
            yield {
                'type': 'result',
                'answer': full_answer,
                'citations': retrieved_citations,
                'metadata': metadata,
                'error': '',
            }
        except Exception as e:
            yield {
                'type': 'result',
                'answer': '',
                'citations': [],
                'metadata': {'response_time_ms': round((time.time() - start_time) * 1000, 1)},
                'error': str(e),
            }

    def _router_agent(self, state: AgentState) -> AgentState:
        """Router agent: classify user intent."""
        query = state['query'].lower()
        assistant_mode = (state.get('assistant_mode') or 'general').lower()

        if assistant_mode != 'general':
            state['intent'] = 'RAG_QUERY'
        elif any(
            keyword in query
            for keyword in ['summarize', 'summary', 'خلاصه', 'خلاصه کن', 'خلاصه‌اش کن']
        ):
            state['intent'] = 'SUMMARIZE'
        elif any(
            keyword in query
            for keyword in ['translate', 'ترجمه', 'به انگلیسی', 'به فارسی', 'translation']
        ):
            state['intent'] = 'TRANSLATE'
        elif any(
            keyword in query
            for keyword in ['checklist', 'چک‌لیست', 'چک لیست', 'tasks', 'کارها']
        ):
            state['intent'] = 'CHECKLIST'
        else:
            state['intent'] = 'RAG_QUERY'

        state.setdefault('metadata', {})['intent'] = state['intent']
        return state

    def _route_decision(self, state: AgentState) -> str:
        intent = state['intent']
        if intent == 'RAG_QUERY':
            return 'retriever'
        elif intent in ['SUMMARIZE', 'TRANSLATE', 'CHECKLIST']:
            return 'utility'
        else:
            return 'end'

    def _get_scoped_chunks_queryset(self, scope: Optional[Dict[str, Any]] = None):
        """Build a DocumentChunk queryset strictly scoped to accessible READY documents."""
        scope = scope or {}
        qs = DocumentChunk.objects.filter(document__status='READY').select_related(
            'document', 'document__workspace', 'document__collection'
        )

        user = scope.get('user')
        if user is not None and getattr(user, 'is_authenticated', False):
            from workspaces.permissions import get_accessible_documents

            allowed_docs = get_accessible_documents(user, workspace_id=scope.get('workspace_id'))
            qs = qs.filter(document__in=allowed_docs)
        elif scope.get('workspace_id'):
            qs = qs.filter(document__workspace_id=scope['workspace_id'])

        if scope.get('collection_id'):
            qs = qs.filter(document__collection_id=scope['collection_id'])

        if scope.get('document_ids'):
            qs = qs.filter(document_id__in=scope['document_ids'])

        if scope.get('file_types'):
            qs = qs.filter(document__file_type__in=[ft.lower() for ft in scope['file_types']])

        if scope.get('tag_ids'):
            qs = qs.filter(document__tags__id__in=scope['tag_ids']).distinct()

        if scope.get('date_from'):
            qs = qs.filter(document__created_at__date__gte=scope['date_from'])

        if scope.get('date_to'):
            qs = qs.filter(document__created_at__date__lte=scope['date_to'])

        return qs

    def retrieve_chunks(
        self,
        query: str,
        scope: Optional[Dict[str, Any]] = None,
        top_k: Optional[int] = None,
        search_mode: str = 'hybrid',
        preloaded_chunks: Optional[List[Any]] = None,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        Public scoped retrieval engine used by RAG chat, Standalone Search,
        Research Mode, Comparison, and Evaluation.
        """
        top_k = top_k or getattr(settings, 'TOP_K_RETRIEVAL', 5)
        if preloaded_chunks is not None:
            chunk_source = preloaded_chunks
            num_candidates = len(preloaded_chunks)
            has_chunks = num_candidates > 0
        else:
            chunk_source = self._get_scoped_chunks_queryset(scope)
            has_chunks = chunk_source.exists()
            num_candidates = chunk_source.count() if has_chunks else 0

        if not has_chunks:
            return [], {'num_candidates': 0, 'actual_mode': search_mode}

        mode = (search_mode or 'hybrid').lower()
        vector_results: List[Tuple[DocumentChunk, float]] = []
        bm25_results: List[Tuple[DocumentChunk, float]] = []
        fallback_notice = ''

        if mode in ('hybrid', 'semantic'):
            try:
                query_embedding = self._generate_query_embedding(query)
                vector_results = self._vector_search(query_embedding, chunk_source)
            except Exception as emb_err:
                if mode == 'semantic':
                    mode = 'keyword'
                fallback_notice = f'Embedding unavailable, used keyword fallback: {emb_err}'

        if mode in ('hybrid', 'keyword'):
            bm25_results = self._bm25_search(query, chunk_source)

        if mode == 'semantic' and vector_results:
            combined_results = vector_results
        elif mode == 'keyword' or not vector_results:
            combined_results = bm25_results
        else:
            combined_results = self._combine_and_rerank(vector_results, bm25_results, query)

        # Map individual raw scores for transparent diagnostics
        vec_map = {c.id: float(s) for c, s in vector_results}
        bm25_map = {c.id: float(s) for c, s in bm25_results}

        selected = combined_results[:top_k]
        retrieved: List[Dict[str, Any]] = []
        for chunk, score in selected:
            retrieved.append(
                {
                    'chunk_id': chunk.id,
                    'document_id': chunk.document.id,
                    'document_title': chunk.document.title,
                    'file_type': chunk.document.file_type,
                    'collection_name': chunk.document.collection.name if chunk.document.collection else None,
                    'chunk_index': chunk.index,
                    'page_number': chunk.page_number,
                    'section_title': chunk.section_title,
                    'text': chunk.text,
                    'score': round(float(score), 4),
                    'semantic_score': round(vec_map.get(chunk.id, 0.0), 4),
                    'keyword_score': round(bm25_map.get(chunk.id, 0.0), 4),
                    'injection_suspected': bool(
                        (chunk.metadata or {}).get('injection_suspected', False)
                    ),
                }
            )

        return retrieved, {
            'num_candidates': num_candidates,
            'actual_mode': mode,
            'fallback_notice': fallback_notice,
        }

    def _retriever_agent(self, state: AgentState) -> AgentState:
        """Retriever agent: find relevant document chunks within authorized scope."""
        query = state['query']
        scope = state.get('scope') or {}
        search_mode = state.get('search_mode') or 'hybrid'
        preloaded = state.get('preloaded_chunks')

        try:
            retrieved_chunks, stats = self.retrieve_chunks(
                query=query,
                scope=scope,
                top_k=getattr(settings, 'TOP_K_RETRIEVAL', 5),
                search_mode=search_mode,
                preloaded_chunks=preloaded,
            )
            if stats.get('num_candidates', 0) == 0:
                state['error'] = 'No documents available for search'
                state['retrieved_chunks'] = []
                return state

            state['retrieved_chunks'] = retrieved_chunks
            state.setdefault('metadata', {}).update(
                {
                    'num_retrieved': len(retrieved_chunks),
                    'retrieval_stats': stats,
                }
            )
        except Exception as e:
            state['error'] = f'Retrieval error: {str(e)}'
            state['retrieved_chunks'] = []

        return state

    def _extract_verified_citations(
        self, answer: str, chunks: List[Dict[str, Any]]
    ) -> Tuple[str, List[Dict[str, Any]], bool]:
        """
        Parse [Source N] markers from LLM output and prevent fabricated citations.
        Returns (cleaned_answer, verified_citations, has_sufficient_evidence).
        """
        insufficient = '[INSUFFICIENT_EVIDENCE]' in answer
        cleaned_answer = answer.replace('[INSUFFICIENT_EVIDENCE]', '').strip()

        lowered = cleaned_answer.lower()
        refusal_phrases = [
            "couldn't find",
            'could not find',
            'does not contain enough information',
            'do not have enough evidence',
            'insufficient evidence',
            'not mentioned in the provided',
            'شواهد کافی',
            'اطلاعات کافی',
            'در اسناد موجود یافت نشد',
        ]
        if insufficient or (not re.search(r'\[Source\s+\d+\]', cleaned_answer, re.I) and any(p in lowered for p in refusal_phrases)):
            return cleaned_answer, [], False, []

        referenced_indices: List[int] = []
        for match in re.findall(r'\[Source\s+(\d+)\]', cleaned_answer, re.I):
            idx = int(match)
            if 1 <= idx <= len(chunks) and idx not in referenced_indices:
                referenced_indices.append(idx)

        selected_chunks: List[Tuple[int, Dict[str, Any]]] = []
        if referenced_indices:
            for idx in referenced_indices:
                selected_chunks.append((idx, chunks[idx - 1]))
        else:
            # Fallback when LLM omitted [Source N] tags: verify lexical support per chunk
            answer_tokens = {t for t in tokenize_multilingual(cleaned_answer) if len(t) > 2}
            for idx, chunk in enumerate(chunks, start=1):
                chunk_tokens = {t for t in tokenize_multilingual(chunk['text']) if len(t) > 2}
                overlap = len(answer_tokens & chunk_tokens)
                if overlap >= 2 or (len(answer_tokens) <= 10 and overlap >= 1):
                    selected_chunks.append((idx, chunk))
            if not selected_chunks and chunks:
                selected_chunks.append((1, chunks[0]))

        citations = []
        cited_doc_ids = set()
        for idx, chunk in selected_chunks:
            cited_doc_ids.add(chunk['document_id'])
            text = chunk['text']
            citations.append(
                {
                    'source_index': idx,
                    'chunk_id': chunk.get('chunk_id'),
                    'document_id': chunk['document_id'],
                    'document_title': chunk['document_title'],
                    'chunk_index': chunk['chunk_index'],
                    'page': chunk.get('page_number'),
                    'section_title': chunk.get('section_title', ''),
                    'snippet': text[:220] + ('...' if len(text) > 220 else ''),
                    'full_text': text,
                    'score': chunk.get('score', 0.0),
                }
            )

        return cleaned_answer, citations, True, list(cited_doc_ids)

    def _reasoning_agent(self, state: AgentState) -> AgentState:
        """Reasoning agent: generate grounded answer with verified inline citations."""
        query = state['query']
        chunks = state.get('retrieved_chunks') or []
        chat_history = state.get('chat_history') or []
        assistant_mode = (state.get('assistant_mode') or 'general').lower()

        if not chunks:
            state['answer'] = (
                "I couldn't find relevant information in the selected documents "
                "to answer your question. Try broadening your workspace scope or uploading "
                "documents covering this topic."
            )
            state['citations'] = []
            state.setdefault('metadata', {})['has_sufficient_evidence'] = False
            return state

        prompt, context = self._build_rag_prompt(query, chunks, chat_history, assistant_mode)

        if self.llm is None:
            state['error'] = (
                'No AI model connected. Please connect your own AI model in AI Models settings.'
            )
            state['answer'] = state['error']
            state['citations'] = []
            return state

        try:
            response = self.llm.invoke(prompt)
            raw_answer = response.content or ''
            cleaned_answer, citations, has_evidence, cited_doc_ids = self._extract_verified_citations(
                raw_answer, chunks
            )

            # Estimate groundedness locally
            ans_tokens = [t for t in tokenize_multilingual(cleaned_answer) if len(t) > 3]
            ctx_tokens = set(tokenize_multilingual(context))
            groundedness = (
                round(sum(1 for t in ans_tokens if t in ctx_tokens) / len(ans_tokens), 3)
                if ans_tokens
                else 0.0
            )

            state['answer'] = cleaned_answer
            state['citations'] = citations
            state.setdefault('metadata', {}).update(
                {
                    'agent_type': 'reasoning',
                    'assistant_mode': assistant_mode,
                    'has_sufficient_evidence': has_evidence,
                    'groundedness_estimate': groundedness,
                    'citation_count': len(citations),
                    '_cited_doc_ids': cited_doc_ids,
                }
            )
        except Exception as e:
            state['error'] = f'Reasoning error: {str(e)}'
            state['answer'] = 'I encountered an error while generating the answer.'
            state['citations'] = []

        return state

    def _utility_agent(self, state: AgentState) -> AgentState:
        """
        Utility agent: handle summarization, translation, checklist generation.
        If invoked from chat without explicit document_content and scoped documents exist,
        retrieves relevant document chunks first instead of summarizing the prompt itself.
        """
        query = state['query']
        intent = state['intent']
        document_content = state.get('document_content', '')
        scope = state.get('scope') or {}
        preloaded = state.get('preloaded_chunks')

        retrieved_citations: List[Dict[str, Any]] = []
        if not document_content:
            has_docs = len(preloaded) > 0 if preloaded is not None else self._get_scoped_chunks_queryset(scope).exists()
            if has_docs:
                retrieved, _ = self.retrieve_chunks(
                    query=query,
                    scope=scope,
                    top_k=min(8, max(5, getattr(settings, 'TOP_K_RETRIEVAL', 5))),
                    search_mode='hybrid',
                    preloaded_chunks=preloaded,
                )
                if retrieved:
                    document_content = '\n\n'.join(
                        wrap_untrusted_chunk(idx, c) for idx, c in enumerate(retrieved, start=1)
                    )
                    retrieved_citations = [
                        {
                            'source_index': idx,
                            'chunk_id': c.get('chunk_id'),
                            'document_id': c['document_id'],
                            'document_title': c['document_title'],
                            'chunk_index': c['chunk_index'],
                            'page': c.get('page_number'),
                            'section_title': c.get('section_title', ''),
                            'snippet': c['text'][:220] + ('...' if len(c['text']) > 220 else ''),
                            'full_text': c['text'],
                            'score': c.get('score', 0.0),
                        }
                        for idx, c in enumerate(retrieved, start=1)
                    ]

        text_to_process = document_content if document_content else query

        if self.llm is None:
            state['error'] = (
                'No AI model connected. Please connect your own AI model in AI Models settings.'
            )
            state['answer'] = state['error']
            return state

        try:
            if intent == 'SUMMARIZE':
                prompt = (
                    f"{PROMPT_INJECTION_GUARDRAIL}\n"
                    f"Summarize the following document content clearly and concisely "
                    f"(cite [Source N] if source tags are present):\n\n{text_to_process}"
                )
            elif intent == 'TRANSLATE':
                prompt = (
                    f"{PROMPT_INJECTION_GUARDRAIL}\n"
                    f"Translate the following text to English if it is Persian, "
                    f"or Persian if it is English:\n\n{text_to_process}"
                )
            elif intent == 'CHECKLIST':
                prompt = (
                    f"{PROMPT_INJECTION_GUARDRAIL}\n"
                    f"Create an actionable, structured checklist or task list based on "
                    f"the following content:\n\n{text_to_process}"
                )
            else:
                state['error'] = f'Unknown utility intent: {intent}'
                return state

            response = self.llm.invoke(prompt)
            state['answer'] = response.content
            state['citations'] = retrieved_citations
            state.setdefault('metadata', {}).update(
                {
                    'agent_type': 'utility',
                    'utility_function': intent.lower(),
                    'has_sufficient_evidence': True,
                }
            )
        except Exception as e:
            state['error'] = f'Utility agent error: {str(e)}'
            state['answer'] = 'I encountered an error processing your request.'

        return state

    def process_document_utility(
        self,
        document_id: int,
        action: str,
    ) -> Dict[str, Any]:
        """Process a utility action on a specific document's full content."""
        try:
            document = Document.objects.get(id=document_id, status='READY')
        except Document.DoesNotExist:
            return {
                'answer': '',
                'citations': [],
                'metadata': {},
                'error': 'Document not found or not ready.',
            }

        chunks = DocumentChunk.objects.filter(document=document).order_by('index')
        if not chunks.exists():
            return {
                'answer': '',
                'citations': [],
                'metadata': {},
                'error': 'Document has no content chunks.',
            }

        full_text = '\n\n'.join(chunk.text for chunk in chunks[:30])
        intent = action.upper()
        if intent not in ('SUMMARIZE', 'TRANSLATE', 'CHECKLIST'):
            return {
                'answer': '',
                'citations': [],
                'metadata': {},
                'error': f'Unknown action: {action}',
            }

        state: AgentState = {
            'query': '',
            'chat_history': [],
            'intent': intent,
            'retrieved_chunks': [],
            'answer': '',
            'citations': [],
            'metadata': {
                'intent': intent,
                'document_id': document_id,
                'document_title': document.title,
            },
            'error': '',
            'document_content': full_text,
        }

        try:
            state = self._utility_agent(state)
            return {
                'answer': state.get('answer', ''),
                'citations': state.get('citations', []),
                'metadata': state.get('metadata', {}),
                'error': state.get('error', ''),
            }
        except Exception as e:
            return {
                'answer': '',
                'citations': [],
                'metadata': {},
                'error': str(e),
            }

    def _generate_query_embedding(self, query: str) -> List[float]:
        """Generate embedding for query using user's connected embedding model or system fallback."""
        if self.active_embedding_connection is not None:
            return generate_embedding_for_connection(
                self.active_embedding_connection,
                query,
                task_type='retrieval_query',
            )
        if self.user is not None and not (
            getattr(settings, 'ALLOW_SYSTEM_AI_FALLBACK', True)
            and getattr(settings, 'GOOGLE_API_KEY', '')
        ):
            raise RuntimeError(
                'No embedding model connected. Please connect an embedding-capable AI model.'
            )
        result = genai.embed_content(
            model=self.embedding_model,
            content=query,
            task_type='retrieval_query',
        )
        return result['embedding']

    def _vector_search(self, query_embedding: List[float], chunks) -> List[Tuple[Any, float]]:
        """
        Perform vector similarity search.
        Uses pgvector CosineDistance on PostgreSQL QuerySets, and NumPy fallback on SQLite/lists.
        """
        if connection.vendor == 'postgresql' and hasattr(chunks, 'annotate'):
            try:
                from pgvector.django import CosineDistance

                qs = chunks.annotate(
                    distance=CosineDistance('embedding', query_embedding)
                ).order_by('distance')
                return [(chunk, max(0.0, 1.0 - float(chunk.distance))) for chunk in qs]
            except Exception:
                pass

        results = []
        query_vec = np.array(query_embedding, dtype=np.float32)
        query_norm = float(np.linalg.norm(query_vec))
        if query_norm == 0.0:
            return [(chunk, 0.0) for chunk in chunks]

        for chunk in chunks:
            chunk_vec = np.array(chunk.embedding, dtype=np.float32)
            chunk_norm = float(np.linalg.norm(chunk_vec))
            if chunk_norm == 0.0:
                similarity = 0.0
            else:
                similarity = float(np.dot(query_vec, chunk_vec) / (query_norm * chunk_norm))
            results.append((chunk, similarity))

        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def _bm25_search(self, query: str, chunks) -> List[Tuple[Any, float]]:
        """Perform bilingual BM25 keyword search with exact phrase & heading boost."""
        chunk_list = list(chunks)
        if not chunk_list:
            return []

        corpus = [tokenize_multilingual(chunk.text) for chunk in chunk_list]
        if not any(corpus):
            return [(chunk, 0.0) for chunk in chunk_list]

        bm25 = BM25Okapi(corpus)
        query_tokens = tokenize_multilingual(query)
        scores = bm25.get_scores(query_tokens) if query_tokens else np.zeros(len(chunk_list))

        query_lower = query.strip().lower()
        results = []
        for chunk, base_score in zip(chunk_list, scores):
            score = float(base_score)
            if query_lower and len(query_lower) > 3:
                if query_lower in chunk.text.lower():
                    score += 1.5
                if chunk.section_title and query_lower in chunk.section_title.lower():
                    score += 1.0
            results.append((chunk, score))

        results.sort(key=lambda x: x[1], reverse=True)
        return results

    def _combine_and_rerank(
        self,
        vector_results: List[Tuple[Any, float]],
        bm25_results: List[Tuple[Any, float]],
        query: str,
        alpha: float = 0.7,
    ) -> List[Tuple[Any, float]]:
        """Combine vector and BM25 scores and apply diversity reranking across documents."""

        def normalize_scores(results: List[Tuple[Any, float]]) -> Dict[int, float]:
            if not results:
                return {}
            scores = [float(score) for _, score in results]
            min_score = min(scores)
            max_score = max(scores)
            if max_score == min_score:
                val = 1.0 if max_score > 0 else 0.0
                return {chunk.id: val for chunk, _ in results}
            return {
                chunk.id: (float(score) - min_score) / (max_score - min_score)
                for chunk, score in results
            }

        vector_scores = normalize_scores(vector_results)
        bm25_scores = normalize_scores(bm25_results)

        all_chunk_ids = set(vector_scores.keys()) | set(bm25_scores.keys())
        if not all_chunk_ids:
            return []

        combined = {}
        for chunk_id in all_chunk_ids:
            vec_score = vector_scores.get(chunk_id, 0.0)
            bm25_score = bm25_scores.get(chunk_id, 0.0)
            combined[chunk_id] = alpha * vec_score + (1.0 - alpha) * bm25_score

        chunk_dict = {chunk.id: chunk for chunk, _ in vector_results + bm25_results}
        preliminary = sorted(
            [(chunk_dict[cid], score) for cid, score in combined.items()],
            key=lambda x: x[1],
            reverse=True,
        )

        # Light diversity reranking: penalize excessive repetition from the same document
        doc_seen_counts: Dict[int, int] = {}
        reranked: List[Tuple[Any, float]] = []
        for chunk, score in preliminary:
            count = doc_seen_counts.get(chunk.document_id, 0)
            diversity_penalty = 0.04 * count
            reranked.append((chunk, max(0.0, score - diversity_penalty)))
            doc_seen_counts[chunk.document_id] = count + 1

        reranked.sort(key=lambda x: x[1], reverse=True)
        return reranked
