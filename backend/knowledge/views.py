"""
Views for Dashboard, Advanced Search, Notes, Knowledge Extraction & Graph,
Document Comparison, Research Mode, Smart Learning, and Knowledge Analytics.
"""

import re
import time
from collections import Counter
from typing import Dict, List

from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.views import APIView

from chat.models import ChatMessage, ChatSession, MessageFeedback
from documents.models import Document, DocumentChunk, Tag
from documents.serializers import DocumentSerializer
from knowledge.models import (
    DocumentComparison,
    KnowledgeEntry,
    KnowledgeRelation,
    Note,
    QuizAttempt,
    ResearchReport,
    SearchQueryLog,
    StudySet,
)
from knowledge.serializers import (
    DocumentComparisonSerializer,
    KnowledgeEntrySerializer,
    KnowledgeRelationSerializer,
    NoteSerializer,
    QuizAttemptSerializer,
    ResearchReportSerializer,
    StudySetSerializer,
)
from knowledge.services import (
    DocumentComparisonService,
    KnowledgeExtractionService,
    ResearchService,
    SmartLearningService,
)
from rag.services import RAGOrchestrator, tokenize_multilingual
from workspaces.models import ActivityLog, Collection, Workspace, WorkspaceMembership
from workspaces.permissions import (
    get_accessible_documents,
    get_accessible_sessions,
    get_accessible_workspaces,
    user_has_workspace_role,
)
from workspaces.serializers import ActivityLogSerializer
from workspaces.services import ensure_personal_workspace, log_activity


def _resolve_workspace(request, workspace_id=None, min_role=WorkspaceMembership.Role.VIEWER):
    ws_id = workspace_id or request.query_params.get('workspace_id') or request.data.get('workspace_id')
    if ws_id:
        ws = get_object_or_404(Workspace, id=ws_id)
        if not user_has_workspace_role(request.user, ws, min_role):
            return None, Response(
                {'error': f'{min_role} role or higher required in this workspace.'},
                status=status.HTTP_403_FORBIDDEN,
            )
        return ws, None
    return ensure_personal_workspace(request.user), None


def _highlight_snippet(text: str, query: str, max_len: int = 260) -> str:
    tokens = [t for t in tokenize_multilingual(query) if len(t) > 1]
    lower = text.lower()
    best_pos = 0
    for t in tokens:
        pos = lower.find(t)
        if pos != -1:
            best_pos = max(0, pos - 60)
            break
    snippet = text[best_pos:best_pos + max_len]
    if best_pos > 0:
        snippet = '...' + snippet
    if best_pos + max_len < len(text):
        snippet = snippet + '...'
    return snippet


