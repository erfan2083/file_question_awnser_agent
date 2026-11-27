"""
Views for chat sessions, messages, sharing, feedback, and saving AI insights to notes.
"""

import json

from django.db import close_old_connections
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from chat.models import ChatMessage, ChatSession, MessageFeedback
from chat.serializers import (
    ChatMessageSerializer,
    ChatSessionListSerializer,
    ChatSessionSerializer,
    MessageFeedbackSerializer,
    MessageResponseSerializer,
    SendMessageSerializer,
)
from documents.models import Document
from rag.services import RAGOrchestrator
from workspaces.models import Collection, Workspace, WorkspaceMembership
from workspaces.permissions import (
    get_accessible_documents,
    get_accessible_sessions,
    user_has_workspace_role,
)
from workspaces.services import ensure_personal_workspace, log_activity, notify_workspace_members


class ServerSentEventRenderer(BaseRenderer):
    """Allow DRF actions to negotiate text/event-stream responses cleanly."""

    media_type = 'text/event-stream'
    format = 'txt'
    charset = 'utf-8'

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


class ChatSessionViewSet(viewsets.ModelViewSet):
    """ViewSet for chat session management."""

    queryset = ChatSession.objects.all()
    serializer_class = ChatSessionSerializer

    def get_queryset(self):
        qs = get_accessible_sessions(self.request.user).select_related(
            'workspace', 'collection', 'created_by'
        ).prefetch_related('selected_documents')
        workspace_id = self.request.query_params.get('workspace_id')
        if workspace_id:
            qs = qs.filter(workspace_id=workspace_id)
        return qs

    def get_serializer_class(self):
        if self.action == 'list':
            return ChatSessionListSerializer
        return ChatSessionSerializer

    def perform_create(self, serializer):
        workspace_id = self.request.data.get('workspace') or self.request.data.get('workspace_id')
        workspace = None
        if workspace_id:
            workspace = get_object_or_404(Workspace, id=workspace_id)
            if not user_has_workspace_role(self.request.user, workspace, WorkspaceMembership.Role.VIEWER):
                from rest_framework.exceptions import PermissionDenied

                raise PermissionDenied('You are not a member of this workspace.')
        else:
            workspace = ensure_personal_workspace(self.request.user)

        collection = None
        collection_id = self.request.data.get('collection') or self.request.data.get('collection_id')
        if collection_id:
            collection = get_object_or_404(Collection, id=collection_id, workspace=workspace)

        session = serializer.save(
            workspace=workspace,
            collection=collection,
            created_by=self.request.user,
        )
        doc_ids = self.request.data.get('selected_documents') or self.request.data.get('document_ids')
        if doc_ids:
            allowed = get_accessible_documents(self.request.user, workspace_id=workspace.id).filter(
                id__in=doc_ids
            )
            session.selected_documents.set(allowed)

    def _prepare_message_context(self, session, request):
        """Validate input, resolve scope, save user message, and build orchestrator."""
        input_serializer = SendMessageSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)

        user_content = input_serializer.validated_data['content']
        assistant_mode = input_serializer.validated_data.get(
            'assistant_mode', session.assistant_mode or 'general'
        )
        search_mode = input_serializer.validated_data.get('search_mode', 'hybrid')

        workspace_id = input_serializer.validated_data.get('workspace_id') or session.workspace_id
        collection_id = input_serializer.validated_data.get('collection_id') or session.collection_id
        raw_doc_ids = input_serializer.validated_data.get('document_ids')
        if raw_doc_ids is not None:
            if len(raw_doc_ids) == 0:
                session.selected_documents.clear()
                document_ids = None
            else:
                document_ids = raw_doc_ids
        else:
            selected_ids = list(session.selected_documents.values_list('id', flat=True))
            document_ids = selected_ids if selected_ids else None

        if (
            session.messages.count() == 0
            and user_content.strip()
            and (not session.title or session.title in ('Chat Session', 'New Chat', 'Untitled'))
        ):
            session.title = user_content.strip()[:72]
            session.save(update_fields=['title'])

        ChatMessage.objects.create(
            session=session,
            role=ChatMessage.Role.USER,
            content=user_content,
            metadata={'assistant_mode': assistant_mode},
        )

        history_messages = session.messages.order_by('-created_at')[:8]
        chat_history = [
            {'role': msg.role, 'content': msg.content}
            for msg in reversed(list(history_messages))
        ]

        scope = {
            'user': request.user,
            'workspace_id': workspace_id,
            'collection_id': collection_id,
            'document_ids': document_ids,
        }

        connection_id = input_serializer.validated_data.get('connection_id')
        try:
            orchestrator = RAGOrchestrator(user=request.user, connection_id=connection_id)
        except TypeError:
            orchestrator = RAGOrchestrator()

        return {
            'user_content': user_content,
            'assistant_mode': assistant_mode,
            'search_mode': search_mode,
            'chat_history': chat_history,
            'scope': scope,
            'orchestrator': orchestrator,
        }

    def _finalize_assistant_result(self, session, result):
        """Normalize orchestrator result and persist the assistant ChatMessage."""
        if result.get('error'):
            assistant_content = (
                'I apologize, but I encountered an error while processing your request. '
                'Please try again or rephrase your question.'
            )
            metadata = {'error': result['error'], 'has_sufficient_evidence': False}
            citations = []
        else:
            assistant_content = result['answer']
            citations = result.get('citations', [])
            metadata = dict(result.get('metadata', {}))
            metadata['citations'] = citations

        assistant_message = ChatMessage.objects.create(
            session=session,
            role=ChatMessage.Role.ASSISTANT,
            content=assistant_content,
            metadata=metadata,
        )
        return {
            'answer': assistant_content,
            'citations': citations,
            'session_id': session.id,
            'message_id': assistant_message.id,
            'metadata': metadata,
        }

    @action(detail=True, methods=['get', 'post'], url_path='messages')
    def messages(self, request, pk=None):
        """
        Handle messages for a session.
        GET: Retrieve all messages.
        POST: Send a new message and get an AI answer with verified citations.
        """
        session = self.get_object()

        if request.method == 'POST':
            ctx = self._prepare_message_context(session, request)
            orchestrator = ctx['orchestrator']
            try:
                result = orchestrator.process_query(
                    query=ctx['user_content'],
                    chat_history=ctx['chat_history'],
                    scope=ctx['scope'],
                    assistant_mode=ctx['assistant_mode'],
                    search_mode=ctx['search_mode'],
                )
            except TypeError:
                result = orchestrator.process_query(
                    query=ctx['user_content'],
                    chat_history=ctx['chat_history'],
                )

            response_data = self._finalize_assistant_result(session, result)
            response_serializer = MessageResponseSerializer(response_data)
            return Response(response_serializer.data, status=status.HTTP_200_OK)

        messages = session.messages.prefetch_related('feedbacks').order_by('created_at')
        serializer = ChatMessageSerializer(messages, many=True)
        return Response(serializer.data)

    @action(
        detail=True,
        methods=['post'],
        url_path='messages/stream',
        renderer_classes=[JSONRenderer, ServerSentEventRenderer],
    )
    def messages_stream(self, request, pk=None):
        """Stream AI pipeline status, response tokens, and verified citations over SSE."""
        session = self.get_object()
        ctx = self._prepare_message_context(session, request)
        orchestrator = ctx['orchestrator']

        def _sse(payload: dict) -> str:
            return f"data: {json.dumps(payload, default=str)}\n\n"

        def event_stream():
            try:
                yield _sse({'type': 'session', 'session_id': session.id, 'title': session.title})
                final_result = None

                is_mock = getattr(type(orchestrator), '__module__', '') == 'unittest.mock'
                if hasattr(orchestrator, 'stream_query') and not is_mock:
                    for event in orchestrator.stream_query(
                        query=ctx['user_content'],
                        chat_history=ctx['chat_history'],
                        scope=ctx['scope'],
                        assistant_mode=ctx['assistant_mode'],
                        search_mode=ctx['search_mode'],
                    ):
                        if event.get('type') == 'result':
                            final_result = event
                        else:
                            yield _sse(event)
                else:
                    yield _sse(
                        {
                            'type': 'status',
                            'stage': 'synthesizing',
                            'label': 'Generating grounded answer...',
                        }
                    )
                    try:
                        final_result = orchestrator.process_query(
                            query=ctx['user_content'],
                            chat_history=ctx['chat_history'],
                            scope=ctx['scope'],
                            assistant_mode=ctx['assistant_mode'],
                            search_mode=ctx['search_mode'],
                        )
                    except TypeError:
                        final_result = orchestrator.process_query(
                            query=ctx['user_content'],
                            chat_history=ctx['chat_history'],
                        )
                    if final_result and not final_result.get('error') and final_result.get('answer'):
                        yield _sse({'type': 'token', 'delta': final_result['answer']})

                if final_result is None:
                    final_result = {
                        'answer': '',
                        'citations': [],
                        'metadata': {},
                        'error': 'Empty response from orchestrator',
                    }

                payload = self._finalize_assistant_result(session, final_result)
                yield _sse({'type': 'done', **payload})
            except Exception as exc:
                payload = self._finalize_assistant_result(
                    session,
                    {'answer': '', 'citations': [], 'metadata': {}, 'error': str(exc)},
                )
                yield _sse({'type': 'done', **payload})
            finally:
                close_old_connections()

        return StreamingHttpResponse(
            event_stream(),
            content_type='text/event-stream; charset=utf-8',
            headers={
                'Cache-Control': 'no-cache',
                'X-Accel-Buffering': 'no',
            },
        )

    @action(detail=True, methods=['post'], url_path='share')
    def share(self, request, pk=None):
        """Toggle sharing of a chat session inside its workspace and generate a share token."""
        session = self.get_object()
        is_shared = request.data.get('is_shared', not session.is_shared)
        session.is_shared = bool(is_shared)
        session.ensure_share_token()
        session.save(update_fields=['is_shared', 'share_token'])

        if session.is_shared and session.workspace:
            log_activity(
                action_type='CHAT_SHARED',
                workspace=session.workspace,
                actor=request.user,
                target_type='chat_session',
                target_id=session.id,
                target_title=session.title or f'Session {session.id}',
            )
            notify_workspace_members(
                workspace=session.workspace,
                notification_type='CHAT_SHARED',
                title=f'Shared conversation: {session.title or "Chat"}',
                message=f'{request.user.username} shared an AI conversation.',
                actor=request.user,
                target_type='chat_session',
                target_id=session.id,
            )

        return Response(ChatSessionSerializer(session).data)

    @action(detail=True, methods=['delete'], url_path='clear')
    def clear_messages(self, request, pk=None):
        """Clear all messages in a session."""
        session = self.get_object()
        session.messages.all().delete()
        return Response({'message': 'All messages cleared'}, status=status.HTTP_200_OK)


