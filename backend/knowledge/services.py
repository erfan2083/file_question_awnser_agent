"""
AI and analytical services for the Knowledge Platform:
- JSON parsing & LLM invocation helper
- Structured Knowledge Extraction (entities + relationships) with regex/heading fallback
- Multi-Document Comparison with contradiction verification & citations
- Deep Research Mode synthesis
- Smart Learning Mode (educational summaries, flashcards, practice questions, graded quiz)
"""

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from django.conf import settings
from langchain_google_genai import ChatGoogleGenerativeAI

from documents.models import Document, DocumentChunk
from knowledge.models import (
    DocumentComparison,
    KnowledgeEntry,
    KnowledgeRelation,
    ResearchReport,
    StudySet,
)
from rag.providers import UnifiedChatLLM, resolve_user_ai_connections
from rag.security import PROMPT_INJECTION_GUARDRAIL, wrap_untrusted_chunk
from rag.services import RAGOrchestrator, tokenize_multilingual


def _get_llm(
    temperature: float = 0.2,
    user=None,
    connection_id: Optional[int] = None,
) -> Optional[Any]:
    if user is not None and getattr(user, 'is_authenticated', False):
        chat_conn, _ = resolve_user_ai_connections(user, connection_id=connection_id)
        if chat_conn and chat_conn.chat_model:
            return UnifiedChatLLM(chat_conn, temperature=temperature)
        if not getattr(settings, 'ALLOW_SYSTEM_AI_FALLBACK', True):
            return None

    if not getattr(settings, 'GOOGLE_API_KEY', ''):
        return None
    return ChatGoogleGenerativeAI(
        model=getattr(settings, 'GEMINI_MODEL', 'gemini-3.5-flash-lite'),
        google_api_key=settings.GOOGLE_API_KEY,
        temperature=temperature,
        transport='rest',
    )


def _extract_json_payload(raw_text: str) -> Any:
    """Robustly parse JSON object or array from LLM output (including fenced blocks)."""
    if not raw_text:
        return None
    text = raw_text.strip()
    fence_match = re.search(r'```(?:json)?\s*([\s\S]*?)```', text, re.I)
    if fence_match:
        text = fence_match.group(1).strip()

    try:
        return json.loads(text)
    except Exception:
        pass

    for start_char, end_char in [('{', '}'), ('[', ']')]:
        start_idx = text.find(start_char)
        end_idx = text.rfind(end_char)
        if start_idx != -1 and end_idx > start_idx:
            try:
                return json.loads(text[start_idx:end_idx + 1])
            except Exception:
                continue
    return None


def _build_citations_from_chunks(chunks: List[Dict[str, Any]], source_ids: Optional[List[int]] = None) -> List[Dict[str, Any]]:
    """Convert chunk dicts into verified citation records."""
    selected = []
    if source_ids:
        seen = set()
        for sid in source_ids:
            if isinstance(sid, int) and 1 <= sid <= len(chunks) and sid not in seen:
                seen.add(sid)
                selected.append((sid, chunks[sid - 1]))
    else:
        selected = list(enumerate(chunks, start=1))

    citations = []
    for idx, c in selected:
        txt = c.get('text', '')
        citations.append(
            {
                'source_index': idx,
                'chunk_id': c.get('chunk_id'),
                'document_id': c['document_id'],
                'document_title': c['document_title'],
                'chunk_index': c.get('chunk_index', 0),
                'page': c.get('page_number'),
                'section_title': c.get('section_title', ''),
                'snippet': txt[:220] + ('...' if len(txt) > 220 else ''),
                'full_text': txt,
            }
        )
    return citations


def _gather_balanced_chunks(documents: List[Document], per_doc: int = 5) -> List[Dict[str, Any]]:
    """Collect balanced representative chunks across multiple documents."""
    collected: List[Dict[str, Any]] = []
    for doc in documents:
        chunks = list(doc.chunks.order_by('index')[:per_doc])
        for c in chunks:
            collected.append(
                {
                    'chunk_id': c.id,
                    'document_id': doc.id,
                    'document_title': doc.title,
                    'chunk_index': c.index,
                    'page_number': c.page_number,
                    'section_title': c.section_title,
                    'text': c.text,
                }
            )
    return collected