class DashboardView(APIView):
    """Dynamic dashboard summary, processing queue, activity stream, and smart suggestions."""

    def get(self, request):
        workspace_id = request.query_params.get('workspace_id')
        accessible_workspaces = get_accessible_workspaces(request.user)
        ensure_personal_workspace(request.user)

        active_workspace = None
        if workspace_id:
            active_workspace = get_object_or_404(accessible_workspaces, id=workspace_id)

        docs_qs = get_accessible_documents(
            request.user, workspace_id=active_workspace.id if active_workspace else None
        )
        base_docs = Document.objects.filter(id__in=docs_qs.values('id'))
        sessions_qs = get_accessible_sessions(
            request.user, workspace_id=active_workspace.id if active_workspace else None
        )

        ws_filter = {'workspace': active_workspace} if active_workspace else {
            'workspace__in': accessible_workspaces
        }

        collections_count = Collection.objects.filter(**ws_filter).count()
        notes_count = Note.objects.filter(**ws_filter).count()
        knowledge_count = KnowledgeEntry.objects.filter(**ws_filter).count()

        status_counts_raw = base_docs.values('status').annotate(count=Count('id'))
        status_counts = {'UPLOADED': 0, 'PROCESSING': 0, 'READY': 0, 'FAILED': 0}
        for row in status_counts_raw:
            status_counts[row['status']] = row['count']

        storage_bytes = base_docs.aggregate(total=Sum('file_size'))['total'] or 0
        total_chunks = base_docs.aggregate(total=Sum('num_chunks'))['total'] or 0

        file_types_dist = list(
            base_docs.values('file_type').annotate(count=Count('id')).order_by('-count')
        )

        recent_docs = DocumentSerializer(docs_qs.order_by('-created_at')[:6], many=True).data
        processing_docs = DocumentSerializer(
            docs_qs.filter(status__in=['UPLOADED', 'PROCESSING']).order_by('-updated_at')[:5],
            many=True,
        ).data

        recent_sessions = [
            {
                'id': s.id,
                'title': s.title or f'Session {s.id}',
                'assistant_mode': s.assistant_mode,
                'updated_at': s.updated_at,
                'message_count': s.messages.count(),
            }
            for s in sessions_qs.order_by('-updated_at')[:5]
        ]

        activities = ActivityLogSerializer(
            ActivityLog.objects.filter(**ws_filter).select_related('actor')[:10],
            many=True,
        ).data

        # Build dynamic smart suggestions from real data
        suggestions = []
        failed_docs = docs_qs.filter(status='FAILED')[:2]
        for fd in failed_docs:
            suggestions.append(
                {
                    'type': 'retry_failed',
                    'priority': 'high',
                    'title': f'Retry failed processing: {fd.title}',
                    'description': fd.error_message or 'Document failed during ingestion.',
                    'action_path': f'/documents/{fd.id}',
                    'target_id': fd.id,
                }
            )

        ready_without_knowledge = docs_qs.filter(
            status='READY', knowledge_entries__isnull=True
        )[:2]
        for rd in ready_without_knowledge:
            suggestions.append(
                {
                    'type': 'extract_knowledge',
                    'priority': 'medium',
                    'title': f'Extract structured knowledge from {rd.title}',
                    'description': 'Identify concepts, methods, researchers, and build your Knowledge Graph.',
                    'action_path': '/knowledge',
                    'target_id': rd.id,
                }
            )

        ready_count = status_counts['READY']
        if ready_count >= 2 and DocumentComparison.objects.filter(**ws_filter).count() == 0:
            suggestions.append(
                {
                    'type': 'compare_documents',
                    'priority': 'medium',
                    'title': 'Compare your ready documents side-by-side',
                    'description': f'You have {ready_count} ready documents. Generate a comparison matrix.',
                    'action_path': '/compare',
                }
            )

        if ready_count >= 1 and StudySet.objects.filter(**ws_filter).count() == 0:
            suggestions.append(
                {
                    'type': 'smart_learning',
                    'priority': 'low',
                    'title': 'Create flashcards & practice quiz',
                    'description': 'Turn your uploaded documents into an interactive study pack.',
                    'action_path': '/learning',
                }
            )

        unanswered_count = SearchQueryLog.objects.filter(**ws_filter, was_unanswered=True).count()
        if unanswered_count > 0:
            suggestions.append(
                {
                    'type': 'knowledge_gap',
                    'priority': 'high',
                    'title': f'{unanswered_count} unanswered search topic(s) detected',
                    'description': 'Review Knowledge Analytics to see which topics lack supporting documents.',
                    'action_path': '/analytics',
                }
            )

        return Response(
            {
                'stats': {
                    'total_documents': base_docs.count(),
                    'workspaces_count': accessible_workspaces.count(),
                    'collections_count': collections_count,
                    'notes_count': notes_count,
                    'knowledge_entries_count': knowledge_count,
                    'total_chunks': total_chunks,
                    'storage_bytes': storage_bytes,
                    'status_breakdown': {
                        'pending': status_counts['UPLOADED'],
                        'processing': status_counts['PROCESSING'],
                        'completed': status_counts['READY'],
                        'failed': status_counts['FAILED'],
                    },
                },
                'knowledge_overview': {
                    'file_types': file_types_dist,
                },
                'recent_documents': recent_docs,
                'processing_queue': processing_docs,
                'recent_conversations': recent_sessions,
                'recent_activities': activities,
                'smart_suggestions': suggestions,
            }
        )