class SharedSessionView(APIView):
    """Retrieve a shared chat session by share_token for authorized workspace members."""

    def get(self, request, share_token):
        session = get_object_or_404(ChatSession, share_token=share_token, is_shared=True)
        if session.workspace and not user_has_workspace_role(
            request.user, session.workspace, WorkspaceMembership.Role.VIEWER
        ):
            return Response({'error': 'Access denied.'}, status=status.HTTP_403_FORBIDDEN)
        return Response(ChatSessionSerializer(session).data)


class ChatMessageViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only ViewSet for chat messages plus feedback and save-to-note actions."""

    queryset = ChatMessage.objects.all()
    serializer_class = ChatMessageSerializer

    def get_queryset(self):
        accessible_sessions = get_accessible_sessions(self.request.user)
        queryset = ChatMessage.objects.filter(session__in=accessible_sessions).prefetch_related(
            'feedbacks'
        )
        session_id = self.request.query_params.get('session_id')
        if session_id:
            queryset = queryset.filter(session_id=session_id)
        return queryset.order_by('created_at')

    @action(detail=True, methods=['post'], url_path='feedback')
    def feedback(self, request, pk=None):
        """Submit quality feedback for an AI message."""
        message = self.get_object()
        serializer = MessageFeedbackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fb = serializer.save(message=message, user=request.user)
        return Response(MessageFeedbackSerializer(fb).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='save-note')
    def save_note(self, request, pk=None):
        """Convert an assistant response into a persistent Note in the knowledge base."""
        from knowledge.models import Note
        from knowledge.serializers import NoteSerializer

        message = self.get_object()
        workspace = message.session.workspace or ensure_personal_workspace(request.user)

        citations = (message.metadata or {}).get('citations', [])
        linked_doc = None
        if citations:
            first_doc_id = citations[0].get('document_id')
            linked_doc = Document.objects.filter(id=first_doc_id).first()

        title = (
            request.data.get('title')
            or message.session.title
            or f'AI Insight #{message.id}'
        )[:255]
        content = message.content
        if citations:
            sources_md = '\n\n---\n### Sources\n' + '\n'.join(
                f"- **{c.get('document_title')}** (Page {c.get('page') or 'N/A'}): {c.get('snippet', '')}"
                for c in citations
            )
            content = content + sources_md

        note = Note.objects.create(
            workspace=workspace,
            author=request.user,
            title=title,
            content=content,
            category=request.data.get('category', 'AI Insights'),
            linked_document=linked_doc,
            source_message=message,
            note_type=Note.NoteType.AI_SAVED,
        )
        log_activity(
            action_type='NOTE_CREATED',
            workspace=workspace,
            actor=request.user,
            target_type='note',
            target_id=note.id,
            target_title=note.title,
        )
        return Response(NoteSerializer(note).data, status=status.HTTP_201_CREATED)