class KnowledgeExtractionService:
    """Extracts structured entities and relationships from documents."""

    VALID_TYPES = {c[0] for c in KnowledgeEntry.EntityType.choices}

    def extract_for_documents(
        self,
        workspace,
        documents: List[Document],
        user=None,
        entity_types: Optional[List[str]] = None,
    ) -> Tuple[List[KnowledgeEntry], List[KnowledgeRelation]]:
        target_types = [t for t in (entity_types or list(self.VALID_TYPES)) if t in self.VALID_TYPES]
        created_entries: List[KnowledgeEntry] = []
        created_relations: List[KnowledgeRelation] = []
        llm = _get_llm(temperature=0.1, user=user)

        for doc in documents:
            chunks = list(doc.chunks.order_by('index')[:12])
            if not chunks:
                continue

            chunk_dicts = [
                {
                    'chunk_id': c.id,
                    'document_id': doc.id,
                    'document_title': doc.title,
                    'chunk_index': c.index,
                    'page_number': c.page_number,
                    'section_title': c.section_title,
                    'text': c.text,
                }
                for c in chunks
            ]
            context = '\n\n'.join(
                wrap_untrusted_chunk(i, cd) for i, cd in enumerate(chunk_dicts, start=1)
            )

            parsed = None
            if llm:
                prompt = f"""{PROMPT_INJECTION_GUARDRAIL}
Extract structured knowledge from the document excerpts below.
Allowed entity_type values: {', '.join(target_types)}.
Return ONLY valid JSON matching this schema:
{{
  "entities": [
    {{
      "entity_type": "CONCEPT|PERSON|METHOD|ALGORITHM|METRIC_DATE|FINDING|PRO_CON|DEFINITION",
      "name": "concise name",
      "description": "clear 1-2 sentence explanation",
      "source_index": 1,
      "structured_data": {{"details": "optional key metrics, pros/cons, or formula"}}
    }}
  ],
  "relations": [
    {{
      "source_name": "entity name A",
      "target_name": "entity name B",
      "relation_type": "USES|IMPROVES|AUTHORED|MEASURED_BY|CONTRASTS_WITH|PART_OF|DEFINES",
      "description": "short explanation of relationship"
    }}
  ]
}}

Excerpts:
{context}
"""
                try:
                    resp = llm.invoke(prompt)
                    parsed = _extract_json_payload(resp.content)
                except Exception:
                    parsed = None

            if not isinstance(parsed, dict) or not parsed.get('entities'):
                parsed = self._heuristic_extract(doc, chunks, target_types)

            name_to_entry: Dict[str, KnowledgeEntry] = {}
            for item in parsed.get('entities', [])[:40]:
                etype = str(item.get('entity_type', 'CONCEPT')).upper()
                if etype not in self.VALID_TYPES:
                    etype = 'CONCEPT'
                name = str(item.get('name', '')).strip()[:255]
                if not name:
                    continue
                src_idx = item.get('source_index', 1)
                chunk_obj = (
                    chunks[src_idx - 1]
                    if isinstance(src_idx, int) and 1 <= src_idx <= len(chunks)
                    else chunks[0]
                )
                entry = KnowledgeEntry.objects.create(
                    workspace=workspace,
                    document=doc,
                    chunk=chunk_obj,
                    entity_type=etype,
                    name=name,
                    description=str(item.get('description', '')),
                    structured_data=item.get('structured_data') if isinstance(item.get('structured_data'), dict) else {},
                    page_number=chunk_obj.page_number,
                    confidence=0.88 if llm else 0.65,
                    created_by=user,
                )
                created_entries.append(entry)
                name_to_entry[name.lower()] = entry

            for rel in parsed.get('relations', [])[:40]:
                src = name_to_entry.get(str(rel.get('source_name', '')).strip().lower())
                tgt = name_to_entry.get(str(rel.get('target_name', '')).strip().lower())
                if src and tgt and src.id != tgt.id:
                    rel_obj = KnowledgeRelation.objects.create(
                        workspace=workspace,
                        source=src,
                        target=tgt,
                        relation_type=str(rel.get('relation_type', 'RELATED_TO')).upper()[:80],
                        description=str(rel.get('description', '')),
                        document=doc,
                    )
                    created_relations.append(rel_obj)

        return created_entries, created_relations

    def _heuristic_extract(
        self, doc: Document, chunks: List[DocumentChunk], target_types: List[str]
    ) -> Dict[str, Any]:
        """Deterministic fallback extractor using headings, numbers/dates, and definitions."""
        entities = []
        relations = []
        seen_names = set()

        for idx, chunk in enumerate(chunks, start=1):
            if chunk.section_title and chunk.section_title.lower() not in seen_names:
                seen_names.add(chunk.section_title.lower())
                entities.append(
                    {
                        'entity_type': 'CONCEPT',
                        'name': chunk.section_title[:120],
                        'description': chunk.text[:220],
                        'source_index': idx,
                        'structured_data': {'page': chunk.page_number},
                    }
                )

            # Extract metric/date tokens
            for num_match in re.findall(r'\b(?:\d{4}|\d+(?:\.\d+)?%)\b', chunk.text)[:3]:
                label = f"Metric/Year {num_match}"
                if label.lower() not in seen_names:
                    seen_names.add(label.lower())
                    entities.append(
                        {
                            'entity_type': 'METRIC_DATE',
                            'name': label,
                            'description': chunk.text[:180],
                            'source_index': idx,
                            'structured_data': {'value': num_match},
                        }
                    )

            # Extract definition sentences ("X is ...", "X refers to ...")
            for sent in re.split(r'[.!\n]+', chunk.text):
                m = re.match(r'^\s*([A-Z][\w\s-]{2,40})\s+(?:is|are|refers to|means)\s+(.{15,180})', sent.strip())
                if m:
                    term = m.group(1).strip()
                    if term.lower() not in seen_names:
                        seen_names.add(term.lower())
                        entities.append(
                            {
                                'entity_type': 'DEFINITION',
                                'name': term,
                                'description': sent.strip(),
                                'source_index': idx,
                                'structured_data': {},
                            }
                        )

        if len(entities) >= 2:
            for i in range(min(len(entities) - 1, 5)):
                relations.append(
                    {
                        'source_name': entities[i]['name'],
                        'target_name': entities[i + 1]['name'],
                        'relation_type': 'CO_OCCURS_IN_DOCUMENT',
                        'description': f'Both appear in {doc.title}',
                    }
                )

        return {'entities': entities, 'relations': relations}