class AdvancedSearchView(APIView):
    """Standalone semantic, keyword, and hybrid search across authorized documents."""

    def get(self, request):
        return self._run_search(request, request.query_params)

    def post(self, request):
        return self._run_search(request, request.data)

    def _run_search(self, request, params):
        query = (params.get('q') or params.get('query') or '').strip()
        if not query:
            return Response({'error': 'Query parameter q is required.'}, status=status.HTTP_400_BAD_REQUEST)

        mode = (params.get('mode') or params.get('search_mode') or 'hybrid').lower()
        if mode not in ('hybrid', 'semantic', 'keyword'):
            mode = 'hybrid'

        workspace_id = params.get('workspace_id')
        collection_id = params.get('collection_id')
        file_type = params.get('file_type')
        date_from = params.get('date_from')
        date_to = params.get('date_to')
        top_k = min(int(params.get('top_k', 15)), 50)

        tag_ids = params.get('tag_ids')
        if isinstance(tag_ids, str):
            tag_ids = [int(x) for x in tag_ids.split(',') if x.strip().isdigit()]
        doc_ids = params.get('document_ids')
        if isinstance(doc_ids, str):
            doc_ids = [int(x) for x in doc_ids.split(',') if x.strip().isdigit()]

        if workspace_id:
            ws = get_object_or_404(Workspace, id=workspace_id)
            if not user_has_workspace_role(request.user, ws, WorkspaceMembership.Role.VIEWER):
                return Response({'error': 'Access denied.'}, status=status.HTTP_403_FORBIDDEN)

        start = time.time()
        scope = {
            'user': request.user,
            'workspace_id': int(workspace_id) if workspace_id else None,
            'collection_id': int(collection_id) if collection_id else None,
            'document_ids': doc_ids or None,
            'file_types': [file_type] if file_type else None,
            'tag_ids': tag_ids or None,
            'date_from': date_from or None,
            'date_to': date_to or None,
        }

        orchestrator = RAGOrchestrator(user=request.user)
        results, stats = orchestrator.retrieve_chunks(
            query=query,
            scope=scope,
            top_k=top_k,
            search_mode=mode,
        )

        # Filter out zero-signal chunks so non-matching queries cleanly report 0 results
        actual_mode = stats.get('actual_mode', mode)
        if actual_mode == 'keyword':
            results = [r for r in results if r['keyword_score'] > 0]
        else:
            results = [r for r in results if r['score'] > 0]

        # Attach surrounding context chunks + document tags
        doc_cache: Dict[int, Document] = {}
        enriched = []
        for r in results:
            doc_id = r['document_id']
            if doc_id not in doc_cache:
                doc_cache[doc_id] = Document.objects.prefetch_related('tags').get(id=doc_id)
            doc_obj = doc_cache[doc_id]

            neighbors = DocumentChunk.objects.filter(
                document_id=doc_id,
                index__in=[max(0, r['chunk_index'] - 1), r['chunk_index'] + 1],
            ).order_by('index')
            prev_text = ''
            next_text = ''
            for nb in neighbors:
                if nb.index < r['chunk_index']:
                    prev_text = nb.text
                elif nb.index > r['chunk_index']:
                    next_text = nb.text

            enriched.append(
                {
                    **r,
                    'highlighted_snippet': _highlight_snippet(r['text'], query),
                    'tags': [{'id': t.id, 'name': t.name, 'color': t.color} for t in doc_obj.tags.all()],
                    'created_at': doc_obj.created_at,
                    'surrounding_context': {
                        'previous': prev_text,
                        'next': next_text,
                    },
                }
            )

        elapsed_ms = round((time.time() - start) * 1000, 1)
        top_score = enriched[0]['score'] if enriched else 0.0
        ws_obj = Workspace.objects.filter(id=workspace_id).first() if workspace_id else ensure_personal_workspace(request.user)
        SearchQueryLog.objects.create(
            workspace=ws_obj,
            user=request.user,
            query=query,
            search_mode=stats.get('actual_mode', mode),
            filters={'file_type': file_type, 'collection_id': collection_id},
            results_count=len(enriched),
            top_score=top_score,
            response_time_ms=elapsed_ms,
            was_unanswered=len(enriched) == 0,
        )

        return Response(
            {
                'query': query,
                'mode': stats.get('actual_mode', mode),
                'fallback_notice': stats.get('fallback_notice', ''),
                'count': len(enriched),
                'response_time_ms': elapsed_ms,
                'results': enriched,
            }
        )


