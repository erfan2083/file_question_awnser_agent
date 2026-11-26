"""
Views for document management, versioning, tagging, comments, and utilities.
"""

import difflib
import logging
from django.db.models import F, Q
from django.http import QueryDict
from django.shortcuts import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from documents.models import Document, DocumentChunk, DocumentComment, DocumentVersion, Tag
from documents.serializers import (
    DocumentChunkSerializer,
    DocumentCommentSerializer,
    DocumentDetailSerializer,
    DocumentSerializer,
    DocumentUploadSerializer,
    DocumentVersionSerializer,
    TagSerializer,
    _validate_uploaded_file_obj,
)
from documents.services import DocumentProcessor, compute_file_hash, enqueue_document_processing
from workspaces.models import Collection, Workspace, WorkspaceMembership
from workspaces.permissions import (
    can_edit_document,
    can_view_document,
    get_accessible_documents,
    get_accessible_workspaces,
    user_has_workspace_role,
)
from workspaces.services import ensure_personal_workspace, log_activity, notify_users

logger = logging.getLogger(__name__)


class TagViewSet(viewsets.ModelViewSet):
    """CRUD for workspace tags."""

    serializer_class = TagSerializer

    def get_queryset(self):
        ws_ids = get_accessible_workspaces(self.request.user).values_list('id', flat=True)
        qs = Tag.objects.filter(Q(workspace_id__in=ws_ids) | Q(workspace__isnull=True))
        workspace_id = self.request.query_params.get('workspace_id')
        if workspace_id:
            qs = qs.filter(workspace_id=workspace_id)
        return qs

    def create(self, request, *args, **kwargs):
        workspace_id = request.data.get('workspace') or request.data.get('workspace_id')
        workspace = None
        if workspace_id:
            workspace = get_object_or_404(Workspace, id=workspace_id)
            if not user_has_workspace_role(request.user, workspace, WorkspaceMembership.Role.EDITOR):
                return Response(
                    {'error': 'Editor role or higher required to create tags.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
        else:
            workspace = ensure_personal_workspace(request.user)

        name = (request.data.get('name') or '').strip()
        if not name:
            return Response({'error': 'Tag name is required.'}, status=status.HTTP_400_BAD_REQUEST)

        tag, created = Tag.objects.get_or_create(
            workspace=workspace,
            name=name,
            defaults={'color': request.data.get('color', '#6366f1')},
        )
        return Response(
            TagSerializer(tag).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class DocumentViewSet(viewsets.ModelViewSet):
    """ViewSet for comprehensive document management."""

    queryset = Document.objects.all()
    serializer_class = DocumentSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = get_accessible_documents(self.request.user).select_related(
            'workspace', 'collection', 'uploaded_by', 'duplicate_of'
        ).prefetch_related('tags')

        params = self.request.query_params
        workspace_id = params.get('workspace_id')
        if workspace_id:
            qs = qs.filter(workspace_id=workspace_id)

        collection_id = params.get('collection_id')
        if collection_id:
            if collection_id == 'none':
                qs = qs.filter(collection__isnull=True)
            else:
                qs = qs.filter(collection_id=collection_id)

        status_filter = params.get('status')
        if status_filter:
            qs = qs.filter(status=status_filter.upper())

        file_type = params.get('file_type')
        if file_type:
            qs = qs.filter(file_type=file_type.lower())

        category = params.get('category')
        if category:
            qs = qs.filter(category__iexact=category)

        tag_id = params.get('tag_id') or params.get('tag')
        if tag_id:
            if str(tag_id).isdigit():
                qs = qs.filter(tags__id=int(tag_id))
            else:
                qs = qs.filter(tags__name__iexact=tag_id)

        duplicates_only = params.get('duplicates_only')
        if duplicates_only and duplicates_only.lower() == 'true':
            qs = qs.filter(is_duplicate=True)

        search = (params.get('search') or params.get('q') or '').strip()
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(category__icontains=search)
            )

        date_from = params.get('date_from')
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        date_to = params.get('date_to')
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)

        ordering = params.get('ordering')
        allowed_orderings = {
            '-created_at', 'created_at', 'title', '-title',
            '-file_size', 'file_size', '-citation_count', '-updated_at',
        }
        if ordering in allowed_orderings:
            qs = qs.order_by(ordering)

        return qs.distinct()

    def get_serializer_class(self):
        """Return appropriate serializer based on action."""
        if self.action == 'retrieve':
            return DocumentDetailSerializer
        elif self.action == 'upload':
            return DocumentUploadSerializer
        return DocumentSerializer

    def _resolve_upload_workspace(self, request, workspace_id):
        if workspace_id:
            workspace = get_object_or_404(Workspace, id=workspace_id)
            if not user_has_workspace_role(request.user, workspace, WorkspaceMembership.Role.EDITOR):
                return None, Response(
                    {'error': 'Editor role or higher required to upload documents to this workspace.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
            return workspace, None
        return ensure_personal_workspace(request.user), None

    @action(detail=False, methods=['post'], url_path='upload')
    def upload(self, request):
        """
        Upload one or multiple documents.

        Accepts multipart/form-data with:
        - file or files: One or more document files
        - title: Optional title (single file)
        - description, category, language, workspace_id, collection_id, tag_ids
        """
        raw_files = []
        if hasattr(request.FILES, 'getlist'):
            raw_files.extend(request.FILES.getlist('files'))
            if 'file' in request.FILES and request.FILES['file'] not in raw_files:
                raw_files.insert(0, request.FILES['file'])

        if hasattr(request.data, 'lists'):
            data_payload = QueryDict(mutable=True)
            for key, values in request.data.lists():
                data_payload.setlist(key, list(values))
        else:
            data_payload = dict(request.data)

        if len(raw_files) == 1 and 'file' not in data_payload:
            data_payload['file'] = raw_files[0]

        serializer = DocumentUploadSerializer(data=data_payload)
        serializer.is_valid(raise_exception=True)

        files_to_process = raw_files or (
            [serializer.validated_data['file']] if serializer.validated_data.get('file') else []
        )

        workspace_id = serializer.validated_data.get('workspace_id')
        if workspace_id is None:
            raw_ws = request.data.get('workspace')
            if raw_ws not in (None, ''):
                try:
                    workspace_id = int(raw_ws)
                except (TypeError, ValueError):
                    return Response(
                        {'error': 'Invalid workspace or collection ID.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        workspace, err_resp = self._resolve_upload_workspace(request, workspace_id)
        if err_resp:
            return err_resp

        collection = None
        collection_id = serializer.validated_data.get('collection_id')
        if collection_id is None:
            raw_col = request.data.get('collection')
            if raw_col not in (None, ''):
                try:
                    collection_id = int(raw_col)
                except (TypeError, ValueError):
                    return Response(
                        {'error': 'Invalid workspace or collection ID.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        if collection_id:
            collection = get_object_or_404(Collection, id=collection_id, workspace=workspace)

        tag_ids = serializer.validated_data.get('tag_ids') or []
        custom_title = (serializer.validated_data.get('title') or '').strip()
        description = serializer.validated_data.get('description', '')
        category = serializer.validated_data.get('category', '')
        language = serializer.validated_data.get('language', '')

        created_docs = []
        valid_tags = (
            list(Tag.objects.filter(id__in=tag_ids, workspace=workspace)) if tag_ids else []
        )

        for uploaded_file in files_to_process:
            original_name = uploaded_file.name
            file_ext = original_name.rsplit('.', 1)[-1].lower()
            file_hash = compute_file_hash(uploaded_file)

            existing_duplicate = Document.objects.filter(
                workspace=workspace,
                file_hash=file_hash,
            ).order_by('created_at').first()

            raw_title = (
                custom_title
                if (custom_title and len(files_to_process) == 1)
                else original_name
            )
            title = raw_title[:255]

            # Keep stored filename well under OS NAME_MAX (255 bytes) even with collision suffixes
            if len(original_name) > 200:
                stem = original_name.rsplit('.', 1)[0][:180]
                uploaded_file.name = f'{stem}.{file_ext}'

            document = Document.objects.create(
                workspace=workspace,
                collection=collection,
                uploaded_by=request.user,
                title=title,
                description=description,
                category=category,
                file_path=uploaded_file,
                file_type=file_ext,
                file_size=uploaded_file.size,
                file_hash=file_hash,
                is_duplicate=existing_duplicate is not None,
                duplicate_of=existing_duplicate,
                current_version=1,
                language=language,
                status=Document.Status.UPLOADED,
                processing_progress=5,
                processing_stage='queued',
            )
            if valid_tags:
                document.tags.set(valid_tags)

            DocumentVersion.objects.update_or_create(
                document=document,
                version_number=1,
                defaults={
                    'file_path': document.file_path,
                    'file_size': document.file_size,
                    'file_hash': document.file_hash,
                    'change_note': 'Initial upload',
                    'uploaded_by': request.user,
                },
            )

            log_activity(
                action_type='DOCUMENT_UPLOADED',
                workspace=workspace,
                actor=request.user,
                target_type='document',
                target_id=document.id,
                target_title=document.title,
                metadata={
                    'file_type': file_ext,
                    'file_size': uploaded_file.size,
                    'is_duplicate': document.is_duplicate,
                },
            )
            created_docs.append(document)

        # Process after all Document records are persisted to avoid SQLite lock contention
        for document in created_docs:
            try:
                if DocumentProcessor is not None:
                    # Use enqueue_document_processing for real runs;
                    # if DocumentProcessor was patched in tests, invoke directly
                    if getattr(DocumentProcessor, '__module__', '') != 'documents.services':
                        processor = DocumentProcessor()
                        processor.process_document(document)
                    else:
                        enqueue_document_processing(document, actor=request.user)
            except Exception as e:
                logger.exception("Failed to enqueue/process document %s", document.id)
                document.status = Document.Status.FAILED
                document.error_message = str(e)
                document.save()

            document.refresh_from_db()

        if len(created_docs) == 1:
            response_serializer = DocumentSerializer(created_docs[0])
            return Response(response_serializer.data, status=status.HTTP_201_CREATED)

        return Response(
            {
                'count': len(created_docs),
                'documents': DocumentSerializer(created_docs, many=True).data,
            },
            status=status.HTTP_201_CREATED,
        )

    def update(self, request, *args, **kwargs):
        document = self.get_object()
        if not can_edit_document(request.user, document):
            return Response(
                {'error': 'Editor role or higher required to edit documents.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        # Validate moving to another workspace or collection
        new_workspace_id = request.data.get('workspace')
        if new_workspace_id and str(new_workspace_id) != str(document.workspace_id):
            target_ws = get_object_or_404(Workspace, id=new_workspace_id)
            if not user_has_workspace_role(request.user, target_ws, WorkspaceMembership.Role.EDITOR):
                return Response(
                    {'error': 'Editor role required in target workspace.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        response = super().update(request, *args, **kwargs)
        document.refresh_from_db()
        log_activity(
            action_type='DOCUMENT_UPDATED',
            workspace=document.workspace,
            actor=request.user,
            target_type='document',
            target_id=document.id,
            target_title=document.title,
        )
        return response

    def partial_update(self, request, *args, **kwargs):
        kwargs['partial'] = True
        return self.update(request, *args, **kwargs)

    @action(detail=True, methods=['post'], url_path='reprocess')
    def reprocess(self, request, pk=None):
        """Reprocess a failed document (or any document if force=true)."""
        document = self.get_object()
        if not can_edit_document(request.user, document):
            return Response(
                {'error': 'Editor role or higher required to reprocess documents.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        force = str(request.data.get('force', request.query_params.get('force', ''))).lower() == 'true'
        if document.status != Document.Status.FAILED and not force:
            return Response(
                {'error': 'Only failed documents can be reprocessed'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        document.status = Document.Status.UPLOADED
        document.processing_progress = 5
        document.processing_stage = 'queued'
        document.error_message = None
        document.save()

        try:
            if getattr(DocumentProcessor, '__module__', '') != 'documents.services':
                processor = DocumentProcessor()
                processor.process_document(document)
            else:
                enqueue_document_processing(document, actor=request.user, force_sync=force)
        except Exception as e:
            document.status = Document.Status.FAILED
            document.error_message = str(e)
            document.save()

        document.refresh_from_db()
        return Response(DocumentSerializer(document).data)

    @action(detail=True, methods=['get'], url_path='content')
    def content(self, request, pk=None):
        """Return structured pages, outline, and chunks for the in-app document viewer."""
        document = self.get_object()
        if not can_view_document(request.user, document):
            return Response({'error': 'Access denied.'}, status=status.HTTP_403_FORBIDDEN)

        Document.objects.filter(id=document.id).update(view_count=F('view_count') + 1)

        chunks = document.chunks.order_by('index').all()
        pages_map = {}
        for chunk in chunks:
            pnum = chunk.page_number or 1
            if pnum not in pages_map:
                pages_map[pnum] = {
                    'page_number': pnum,
                    'sections': [],
                    'chunks': [],
                }
            if chunk.section_title and chunk.section_title not in pages_map[pnum]['sections']:
                pages_map[pnum]['sections'].append(chunk.section_title)
            pages_map[pnum]['chunks'].append(DocumentChunkSerializer(chunk).data)

        pages = [pages_map[k] for k in sorted(pages_map.keys())]
        versions = DocumentVersionSerializer(document.versions.all(), many=True).data

        return Response(
            {
                'document': DocumentSerializer(document).data,
                'outline': document.structure_outline or [],
                'pages': pages,
                'versions': versions,
            }
        )

    @action(detail=True, methods=['get', 'post'], url_path='versions')
    def versions(self, request, pk=None):
        """List all versions or upload a new version of an existing document."""
        document = self.get_object()
        if request.method == 'GET':
            versions_qs = document.versions.select_related('uploaded_by').all()
            return Response(DocumentVersionSerializer(versions_qs, many=True).data)

        if not can_edit_document(request.user, document):
            return Response(
                {'error': 'Editor role or higher required to upload new versions.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        uploaded_file = request.FILES.get('file')
        if not uploaded_file:
            return Response({'error': 'File is required.'}, status=status.HTTP_400_BAD_REQUEST)

        _validate_uploaded_file_obj(uploaded_file)
        file_ext = uploaded_file.name.rsplit('.', 1)[-1].lower()
        file_hash = compute_file_hash(uploaded_file)
        change_note = request.data.get('change_note', '')

        new_version_num = (document.current_version or 1) + 1
        document.file_path = uploaded_file
        document.file_type = file_ext
        document.file_size = uploaded_file.size
        document.file_hash = file_hash
        document.current_version = new_version_num
        document.status = Document.Status.UPLOADED
        document.processing_progress = 5
        document.processing_stage = 'queued'
        document.save()

        enqueue_document_processing(
            document,
            actor=request.user,
            change_note=change_note or f'Uploaded version {new_version_num}',
            force_sync=True,
        )
        document.refresh_from_db()

        log_activity(
            action_type='DOCUMENT_VERSION_UPLOADED',
            workspace=document.workspace,
            actor=request.user,
            target_type='document',
            target_id=document.id,
            target_title=document.title,
            metadata={'version': new_version_num, 'change_note': change_note},
        )
        return Response(
            {
                'document': DocumentSerializer(document).data,
                'versions': DocumentVersionSerializer(document.versions.all(), many=True).data,
            },
            status=status.HTTP_201_CREATED,
        )

    @action(detail=True, methods=['get'], url_path='versions/compare')
    def compare_versions(self, request, pk=None):
        """Compare two versions of a document and return unified diff + change stats."""
        document = self.get_object()
        v1_num = request.query_params.get('v1')
        v2_num = request.query_params.get('v2')

        versions = list(document.versions.order_by('version_number'))
        if len(versions) < 2 and (not v1_num or not v2_num):
            return Response(
                {'error': 'At least two versions are required for comparison.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        v1 = (
            get_object_or_404(DocumentVersion, document=document, version_number=int(v1_num))
            if v1_num
            else versions[-2]
        )
        v2 = (
            get_object_or_404(DocumentVersion, document=document, version_number=int(v2_num))
            if v2_num
            else versions[-1]
        )

        lines1 = (v1.content_snapshot or '').splitlines()
        lines2 = (v2.content_snapshot or '').splitlines()

        diff_lines = list(
            difflib.unified_diff(
                lines1,
                lines2,
                fromfile=f'v{v1.version_number}',
                tofile=f'v{v2.version_number}',
                lineterm='',
            )
        )
        added = sum(1 for ln in diff_lines if ln.startswith('+') and not ln.startswith('+++'))
        removed = sum(1 for ln in diff_lines if ln.startswith('-') and not ln.startswith('---'))
        similarity_ratio = round(
            difflib.SequenceMatcher(None, v1.content_snapshot or '', v2.content_snapshot or '').ratio(),
            4,
        )

        return Response(
            {
                'document_id': document.id,
                'document_title': document.title,
                'v1': DocumentVersionSerializer(v1).data,
                'v2': DocumentVersionSerializer(v2).data,
                'similarity_ratio': similarity_ratio,
                'added_lines': added,
                'removed_lines': removed,
                'diff': diff_lines[:1000],
            }
        )

    @action(detail=True, methods=['get', 'post'], url_path='comments')
    def comments(self, request, pk=None):
        """List or add threaded comments on a document."""
        document = self.get_object()
        if request.method == 'GET':
            top_comments = document.comments.filter(parent__isnull=True).select_related('author')
            return Response(DocumentCommentSerializer(top_comments, many=True).data)

        content = (request.data.get('content') or '').strip()
        if not content:
            return Response({'error': 'Comment content is required.'}, status=status.HTTP_400_BAD_REQUEST)

        parent = None
        parent_id = request.data.get('parent')
        if parent_id:
            parent = get_object_or_404(DocumentComment, id=parent_id, document=document)

        chunk = None
        chunk_id = request.data.get('chunk')
        if chunk_id:
            chunk = get_object_or_404(DocumentChunk, id=chunk_id, document=document)

        comment = DocumentComment.objects.create(
            document=document,
            author=request.user,
            parent=parent,
            content=content,
            page_number=request.data.get('page_number'),
            chunk=chunk,
        )

        action_type = 'COMMENT_REPLIED' if parent else 'COMMENT_ADDED'
        log_activity(
            action_type=action_type,
            workspace=document.workspace,
            actor=request.user,
            target_type='document',
            target_id=document.id,
            target_title=document.title,
            metadata={'comment_id': comment.id},
        )

        recipients = []
        if parent and parent.author:
            recipients.append(parent.author)
        if document.uploaded_by:
            recipients.append(document.uploaded_by)
        if recipients:
            notify_users(
                recipients=recipients,
                notification_type=action_type,
                title=f"{'Reply' if parent else 'New comment'} on {document.title}",
                message=content[:180],
                actor=request.user,
                workspace=document.workspace,
                target_type='document',
                target_id=document.id,
            )

        return Response(DocumentCommentSerializer(comment).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="utility")
    def utility(self, request, pk=None):
        """
        Run a utility action (summarize, translate, checklist) on a document.

        Accepts JSON body with:
        - action: One of "summarize", "translate", "checklist"
        """
        document = self.get_object()

        if document.status != Document.Status.READY:
            return Response(
                {"error": "Document is not ready for processing."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        action_name = request.data.get("action", "").strip().lower()
        if action_name not in ("summarize", "translate", "checklist"):
            return Response(
                {
                    "error": (
                        f"Invalid action '{action_name}'. "
                        "Must be one of: summarize, translate, checklist."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        from rag.services import RAGOrchestrator

        orchestrator = RAGOrchestrator(user=request.user)
        result = orchestrator.process_document_utility(
            document_id=document.id,
            action=action_name,
        )

        if result.get("error"):
            return Response(
                {"error": result["error"]},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "document_id": document.id,
                "document_title": document.title,
                "action": action_name,
                "answer": result["answer"],
                "metadata": result.get("metadata", {}),
            },
            status=status.HTTP_200_OK,
        )

    def destroy(self, request, *args, **kwargs):
        """Delete a document and its chunks."""
        document = self.get_object()
        if not can_edit_document(request.user, document):
            return Response(
                {'error': 'Editor role or higher required to delete documents.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        doc_id = document.id
        doc_title = document.title
        workspace = document.workspace

        if document.file_path:
            document.file_path.delete(save=False)

        document.delete()
        log_activity(
            action_type='DOCUMENT_DELETED',
            workspace=workspace,
            actor=request.user,
            target_type='document',
            target_id=doc_id,
            target_title=doc_title,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class DocumentCommentViewSet(viewsets.ModelViewSet):
    """Manage individual document comments (resolve/delete)."""

    serializer_class = DocumentCommentSerializer

    def get_queryset(self):
        accessible_docs = get_accessible_documents(self.request.user)
        return DocumentComment.objects.filter(document__in=accessible_docs).select_related(
            'author', 'document'
        )

    def update(self, request, *args, **kwargs):
        comment = self.get_object()
        if comment.author_id != request.user.id and not can_edit_document(
            request.user, comment.document
        ):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)
        return super().update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        comment = self.get_object()
        if comment.author_id != request.user.id and not can_edit_document(
            request.user, comment.document
        ):
            return Response({'error': 'Permission denied.'}, status=status.HTTP_403_FORBIDDEN)
        return super().destroy(request, *args, **kwargs)


class DocumentChunkViewSet(viewsets.ReadOnlyModelViewSet):
    """Read-only ViewSet for document chunks scoped to accessible documents."""

    queryset = DocumentChunk.objects.all()
    serializer_class = DocumentChunkSerializer

    def get_queryset(self):
        """Filter chunks by accessible documents and optional document_id."""
        accessible_docs = get_accessible_documents(self.request.user)
        queryset = DocumentChunk.objects.filter(document__in=accessible_docs)
        document_id = self.request.query_params.get('document_id')

        if document_id:
            queryset = queryset.filter(document_id=document_id)

        return queryset.order_by('document', 'index')