class DocumentComparisonService:
    """Compares multiple documents on similarities, differences, methods, findings, and contradictions."""

    def compare(
        self,
        workspace,
        documents: List[Document],
        focus_prompt: str = '',
        title: str = '',
        user=None,
    ) -> DocumentComparison:
        if focus_prompt:
            orchestrator = RAGOrchestrator(user=user)
            chunks, _ = orchestrator.retrieve_chunks(
                query=focus_prompt,
                scope={
                    'workspace_id': workspace.id,
                    'document_ids': [d.id for d in documents],
                },
                top_k=min(15, len(documents) * 5),
                search_mode='hybrid',
            )
            if not chunks:
                chunks = _gather_balanced_chunks(documents, per_doc=4)
        else:
            chunks = _gather_balanced_chunks(documents, per_doc=4)

        context = '\n\n'.join(wrap_untrusted_chunk(i, c) for i, c in enumerate(chunks, start=1))
        llm = _get_llm(temperature=0.2, user=user)
        parsed = None

        if llm and chunks:
            prompt = f"""{PROMPT_INJECTION_GUARDRAIL}
Compare the following documents rigorously.
Focus: {focus_prompt or 'Comprehensive comparison of scope, methods, findings, strengths, limitations, and potential contradictions.'}

CRITICAL INSTRUCTION ON CONTRADICTIONS:
Only flag a contradiction if two documents make genuinely conflicting claims about the same phenomenon, metric, or fact. Do NOT mark complementary details or different scopes as contradictions.

Return ONLY valid JSON with this structure:
{{
  "summary": "Executive synthesis paragraph citing [Source N]",
  "similarities": [{{"point": "...", "source_ids": [1, 3]}}],
  "differences": [{{"aspect": "...", "details": "...", "source_ids": [1, 2]}}],
  "methods_comparison": [{{"document": "...", "methods": "...", "source_ids": [1]}}],
  "findings_comparison": [{{"document": "...", "findings": "...", "source_ids": [2]}}],
  "strengths_limitations": [{{"document": "...", "strengths": "...", "limitations": "...", "source_ids": [1]}}],
  "contradictions": [{{"topic": "...", "claim_a": "...", "claim_b": "...", "assessment": "...", "source_ids": [1, 2]}}],
  "comparison_table": {{
    "columns": ["Dimension", {', '.join(json.dumps(d.title) for d in documents)}],
    "rows": [["Scope", "..."]]
  }}
}}

Excerpts:
{context}
"""
            try:
                resp = llm.invoke(prompt)
                parsed = _extract_json_payload(resp.content)
            except Exception:
                parsed = None

        if not isinstance(parsed, dict) or not parsed.get('summary'):
            parsed = self._fallback_comparison(documents, chunks)

        citations = _build_citations_from_chunks(chunks)
        comp_title = title or f"Comparison: {' vs '.join(d.title[:30] for d in documents[:3])}"

        comparison = DocumentComparison.objects.create(
            workspace=workspace,
            title=comp_title[:255],
            focus_prompt=focus_prompt,
            summary=parsed.get('summary', ''),
            similarities=parsed.get('similarities', []),
            differences=parsed.get('differences', []),
            methods_comparison=parsed.get('methods_comparison', []),
            findings_comparison=parsed.get('findings_comparison', []),
            strengths_limitations=parsed.get('strengths_limitations', []),
            contradictions=parsed.get('contradictions', []),
            comparison_table=parsed.get('comparison_table', {}),
            citations=citations,
            created_by=user,
        )
        comparison.documents.set(documents)
        return comparison

    def _fallback_comparison(
        self, documents: List[Document], chunks: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        doc_tokens = {}
        for doc in documents:
            txt = ' '.join(c['text'] for c in chunks if c['document_id'] == doc.id)
            doc_tokens[doc.id] = {t for t in tokenize_multilingual(txt) if len(t) > 3}

        shared_terms = set.intersection(*doc_tokens.values()) if doc_tokens else set()
        return {
            'summary': f"Comparative overview across {len(documents)} documents ({', '.join(d.title for d in documents)}).",
            'similarities': [
                {
                    'point': f"Shared core terms: {', '.join(sorted(list(shared_terms))[:10]) or 'N/A'}",
                    'source_ids': list(range(1, min(len(chunks) + 1, 5))),
                }
            ],
            'differences': [
                {
                    'aspect': 'Document Scope & Volume',
                    'details': '; '.join(
                        f"{d.title}: {d.num_pages} page(s), {d.num_chunks} chunks" for d in documents
                    ),
                    'source_ids': [1] if chunks else [],
                }
            ],
            'methods_comparison': [
                {
                    'document': d.title,
                    'methods': ', '.join(
                        item.get('title', '') for item in (d.structure_outline or [])[:5]
                    )
                    or 'General text sections',
                    'source_ids': [],
                }
                for d in documents
            ],
            'findings_comparison': [
                {
                    'document': d.title,
                    'findings': next(
                        (c['text'][:200] for c in chunks if c['document_id'] == d.id),
                        'No excerpts available',
                    ),
                    'source_ids': [],
                }
                for d in documents
            ],
            'strengths_limitations': [
                {
                    'document': d.title,
                    'strengths': f'{d.num_chunks} indexed sections',
                    'limitations': 'Automated structural fallback summary',
                    'source_ids': [],
                }
                for d in documents
            ],
            'contradictions': [],
            'comparison_table': {
                'columns': ['Attribute'] + [d.title for d in documents],
                'rows': [
                    ['File Type'] + [d.file_type.upper() for d in documents],
                    ['Pages'] + [str(d.num_pages) for d in documents],
                    ['Chunks'] + [str(d.num_chunks) for d in documents],
                ],
            },
        }


class ResearchService:
    """Deep multi-document Research Mode synthesis."""

    def run_research(
        self,
        workspace,
        topic: str,
        collection=None,
        documents: Optional[List[Document]] = None,
        user=None,
    ) -> ResearchReport:
        orchestrator = RAGOrchestrator(user=user)
        scope = {
            'user': user,
            'workspace_id': workspace.id,
            'collection_id': collection.id if collection else None,
            'document_ids': [d.id for d in documents] if documents else None,
        }
        chunks, stats = orchestrator.retrieve_chunks(
            query=topic,
            scope=scope,
            top_k=14,
            search_mode='hybrid',
        )

        llm = _get_llm(temperature=0.2, user=user)
        parsed = None
        if llm and chunks:
            context = '\n\n'.join(wrap_untrusted_chunk(i, c) for i, c in enumerate(chunks, start=1))
            prompt = f"""{PROMPT_INJECTION_GUARDRAIL}
Conduct a deep, source-grounded research synthesis on the topic:
"{topic}"

Return ONLY valid JSON:
{{
  "executive_summary": "Cohesive multi-paragraph overview with inline [Source N] citations.",
  "key_findings": [{{"claim": "...", "evidence": "...", "source_ids": [1, 2]}}],
  "consensus_points": [{{"point": "...", "source_ids": [1, 3]}}],
  "divergence_points": [{{"topic": "...", "perspectives": "...", "source_ids": [2, 4]}}],
  "report_markdown": "Full structured Markdown research report with headings and [Source N] citations."
}}

Excerpts:
{context}
"""
            try:
                resp = llm.invoke(prompt)
                parsed = _extract_json_payload(resp.content)
            except Exception:
                parsed = None

        if not isinstance(parsed, dict) or not parsed.get('executive_summary'):
            if chunks:
                summary_lines = [
                    f"- **{c['document_title']}** (Page {c.get('page_number') or 'N/A'}) [Source {i}]: {c['text'][:200]}..."
                    for i, c in enumerate(chunks[:5], start=1)
                ]
                parsed = {
                    'executive_summary': f"Synthesized {len(chunks)} relevant excerpts for '{topic}'.",
                    'key_findings': [
                        {
                            'claim': c['text'][:180],
                            'evidence': c['document_title'],
                            'source_ids': [i],
                        }
                        for i, c in enumerate(chunks[:5], start=1)
                    ],
                    'consensus_points': [],
                    'divergence_points': [],
                    'report_markdown': f"# Research Report: {topic}\n\n## Key Evidence\n" + '\n'.join(summary_lines),
                }
            else:
                parsed = {
                    'executive_summary': f"No relevant indexed sources were found in the selected scope for '{topic}'.",
                    'key_findings': [],
                    'consensus_points': [],
                    'divergence_points': [],
                    'report_markdown': f"# Research Report: {topic}\n\nNo matching documents found in the selected scope.",
                }

        citations = _build_citations_from_chunks(chunks)
        report = ResearchReport.objects.create(
            workspace=workspace,
            collection=collection,
            topic=topic[:500],
            status='COMPLETED',
            executive_summary=parsed.get('executive_summary', ''),
            key_findings=parsed.get('key_findings', []),
            consensus_points=parsed.get('consensus_points', []),
            divergence_points=parsed.get('divergence_points', []),
            report_markdown=parsed.get('report_markdown', ''),
            citations=citations,
            metadata={'retrieval_stats': stats, 'num_sources': len(citations)},
            created_by=user,
        )
        if documents:
            report.documents.set(documents)
        else:
            doc_ids = {c['document_id'] for c in chunks}
            if doc_ids:
                report.documents.set(Document.objects.filter(id__in=doc_ids))
        return report


class SmartLearningService:
    """Generates educational summaries, flashcards, practice questions, and interactive quizzes."""

    def generate_study_set(
        self,
        workspace,
        documents: List[Document],
        title: str = '',
        user=None,
    ) -> StudySet:
        chunks = _gather_balanced_chunks(documents, per_doc=6)
        context = '\n\n'.join(wrap_untrusted_chunk(i, c) for i, c in enumerate(chunks, start=1))
        llm = _get_llm(temperature=0.3, user=user)
        parsed = None

        if llm and chunks:
            prompt = f"""{PROMPT_INJECTION_GUARDRAIL}
Transform the provided document excerpts into a rich Smart Learning study pack.
Return ONLY valid JSON:
{{
  "educational_summary": "Clear, learner-friendly summary covering core concepts.",
  "simplified_explanations": [{{"concept": "...", "simple_explanation": "...", "analogy": "..."}}],
  "key_takeaways": ["Takeaway 1", "Takeaway 2"],
  "flashcards": [{{"id": 1, "front": "Question or term", "back": "Clear answer", "source": "Doc title / Page", "mastered": false}}],
  "practice_questions": [{{"question": "Open-ended conceptual question", "model_answer": "Detailed reference answer"}}],
  "quiz_questions": [{{"id": 1, "question": "Multiple choice question", "options": ["A", "B", "C", "D"], "correct_index": 0, "explanation": "Why this is correct"}}]
}}

Generate 6-8 flashcards, 4 practice questions, and 5 multiple-choice quiz questions.
Excerpts:
{context}
"""
            try:
                resp = llm.invoke(prompt)
                parsed = _extract_json_payload(resp.content)
            except Exception:
                parsed = None

        if not isinstance(parsed, dict) or not parsed.get('flashcards'):
            parsed = self._fallback_study_set(documents, chunks)

        study_title = title or f"Study Pack: {', '.join(d.title[:35] for d in documents[:2])}"
        study_set = StudySet.objects.create(
            workspace=workspace,
            title=study_title[:255],
            educational_summary=parsed.get('educational_summary', ''),
            simplified_explanations=parsed.get('simplified_explanations', []),
            key_takeaways=parsed.get('key_takeaways', []),
            flashcards=parsed.get('flashcards', []),
            practice_questions=parsed.get('practice_questions', []),
            quiz_questions=parsed.get('quiz_questions', []),
            created_by=user,
        )
        study_set.documents.set(documents)
        return study_set

    def _fallback_study_set(
        self, documents: List[Document], chunks: List[Dict[str, Any]]
    ) -> Dict[str, Any]:
        flashcards = []
        quiz_questions = []
        takeaways = []
        for idx, c in enumerate(chunks[:6], start=1):
            label = c.get('section_title') or f"{c['document_title']} (Page {c.get('page_number') or 1})"
            snippet = c['text'][:200]
            takeaways.append(f"{label}: {snippet[:120]}")
            flashcards.append(
                {
                    'id': idx,
                    'front': f"What is covered in {label}?",
                    'back': snippet,
                    'source': f"{c['document_title']} (p.{c.get('page_number') or 1})",
                    'mastered': False,
                }
            )
            if idx <= 4:
                quiz_questions.append(
                    {
                        'id': idx,
                        'question': f"Which source covers: '{snippet[:80]}...'?",
                        'options': [
                            c['document_title'],
                            'Unrelated External Archive',
                            'System Log Only',
                            'None of the above',
                        ],
                        'correct_index': 0,
                        'explanation': f"This passage appears in {c['document_title']} on page {c.get('page_number') or 1}.",
                    }
                )

        return {
            'educational_summary': f"Study guide compiled from {len(documents)} document(s) covering {len(chunks)} key sections.",
            'simplified_explanations': [
                {
                    'concept': c.get('section_title') or c['document_title'],
                    'simple_explanation': c['text'][:220],
                    'analogy': 'Core building block from the source material.',
                }
                for c in chunks[:3]
            ],
            'key_takeaways': takeaways,
            'flashcards': flashcards,
            'practice_questions': [
                {
                    'question': f"Summarize the main point of {c.get('section_title') or c['document_title']}.",
                    'model_answer': c['text'][:260],
                }
                for c in chunks[:3]
            ],
            'quiz_questions': quiz_questions,
        }