class NoteViewSet(viewsets.ModelViewSet):
    """CRUD & linking for Personal Knowledge Base Notes and Knowledge Pages."""

    serializer_class = NoteSerializer

    def get_queryset(self):
        ws_ids = get_accessible_workspaces(self.request.user).values_list('id', flat=True)
        qs = Note.objects.filter(workspace_id__in=ws_ids).select_related(
            'workspace', 'author', 'linked_document', 'parent_page'
        ).prefetch_related('tags', 'linked_notes')

        params = self.request.query_params
        if params.get('workspace_id'):
            qs = qs.filter(workspace_id=params['workspace_id'])
        if params.get('category'):
            qs = qs.filter(category__iexact=params['category'])
        if params.get('note_type'):
            qs = qs.filter(note_type=params['note_type'])
        if params.get('linked_document'):
            qs = qs.filter(linked_document_id=params['linked_document'])
        if params.get('tag'):
            qs = qs.filter(tags__id=params['tag']) if params['tag'].isdigit() else qs.filter(tags__name__iexact=params['tag'])
        if params.get('search'):
            q = params['search'].strip()
            qs = qs.filter(Q(title__icontains=q) | Q(content__icontains=q) | Q(category__icontains=q))
        return qs.distinct()

    def create(self, request, *args, **kwargs):
        workspace, err = _resolve_workspace(
            request,
            workspace_id=request.data.get('workspace') or request.data.get('workspace_id'),
            min_role=WorkspaceMembership.Role.EDITOR,
        )
        if err:
            return err

        data = request.data.copy() if hasattr(request.data, 'copy') else dict(request.data)
        data['workspace'] = workspace.id

        serializer = self.get_serializer(data=data)
        serializer.is_valid(raise_exception=True)
        note = serializer.save(author=request.user, workspace=workspace)

        tag_ids = request.data.get('tag_ids') or []
        if tag_ids:
            note.tags.set(Tag.objects.filter(id__in=tag_ids, workspace=workspace))

        linked_note_ids = request.data.get('linked_notes') or []
        if linked_note_ids:
            note.linked_notes.set(Note.objects.filter(id__in=linked_note_ids, workspace=workspace))

        log_activity(
            action_type='NOTE_CREATED',
            workspace=workspace,
            actor=request.user,
            target_type='note',
            target_id=note.id,
            target_title=note.title,
        )
        return Response(NoteSerializer(note).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        note = self.get_object()
        if not user_has_workspace_role(request.user, note.workspace, WorkspaceMembership.Role.EDITOR):
            return Response({'error': 'Editor role required.'}, status=status.HTTP_403_FORBIDDEN)
        partial = kwargs.pop('partial', False)
        serializer = self.get_serializer(note, data=request.data, partial=partial)
        serializer.is_valid(raise_exception=True)
        note = serializer.save()

        if 'tag_ids' in request.data:
            note.tags.set(Tag.objects.filter(id__in=request.data.get('tag_ids') or [], workspace=note.workspace))
        if 'linked_notes' in request.data:
            note.linked_notes.set(Note.objects.filter(id__in=request.data.get('linked_notes') or [], workspace=note.workspace))

        return Response(NoteSerializer(note).data)

    def destroy(self, request, *args, **kwargs):
        note = self.get_object()
        if not user_has_workspace_role(request.user, note.workspace, WorkspaceMembership.Role.EDITOR):
            return Response({'error': 'Editor role required.'}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='link-note')
    def link_note(self, request, pk=None):
        """Link or unlink another note bidirectionally."""
        note = self.get_object()
        target_id = request.data.get('target_note_id')
        target = get_object_or_404(Note, id=target_id, workspace=note.workspace)
        unlink = bool(request.data.get('unlink', False))
        if unlink:
            note.linked_notes.remove(target)
        else:
            note.linked_notes.add(target)
        return Response(NoteSerializer(note).data)


class KnowledgeEntryViewSet(viewsets.ModelViewSet):
    """View, filter, and convert extracted structured knowledge entries."""

    serializer_class = KnowledgeEntrySerializer

    def get_queryset(self):
        ws_ids = get_accessible_workspaces(self.request.user).values_list('id', flat=True)
        qs = KnowledgeEntry.objects.filter(workspace_id__in=ws_ids).select_related('document', 'chunk')
        params = self.request.query_params
        if params.get('workspace_id'):
            qs = qs.filter(workspace_id=params['workspace_id'])
        if params.get('document_id'):
            qs = qs.filter(document_id=params['document_id'])
        if params.get('entity_type'):
            qs = qs.filter(entity_type=params['entity_type'].upper())
        if params.get('q'):
            q = params['q'].strip()
            qs = qs.filter(Q(name__icontains=q) | Q(description__icontains=q))
        return qs

    @action(detail=True, methods=['post'], url_path='to-note')
    def to_note(self, request, pk=None):
        """Convert an extracted knowledge entry into a saved Note."""
        entry = self.get_object()
        note = Note.objects.create(
            workspace=entry.workspace,
            author=request.user,
            title=f"[{entry.get_entity_type_display()}] {entry.name}"[:255],
            content=f"**Type:** {entry.get_entity_type_display()}\n**Source:** {entry.document.title} (Page {entry.page_number or 'N/A'})\n\n{entry.description}",
            category=entry.entity_type,
            linked_document=entry.document,
            linked_chunk=entry.chunk,
            note_type=Note.NoteType.EXTRACTED_INSIGHT,
        )
        return Response(NoteSerializer(note).data, status=status.HTTP_201_CREATED)


class ExtractKnowledgeView(APIView):
    """Trigger structured knowledge extraction on one or more documents."""

    def post(self, request):
        workspace, err = _resolve_workspace(
            request, min_role=WorkspaceMembership.Role.EDITOR
        )
        if err:
            return err

        doc_ids = request.data.get('document_ids') or []
        entity_types = request.data.get('entity_types')

        docs_qs = get_accessible_documents(request.user, workspace_id=workspace.id).filter(status='READY')
        if doc_ids:
            docs_qs = docs_qs.filter(id__in=doc_ids)
        docs = list(docs_qs)
        if not docs:
            return Response(
                {'error': 'No ready documents found in scope to extract knowledge from.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        service = KnowledgeExtractionService()
        entries, relations = service.extract_for_documents(
            workspace=workspace,
            documents=docs,
            user=request.user,
            entity_types=entity_types,
        )

        log_activity(
            action_type='KNOWLEDGE_EXTRACTED',
            workspace=workspace,
            actor=request.user,
            target_type='workspace',
            target_id=workspace.id,
            target_title=f'{len(entries)} entities from {len(docs)} doc(s)',
        )
        return Response(
            {
                'entries_created': len(entries),
                'relations_created': len(relations),
                'entries': KnowledgeEntrySerializer(entries, many=True).data,
                'relations': KnowledgeRelationSerializer(relations, many=True).data,
            },
            status=status.HTTP_201_CREATED,
        )


class KnowledgeGraphView(APIView):
    """Build interactive Knowledge Graph nodes and edges for a workspace."""

    def get(self, request):
        workspace, err = _resolve_workspace(request, min_role=WorkspaceMembership.Role.VIEWER)
        if err:
            return err

        docs = list(
            get_accessible_documents(request.user, workspace_id=workspace.id).filter(status='READY')[:50]
        )
        entries = list(
            KnowledgeEntry.objects.filter(workspace=workspace).select_related('document')[:120]
        )
        relations = list(
            KnowledgeRelation.objects.filter(workspace=workspace).select_related('source', 'target')[:160]
        )
        notes = list(
            Note.objects.filter(workspace=workspace).prefetch_related('linked_notes')[:50]
        )

        nodes = []
        edges = []
        seen_edge_keys = set()

        def add_edge(src, tgt, label, etype='relation'):
            key = f'{src}->{tgt}:{label}'
            if key not in seen_edge_keys:
                seen_edge_keys.add(key)
                edges.append({'source': src, 'target': tgt, 'label': label, 'type': etype})

        for d in docs:
            nodes.append(
                {
                    'id': f'doc-{d.id}',
                    'raw_id': d.id,
                    'node_type': 'DOCUMENT',
                    'label': d.title,
                    'subtitle': f'{d.file_type.upper()} • {d.num_pages}p',
                    'document_id': d.id,
                }
            )

        # Track shared concept names across documents
        concept_to_doc_nodes: Dict[str, List[str]] = {}
        for e in entries:
            eid = f'ent-{e.id}'
            nodes.append(
                {
                    'id': eid,
                    'raw_id': e.id,
                    'node_type': e.entity_type,
                    'label': e.name,
                    'subtitle': e.description[:140],
                    'document_id': e.document_id,
                    'document_title': e.document.title,
                    'page_number': e.page_number,
                }
            )
            add_edge(f'doc-{e.document_id}', eid, 'CONTAINS', 'document_entity')
            concept_to_doc_nodes.setdefault(e.name.lower(), []).append(eid)

        for r in relations:
            add_edge(f'ent-{r.source_id}', f'ent-{r.target_id}', r.relation_type, 'semantic')

        # Connect identical concepts across different documents
        for _, eids in concept_to_doc_nodes.items():
            if len(eids) > 1:
                for i in range(len(eids) - 1):
                    add_edge(eids[i], eids[i + 1], 'SHARED_CONCEPT', 'cross_doc')

        for n in notes:
            nid = f'note-{n.id}'
            nodes.append(
                {
                    'id': nid,
                    'raw_id': n.id,
                    'node_type': 'NOTE',
                    'label': n.title,
                    'subtitle': n.category or n.note_type,
                    'document_id': n.linked_document_id,
                }
            )
            if n.linked_document_id:
                add_edge(nid, f'doc-{n.linked_document_id}', 'ANNOTATES', 'note_doc')
            for ln in n.linked_notes.all():
                if n.id < ln.id:
                    add_edge(nid, f'note-{ln.id}', 'LINKED_NOTE', 'note_link')

        return Response(
            {
                'workspace_id': workspace.id,
                'nodes': nodes,
                'edges': edges,
                'stats': {
                    'total_nodes': len(nodes),
                    'total_edges': len(edges),
                    'documents': len(docs),
                    'entities': len(entries),
                    'notes': len(notes),
                },
            }
        )


class DocumentComparisonViewSet(viewsets.ModelViewSet):
    """Generate and retrieve multi-document comparisons."""

    serializer_class = DocumentComparisonSerializer

    def get_queryset(self):
        ws_ids = get_accessible_workspaces(self.request.user).values_list('id', flat=True)
        qs = DocumentComparison.objects.filter(workspace_id__in=ws_ids).prefetch_related('documents')
        if self.request.query_params.get('workspace_id'):
            qs = qs.filter(workspace_id=self.request.query_params['workspace_id'])
        return qs

    def create(self, request, *args, **kwargs):
        workspace, err = _resolve_workspace(request, min_role=WorkspaceMembership.Role.VIEWER)
        if err:
            return err

        doc_ids = request.data.get('document_ids') or []
        if len(doc_ids) < 2:
            return Response(
                {'error': 'Select at least 2 ready documents to compare.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        docs = list(
            get_accessible_documents(request.user, workspace_id=workspace.id).filter(
                id__in=doc_ids, status='READY'
            )
        )
        if len(docs) < 2:
            return Response(
                {'error': 'At least 2 READY documents in this workspace are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        service = DocumentComparisonService()
        comparison = service.compare(
            workspace=workspace,
            documents=docs,
            focus_prompt=request.data.get('focus_prompt', ''),
            title=request.data.get('title', ''),
            user=request.user,
        )
        log_activity(
            action_type='DOCUMENTS_COMPARED',
            workspace=workspace,
            actor=request.user,
            target_type='comparison',
            target_id=comparison.id,
            target_title=comparison.title,
        )
        return Response(DocumentComparisonSerializer(comparison).data, status=status.HTTP_201_CREATED)


class ResearchReportViewSet(viewsets.ModelViewSet):
    """Deep Research Mode reports across workspace/collection/documents."""

    serializer_class = ResearchReportSerializer

    def get_queryset(self):
        ws_ids = get_accessible_workspaces(self.request.user).values_list('id', flat=True)
        qs = ResearchReport.objects.filter(workspace_id__in=ws_ids).prefetch_related('documents')
        if self.request.query_params.get('workspace_id'):
            qs = qs.filter(workspace_id=self.request.query_params['workspace_id'])
        return qs

    def create(self, request, *args, **kwargs):
        return self._run_research(request)

    @action(detail=False, methods=['post'], url_path='run')
    def run(self, request):
        return self._run_research(request)

    def _run_research(self, request):
        workspace, err = _resolve_workspace(request, min_role=WorkspaceMembership.Role.VIEWER)
        if err:
            return err

        topic = (request.data.get('topic') or '').strip()
        if not topic:
            return Response({'error': 'Research topic is required.'}, status=status.HTTP_400_BAD_REQUEST)

        collection = None
        col_id = request.data.get('collection_id')
        if col_id:
            collection = get_object_or_404(Collection, id=col_id, workspace=workspace)

        doc_ids = request.data.get('document_ids') or []
        docs = None
        if doc_ids:
            docs = list(
                get_accessible_documents(request.user, workspace_id=workspace.id).filter(
                    id__in=doc_ids, status='READY'
                )
            )

        service = ResearchService()
        report = service.run_research(
            workspace=workspace,
            topic=topic,
            collection=collection,
            documents=docs,
            user=request.user,
        )
        log_activity(
            action_type='RESEARCH_COMPLETED',
            workspace=workspace,
            actor=request.user,
            target_type='research',
            target_id=report.id,
            target_title=report.topic,
        )
        return Response(ResearchReportSerializer(report).data, status=status.HTTP_201_CREATED)


class StudySetViewSet(viewsets.ModelViewSet):
    """Smart Learning Mode: study packs, flashcards, practice questions, and interactive quizzes."""

    serializer_class = StudySetSerializer

    def get_queryset(self):
        ws_ids = get_accessible_workspaces(self.request.user).values_list('id', flat=True)
        qs = StudySet.objects.filter(workspace_id__in=ws_ids).prefetch_related('documents', 'attempts')
        if self.request.query_params.get('workspace_id'):
            qs = qs.filter(workspace_id=self.request.query_params['workspace_id'])
        return qs

    def create(self, request, *args, **kwargs):
        return self._generate(request)

    @action(detail=False, methods=['post'], url_path='generate')
    def generate(self, request):
        return self._generate(request)

    def _generate(self, request):
        workspace, err = _resolve_workspace(request, min_role=WorkspaceMembership.Role.VIEWER)
        if err:
            return err

        doc_ids = request.data.get('document_ids') or []
        docs_qs = get_accessible_documents(request.user, workspace_id=workspace.id).filter(status='READY')
        if doc_ids:
            docs_qs = docs_qs.filter(id__in=doc_ids)
        docs = list(docs_qs[:5])
        if not docs:
            return Response(
                {'error': 'At least one READY document is required to generate a study set.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        service = SmartLearningService()
        study_set = service.generate_study_set(
            workspace=workspace,
            documents=docs,
            title=request.data.get('title', ''),
            user=request.user,
        )
        log_activity(
            action_type='STUDY_SET_CREATED',
            workspace=workspace,
            actor=request.user,
            target_type='study_set',
            target_id=study_set.id,
            target_title=study_set.title,
        )
        return Response(StudySetSerializer(study_set).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='submit-quiz')
    def submit_quiz(self, request, pk=None):
        """Grade a multiple-choice quiz submission and record a QuizAttempt."""
        study_set = self.get_object()
        answers = request.data.get('answers') or {}
        questions = study_set.quiz_questions or []
        if not questions:
            return Response({'error': 'This study set has no quiz questions.'}, status=status.HTTP_400_BAD_REQUEST)

        correct = 0
        details = []
        for idx, q in enumerate(questions):
            qid = str(q.get('id', idx + 1))
            selected = answers.get(qid, answers.get(str(idx)))
            expected = q.get('correct_index', 0)
            is_correct = selected is not None and int(selected) == int(expected)
            if is_correct:
                correct += 1
            details.append(
                {
                    'id': qid,
                    'question': q.get('question'),
                    'selected_index': selected,
                    'correct_index': expected,
                    'is_correct': is_correct,
                    'explanation': q.get('explanation', ''),
                }
            )

        total = len(questions)
        score = round((correct / total) * 100, 1) if total else 0.0
        attempt = QuizAttempt.objects.create(
            study_set=study_set,
            user=request.user,
            score=score,
            total_questions=total,
            correct_answers=correct,
            answers_detail=details,
        )
        return Response(QuizAttemptSerializer(attempt).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['patch'], url_path='flashcards')
    def update_flashcard(self, request, pk=None):
        """Toggle flashcard mastery status."""
        study_set = self.get_object()
        card_id = request.data.get('card_id')
        mastered = bool(request.data.get('mastered', True))
        cards = list(study_set.flashcards or [])
        for c in cards:
            if str(c.get('id')) == str(card_id):
                c['mastered'] = mastered
        study_set.flashcards = cards
        study_set.save(update_fields=['flashcards'])
        return Response(StudySetSerializer(study_set).data)


class KnowledgeAnalyticsView(APIView):
    """Workspace-level Knowledge Analytics: frequent topics, top sources, queries, and gaps."""

    def get(self, request):
        workspace, err = _resolve_workspace(request, min_role=WorkspaceMembership.Role.VIEWER)
        if err:
            return err

        docs_qs = get_accessible_documents(request.user, workspace_id=workspace.id)
        entries_qs = KnowledgeEntry.objects.filter(workspace=workspace)
        relations_qs = KnowledgeRelation.objects.filter(workspace=workspace)
        search_logs = SearchQueryLog.objects.filter(workspace=workspace)
        chat_sessions = ChatSession.objects.filter(workspace=workspace)

        # Top topics from KnowledgeEntry + Tags + Chunk keywords
        topic_counter = Counter()
        for name in entries_qs.values_list('name', flat=True):
            topic_counter[name] += 2
        for tname, cnt in Tag.objects.filter(workspace=workspace).annotate(
            c=Count('documents')
        ).values_list('name', 'c'):
            if cnt > 0:
                topic_counter[tname] += cnt

        if not topic_counter:
            stopwords = {
                'the', 'and', 'for', 'with', 'that', 'this', 'from', 'are', 'was',
                'were', 'have', 'has', 'into', 'about', 'which', 'their', 'they',
            }
            for chunk_txt in DocumentChunk.objects.filter(document__in=docs_qs).values_list(
                'text', flat=True
            )[:100]:
                for tok in tokenize_multilingual(chunk_txt):
                    if len(tok) > 4 and tok not in stopwords:
                        topic_counter[tok] += 1

        frequent_topics = [
            {'topic': k, 'count': v} for k, v in topic_counter.most_common(12)
        ]

        # Most used / cited documents
        top_documents = [
            {
                'id': d.id,
                'title': d.title,
                'file_type': d.file_type,
                'citation_count': d.citation_count,
                'view_count': d.view_count,
                'num_chunks': d.num_chunks,
            }
            for d in docs_qs.order_by('-citation_count', '-view_count')[:10]
        ]

        # Frequent search queries & chat queries
        query_counter = Counter()
        for q in search_logs.values_list('query', flat=True)[:200]:
            query_counter[q.strip()] += 1
        for msg_content in ChatMessage.objects.filter(
            session__in=chat_sessions, role=ChatMessage.Role.USER
        ).values_list('content', flat=True)[:200]:
            query_counter[msg_content.strip()[:120]] += 1

        frequent_queries = [
            {'query': k, 'count': v} for k, v in query_counter.most_common(10)
        ]

        # Related topic pairs
        related_pairs = [
            {
                'source': r.source.name,
                'relation': r.relation_type,
                'target': r.target.name,
            }
            for r in relations_qs.select_related('source', 'target')[:15]
        ]

        # Unanswered / low-evidence questions
        unanswered_questions = []
        for s_log in search_logs.filter(was_unanswered=True)[:15]:
            unanswered_questions.append(
                {
                    'source': 'search',
                    'query': s_log.query,
                    'created_at': s_log.created_at,
                    'reason': 'Zero search results',
                }
            )

        assistant_msgs = ChatMessage.objects.filter(
            session__in=chat_sessions, role=ChatMessage.Role.ASSISTANT
        ).order_by('-created_at')[:150]
        for am in assistant_msgs:
            meta = am.metadata or {}
            if meta.get('has_sufficient_evidence') is False:
                prev_user = (
                    ChatMessage.objects.filter(
                        session=am.session,
                        role=ChatMessage.Role.USER,
                        created_at__lte=am.created_at,
                    )
                    .order_by('-created_at')
                    .first()
                )
                if prev_user:
                    unanswered_questions.append(
                        {
                            'source': 'chat',
                            'query': prev_user.content,
                            'created_at': am.created_at,
                            'reason': 'Insufficient document evidence',
                        }
                    )

        low_feedback = MessageFeedback.objects.filter(
            message__session__in=chat_sessions, is_helpful=False
        ).select_related('message')[:10]
        for fb in low_feedback:
            unanswered_questions.append(
                {
                    'source': 'feedback',
                    'query': fb.message.content[:120],
                    'created_at': fb.created_at,
                    'reason': fb.issue_category or 'Marked unhelpful by user',
                }
            )

        return Response(
            {
                'workspace_id': workspace.id,
                'frequent_topics': frequent_topics,
                'top_documents': top_documents,
                'frequent_queries': frequent_queries,
                'related_topics': related_pairs,
                'unanswered_questions': unanswered_questions[:25],
                'totals': {
                    'documents': docs_qs.count(),
                    'ready_documents': docs_qs.filter(status='READY').count(),
                    'searches': search_logs.count(),
                    'conversations': chat_sessions.count(),
                    'knowledge_entries': entries_qs.count(),
                },
            }
        )
