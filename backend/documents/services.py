"""
Service for intelligent document processing:
- Structure-aware & page-aware text extraction (PDF, DOCX, PPTX, TXT, MD, Images)
- Scanned PDF / Image OCR via Gemini multimodal (with optional Google Vision fallback)
- Semantic-boundary chunking with page numbers & section titles
- Prompt-injection flagging
- Embedding generation & DocumentVersion creation
- Background execution pool for non-blocking uploads
"""

import hashlib
import io
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import PyPDF2
import google.generativeai as genai
import pdfplumber
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone
from docx import Document as DocxDocument
from langchain.text_splitter import RecursiveCharacterTextSplitter
from PIL import Image
from pptx import Presentation

from documents.models import Document, DocumentChunk, DocumentVersion
from rag.security import detect_prompt_injection

_PROCESSING_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix='doc-processor')


@dataclass
class ExtractedSection:
    """Structured extracted section preserving page & heading location."""

    text: str
    page_number: Optional[int] = None
    section_title: str = ''
    block_type: str = 'paragraph'


def compute_file_hash(uploaded_file) -> str:
    """Compute SHA-256 hash of a Django UploadedFile or file-like object."""
    hasher = hashlib.sha256()
    if hasattr(uploaded_file, 'chunks'):
        for chunk in uploaded_file.chunks():
            hasher.update(chunk)
        if hasattr(uploaded_file, 'seek'):
            uploaded_file.seek(0)
    else:
        pos = uploaded_file.tell() if hasattr(uploaded_file, 'tell') else None
        if hasattr(uploaded_file, 'seek'):
            uploaded_file.seek(0)
        while True:
            buf = uploaded_file.read(8192)
            if not buf:
                break
            hasher.update(buf)
        if pos is not None and hasattr(uploaded_file, 'seek'):
            uploaded_file.seek(pos)
    return hasher.hexdigest()


class DocumentProcessor:
    """Handles document text extraction, structure detection, chunking, and embedding."""

    def __init__(self, user=None, connection_id: Optional[int] = None):
        """Initialize the document processor with user's AI connection or system fallback."""
        self.user = user
        self.connection_id = connection_id
        self.embedding_connection = None
        self.vision_connection = None

        if user is not None and getattr(user, 'is_authenticated', False):
            from rag.providers import PROVIDER_MAP, resolve_user_ai_connections

            chat_conn, emb_conn = resolve_user_ai_connections(user, connection_id=connection_id)
            self.embedding_connection = emb_conn
            if chat_conn and (
                chat_conn.vision_model
                or PROVIDER_MAP.get(chat_conn.provider, {}).get('supports_vision', False)
            ):
                self.vision_connection = chat_conn

        if (
            self.embedding_connection is None
            and getattr(settings, 'ALLOW_SYSTEM_AI_FALLBACK', True)
            and getattr(settings, 'GOOGLE_API_KEY', '')
        ):
            genai.configure(api_key=settings.GOOGLE_API_KEY, transport='rest')
        elif user is None and getattr(settings, 'GOOGLE_API_KEY', ''):
            genai.configure(api_key=settings.GOOGLE_API_KEY, transport='rest')

        self.chunk_size = getattr(settings, 'CHUNK_SIZE', 800)
        self.chunk_overlap = getattr(settings, 'CHUNK_OVERLAP', 200)
        self.embedding_model = getattr(
            settings, 'GEMINI_EMBEDDING_MODEL', 'models/gemini-embedding-001'
        )
        self.vision_model = getattr(settings, 'GEMINI_MODEL', 'gemini-3.5-flash-lite')

        # Initialize text splitter
        self.text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            length_function=len,
            separators=['\n\n', '\n', '. ', '۔ ', ' ', ''],
        )

    def process_document(self, document: Document, actor=None, change_note: str = '') -> bool:
        """
        Process a document: extract structured text, chunk with location metadata,
        generate embeddings, flag prompt injection, and save version snapshot.
        """
        from workspaces.services import log_activity, notify_users, notify_workspace_members

        try:
            document.status = Document.Status.PROCESSING
            document.processing_progress = 10
            document.processing_stage = 'extracting'
            document.error_message = None
            document.save(
                update_fields=['status', 'processing_progress', 'processing_stage', 'error_message']
            )

            sections, num_pages, outline, doc_meta = self._extract_structured(document)
            full_text = '\n\n'.join(s.text for s in sections if s.text and s.text.strip())

            if not full_text or not full_text.strip():
                document.status = Document.Status.FAILED
                document.processing_progress = 0
                document.processing_stage = 'failed'
                document.error_message = 'No text extracted from document'
                document.save()
                self._emit_failure_events(document, actor)
                return False

            document.processing_progress = 45
            document.processing_stage = 'chunking'
            document.save(update_fields=['processing_progress', 'processing_stage'])

            chunk_specs = self._chunk_sections(sections)

            # Persist version snapshot as soon as text extraction succeeds so v1/diff work even if embedding fails
            version_num = document.current_version or 1
            DocumentVersion.objects.update_or_create(
                document=document,
                version_number=version_num,
                defaults={
                    'file_path': document.file_path,
                    'file_size': document.file_size,
                    'file_hash': document.file_hash,
                    'change_note': change_note or (
                        'Initial upload' if version_num == 1 else f'Version {version_num}'
                    ),
                    'content_snapshot': full_text[:250000],
                    'num_pages': num_pages,
                    'num_chunks': len(chunk_specs),
                    'uploaded_by': actor or document.uploaded_by,
                },
            )

            document.processing_progress = 70
            document.processing_stage = 'embedding'
            document.save(update_fields=['processing_progress', 'processing_stage'])

            injection_chunks = self._save_structured_chunks(document, chunk_specs)

            if injection_chunks > 0:
                doc_meta['injection_warning'] = True
                doc_meta['flagged_chunks_count'] = injection_chunks

            # Update document record
            document.status = Document.Status.READY
            document.num_chunks = len(chunk_specs)
            document.num_pages = num_pages
            document.structure_outline = outline
            document.doc_metadata = doc_meta
            document.processing_progress = 100
            document.processing_stage = 'completed'
            document.processed_at = timezone.now()
            document.error_message = None
            document.save()

            log_activity(
                action_type='DOCUMENT_PROCESSED',
                workspace=document.workspace,
                actor=actor or document.uploaded_by,
                target_type='document',
                target_id=document.id,
                target_title=document.title,
                metadata={'num_chunks': len(chunk_specs), 'num_pages': num_pages},
            )
            if document.uploaded_by:
                notify_users(
                    recipients=[document.uploaded_by],
                    notification_type='DOCUMENT_READY',
                    title=f'Document ready: {document.title}',
                    message=f'Processed {len(chunk_specs)} chunks across {num_pages} page(s).',
                    workspace=document.workspace,
                    target_type='document',
                    target_id=document.id,
                    exclude_actor=False,
                )
            if document.workspace:
                notify_workspace_members(
                    workspace=document.workspace,
                    notification_type='DOCUMENT_ADDED',
                    title=f'New document in {document.workspace.name}',
                    message=f'{document.title} is ready for search and AI Q&A.',
                    actor=actor or document.uploaded_by,
                    target_type='document',
                    target_id=document.id,
                )

            return True

        except Exception as e:
            document.status = Document.Status.FAILED
            document.processing_progress = 0
            document.processing_stage = 'failed'
            document.error_message = str(e)
            document.save()
            self._emit_failure_events(document, actor)
            return False

    def _emit_failure_events(self, document: Document, actor=None) -> None:
        from workspaces.services import log_activity, notify_users

        log_activity(
            action_type='DOCUMENT_FAILED',
            workspace=document.workspace,
            actor=actor or document.uploaded_by,
            target_type='document',
            target_id=document.id,
            target_title=document.title,
            metadata={'error': document.error_message},
        )
        if document.uploaded_by:
            notify_users(
                recipients=[document.uploaded_by],
                notification_type='DOCUMENT_FAILED',
                title=f'Processing failed: {document.title}',
                message=document.error_message or 'Document processing failed.',
                workspace=document.workspace,
                target_type='document',
                target_id=document.id,
                exclude_actor=False,
            )

    def _extract_structured(
        self, document: Document
    ) -> Tuple[List[ExtractedSection], int, List[Dict[str, Any]], Dict[str, Any]]:
        """Extract structured sections, page count, outline, and metadata."""
        file_path = document.file_path.path
        file_type = document.file_type.lower()

        if file_type == 'pdf':
            return self._extract_structured_pdf(file_path)
        if file_type == 'docx':
            return self._extract_structured_docx(file_path)
        if file_type == 'pptx':
            return self._extract_structured_pptx(file_path)
        if file_type == 'md':
            return self._extract_structured_markdown(file_path)
        if file_type == 'txt':
            return self._extract_structured_txt(file_path)
        if file_type in ['jpg', 'jpeg', 'png']:
            text, num_pages = self._extract_from_image(file_path)
            return (
                [ExtractedSection(text=text, page_number=1, section_title='OCR Image', block_type='ocr')],
                num_pages,
                [{'title': 'OCR Image Content', 'level': 1, 'page': 1}],
                {'ocr_used': True},
            )
        raise ValueError(f"Unsupported file type: {file_type}")

    def _detect_line_heading(self, text: str) -> str:
        """Heuristically detect the first heading-like line in a page/block."""
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if len(stripped) <= 90 and (
                re.match(r'^(\d+(\.\d+)*\.?\s+|[IVX]+\.\s+|Chapter\s+\d+|فصل\s+)', stripped, re.I)
                or (stripped.istitle() and len(stripped.split()) <= 10)
                or (stripped.isupper() and len(stripped) >= 4)
            ):
                return stripped
            break
        return ''

    def _extract_structured_pdf(
        self, file_path: str
    ) -> Tuple[List[ExtractedSection], int, List[Dict[str, Any]], Dict[str, Any]]:
        """Extract PDF preserving page numbers, headings, and OCR fallback for scanned pages."""
        sections: List[ExtractedSection] = []
        outline: List[Dict[str, Any]] = []
        ocr_pages: List[int] = []
        num_pages = 0

        try:
            with pdfplumber.open(file_path) as pdf:
                num_pages = len(pdf.pages)
                for page_idx, page in enumerate(pdf.pages, start=1):
                    page_text = (page.extract_text() or '').strip()

                    # Extract tables if present
                    tables_text = []
                    try:
                        for table in page.extract_tables() or []:
                            rows = [
                                ' | '.join((cell or '').strip() for cell in row)
                                for row in table
                                if any(cell for cell in row)
                            ]
                            if rows:
                                tables_text.append('\n'.join(rows))
                    except Exception:
                        pass

                    if len(page_text) < 20 and (
                        self.vision_connection is not None
                        or (
                            getattr(settings, 'ALLOW_SYSTEM_AI_FALLBACK', True)
                            and getattr(settings, 'GOOGLE_API_KEY', '')
                        )
                    ):
                        # Attempt OCR on scanned PDF page
                        try:
                            pil_img = page.to_image(resolution=150).original
                            ocr_text = self._ocr_pil_image(pil_img)
                            if ocr_text and len(ocr_text.strip()) > len(page_text):
                                page_text = ocr_text.strip()
                                ocr_pages.append(page_idx)
                        except Exception:
                            pass

                    if page_text:
                        heading = self._detect_line_heading(page_text) or f'Page {page_idx}'
                        sections.append(
                            ExtractedSection(
                                text=page_text,
                                page_number=page_idx,
                                section_title=heading,
                                block_type='page',
                            )
                        )
                        outline.append({'title': heading, 'level': 1, 'page': page_idx})

                    for tbl in tables_text:
                        sections.append(
                            ExtractedSection(
                                text=tbl,
                                page_number=page_idx,
                                section_title=f'Table (Page {page_idx})',
                                block_type='table',
                            )
                        )
        except Exception:
            try:
                with open(file_path, 'rb') as file:
                    pdf_reader = PyPDF2.PdfReader(file)
                    num_pages = len(pdf_reader.pages)
                    for page_idx, page in enumerate(pdf_reader.pages, start=1):
                        page_text = (page.extract_text() or '').strip()
                        if page_text:
                            heading = self._detect_line_heading(page_text) or f'Page {page_idx}'
                            sections.append(
                                ExtractedSection(
                                    text=page_text,
                                    page_number=page_idx,
                                    section_title=heading,
                                    block_type='page',
                                )
                            )
                            outline.append({'title': heading, 'level': 1, 'page': page_idx})
            except Exception as fallback_error:
                raise Exception(f"Failed to extract PDF text: {fallback_error}")

        return sections, num_pages, outline, {'ocr_pages': ocr_pages}

    def _extract_structured_docx(
        self, file_path: str
    ) -> Tuple[List[ExtractedSection], int, List[Dict[str, Any]], Dict[str, Any]]:
        """Extract DOCX preserving Heading hierarchy, tables, and page estimates."""
        doc = DocxDocument(file_path)
        sections: List[ExtractedSection] = []
        outline: List[Dict[str, Any]] = []

        current_heading = 'Introduction'
        buffer: List[str] = []
        char_counter = 0

        def flush_buffer(block_type='paragraph'):
            nonlocal buffer
            if buffer:
                text = '\n\n'.join(buffer).strip()
                if text:
                    page_est = max(1, (char_counter // 2800) + 1)
                    sections.append(
                        ExtractedSection(
                            text=text,
                            page_number=page_est,
                            section_title=current_heading,
                            block_type=block_type,
                        )
                    )
                buffer = []

        for paragraph in doc.paragraphs:
            text = paragraph.text.strip()
            if not text:
                continue
            style_name = getattr(paragraph.style, 'name', '') or ''
            if style_name.startswith('Heading'):
                flush_buffer()
                current_heading = text[:255]
                level = 1
                try:
                    level = int(style_name.replace('Heading', '').strip() or 1)
                except ValueError:
                    level = 1
                page_est = max(1, (char_counter // 2800) + 1)
                outline.append({'title': current_heading, 'level': level, 'page': page_est})
            buffer.append(text)
            char_counter += len(text)

        flush_buffer()

        for tbl_idx, table in enumerate(doc.tables, start=1):
            rows = []
            for row in table.rows:
                row_text = [cell.text.strip() for cell in row.cells]
                rows.append(' | '.join(row_text))
            table_text = '\n'.join(rows).strip()
            if table_text:
                sections.append(
                    ExtractedSection(
                        text=table_text,
                        page_number=max(1, (char_counter // 2800) + 1),
                        section_title=f'Table {tbl_idx}',
                        block_type='table',
                    )
                )

        num_pages = max(len(doc.sections), max(1, (char_counter // 2800) + 1))
        return sections, num_pages, outline, {'num_tables': len(doc.tables)}

    def _extract_structured_pptx(
        self, file_path: str
    ) -> Tuple[List[ExtractedSection], int, List[Dict[str, Any]], Dict[str, Any]]:
        """Extract PPTX presentation slide-by-slide with titles, body text, tables, and notes."""
        prs = Presentation(file_path)
        sections: List[ExtractedSection] = []
        outline: List[Dict[str, Any]] = []
        num_slides = len(prs.slides)

        for slide_idx, slide in enumerate(prs.slides, start=1):
            slide_title = ''
            if slide.shapes.title and slide.shapes.title.text:
                slide_title = slide.shapes.title.text.strip()[:255]
            if not slide_title:
                slide_title = f'Slide {slide_idx}'

            parts: List[str] = [f"Slide {slide_idx}: {slide_title}"]
            for shape in slide.shapes:
                if shape.has_text_frame:
                    txt = '\n'.join(p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip())
                    if txt and txt != slide_title:
                        parts.append(txt)
                if shape.has_table:
                    table_rows = []
                    for row in shape.table.rows:
                        table_rows.append(' | '.join(cell.text.strip() for cell in row.cells))
                    if table_rows:
                        parts.append('\n'.join(table_rows))

            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    parts.append(f"Speaker Notes: {notes}")

            slide_text = '\n\n'.join(parts).strip()
            if slide_text:
                sections.append(
                    ExtractedSection(
                        text=slide_text,
                        page_number=slide_idx,
                        section_title=slide_title,
                        block_type='slide',
                    )
                )
                outline.append({'title': slide_title, 'level': 1, 'page': slide_idx})

        return sections, max(1, num_slides), outline, {'num_slides': num_slides}

    def _extract_structured_markdown(
        self, file_path: str
    ) -> Tuple[List[ExtractedSection], int, List[Dict[str, Any]], Dict[str, Any]]:
        """Extract Markdown preserving #..#### headings and code/table blocks."""
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
            raw = file.read()

        sections: List[ExtractedSection] = []
        outline: List[Dict[str, Any]] = []
        current_heading = 'Overview'
        buffer: List[str] = []
        char_counter = 0

        def flush():
            nonlocal buffer
            text = '\n'.join(buffer).strip()
            if text:
                page_est = max(1, (char_counter // 3000) + 1)
                sections.append(
                    ExtractedSection(
                        text=text,
                        page_number=page_est,
                        section_title=current_heading,
                        block_type='section',
                    )
                )
            buffer = []

        for line in raw.splitlines():
            heading_match = re.match(r'^(#{1,4})\s+(.+)$', line.strip())
            if heading_match:
                flush()
                level = len(heading_match.group(1))
                current_heading = heading_match.group(2).strip()[:255]
                page_est = max(1, (char_counter // 3000) + 1)
                outline.append({'title': current_heading, 'level': level, 'page': page_est})
            buffer.append(line)
            char_counter += len(line) + 1

        flush()
        num_pages = max(1, (len(raw) // 3000) + (1 if len(raw) % 3000 else 0))
        return sections, num_pages, outline, {'format': 'markdown'}

    def _extract_structured_txt(
        self, file_path: str
    ) -> Tuple[List[ExtractedSection], int, List[Dict[str, Any]], Dict[str, Any]]:
        """Extract TXT with paragraph grouping and page estimates."""
        text, num_pages = self._extract_from_txt(file_path)
        sections: List[ExtractedSection] = []
        outline: List[Dict[str, Any]] = []

        if not text.strip():
            return [], num_pages, [], {}

        # Split into ~3000 char virtual pages to preserve page references
        page_size = 3000
        for idx in range(0, len(text), page_size):
            page_num = (idx // page_size) + 1
            chunk_text = text[idx:idx + page_size].strip()
            if chunk_text:
                heading = self._detect_line_heading(chunk_text) or f'Section {page_num}'
                sections.append(
                    ExtractedSection(
                        text=chunk_text,
                        page_number=page_num,
                        section_title=heading,
                        block_type='paragraph',
                    )
                )
                outline.append({'title': heading, 'level': 1, 'page': page_num})

        return sections, max(1, len(sections)), outline, {}

    def _extract_text(self, document: Document) -> Tuple[str, int]:
        """Backward-compatible wrapper returning plain text and page count."""
        sections, num_pages, _, _ = self._extract_structured(document)
        return '\n\n'.join(s.text for s in sections if s.text), num_pages

    def _extract_from_pdf(self, file_path: str) -> Tuple[str, int]:
        sections, num_pages, _, _ = self._extract_structured_pdf(file_path)
        return '\n\n'.join(s.text for s in sections), num_pages

    def _extract_from_docx(self, file_path: str) -> Tuple[str, int]:
        sections, num_pages, _, _ = self._extract_structured_docx(file_path)
        return '\n\n'.join(s.text for s in sections), num_pages

    def _extract_from_txt(self, file_path: str) -> Tuple[str, int]:
        """Extract text from TXT file."""
        with open(file_path, 'r', encoding='utf-8', errors='ignore') as file:
            text = file.read()
        num_pages = max(1, len(text) // 3000)
        return text, num_pages

    def _ocr_pil_image(self, image: Image.Image) -> str:
        """Perform OCR on a PIL Image using user's connected vision model or Gemini fallback."""
        if self.vision_connection is not None:
            from rag.providers import extract_ocr_for_connection

            return extract_ocr_for_connection(self.vision_connection, image)

        model = genai.GenerativeModel(self.vision_model)
        response = model.generate_content(
            [
                'Extract all text from this image accurately, preserving headings and lists. Return only the extracted text.',
                image,
            ]
        )
        return response.text or ''

    def _extract_from_image(self, file_path: str) -> Tuple[str, int]:
        """Extract text from image using Gemini multimodal or Google Cloud Vision."""
        try:
            image = Image.open(file_path)
            text = self._ocr_pil_image(image)
            return text, 1
        except Exception:
            try:
                from google.cloud import vision

                client = vision.ImageAnnotatorClient()
                with open(file_path, 'rb') as image_file:
                    content = image_file.read()
                image = vision.Image(content=content)
                response = client.text_detection(image=image)
                texts = response.text_annotations
                if texts:
                    return texts[0].description, 1
                raise Exception('No text found in image')
            except Exception as vision_error:
                raise Exception(f"Failed to extract text from image: {vision_error}")

    def _chunk_text(self, text: str) -> List[str]:
        """Split text into chunks using LangChain text splitter."""
        return self.text_splitter.split_text(text)

    def _chunk_sections(self, sections: List[ExtractedSection]) -> List[Dict[str, Any]]:
        """Chunk structured sections while preserving page_number, section_title, and offsets."""
        specs: List[Dict[str, Any]] = []
        cursor = 0
        for sec in sections:
            raw = (sec.text or '').strip()
            if not raw:
                continue
            pieces = self._chunk_text(raw)
            local_offset = 0
            for piece in pieces:
                cleaned = piece.strip()
                if not cleaned:
                    continue
                pos = raw.find(cleaned[:40], local_offset)
                if pos == -1:
                    pos = local_offset
                start = cursor + pos
                end = start + len(cleaned)
                local_offset = max(local_offset, pos + len(cleaned) - self.chunk_overlap)
                specs.append(
                    {
                        'text': cleaned,
                        'page_number': sec.page_number,
                        'section_title': sec.section_title,
                        'chunk_type': sec.block_type,
                        'char_start': start,
                        'char_end': end,
                    }
                )
            cursor += len(raw) + 2
        return specs

    def _generate_embedding(self, text: str) -> List[float]:
        """Generate embedding for text using user's connected embedding model or system fallback."""
        if self.embedding_connection is not None:
            from rag.providers import generate_embedding_for_connection

            return generate_embedding_for_connection(
                self.embedding_connection,
                text,
                task_type='retrieval_document',
            )
        if self.user is not None and not (
            getattr(settings, 'ALLOW_SYSTEM_AI_FALLBACK', True)
            and getattr(settings, 'GOOGLE_API_KEY', '')
        ):
            raise RuntimeError(
                'No embedding model connected. Please connect an embedding-capable AI model in AI Models settings.'
            )
        if 'gemini-embedding' in (self.embedding_model or ''):
            try:
                result = genai.embed_content(
                    model=self.embedding_model,
                    content=text,
                    task_type='retrieval_document',
                    output_dimensionality=768,
                )
            except TypeError:
                result = genai.embed_content(
                    model=self.embedding_model,
                    content=text,
                    task_type='retrieval_document',
                )
        else:
            result = genai.embed_content(
                model=self.embedding_model,
                content=text,
                task_type='retrieval_document',
            )
        return result['embedding']

    def _save_chunks(self, document: Document, chunks: List[str]) -> None:
        """Backward-compatible helper to save plain string chunks."""
        specs = [
            {
                'text': chunk_text,
                'page_number': None,
                'section_title': '',
                'chunk_type': 'paragraph',
                'char_start': 0,
                'char_end': len(chunk_text),
            }
            for chunk_text in chunks
        ]
        self._save_structured_chunks(document, specs)

    def _save_structured_chunks(
        self, document: Document, chunk_specs: List[Dict[str, Any]]
    ) -> int:
        """Save structured chunks with embeddings and prompt-injection flags."""
        DocumentChunk.objects.filter(document=document).delete()

        chunk_objects = []
        injection_count = 0
        for idx, spec in enumerate(chunk_specs):
            chunk_text = spec['text']
            embedding = self._generate_embedding(chunk_text)
            injection_info = detect_prompt_injection(chunk_text)
            if injection_info['suspected']:
                injection_count += 1

            chunk_objects.append(
                DocumentChunk(
                    document=document,
                    index=idx,
                    text=chunk_text,
                    page_number=spec.get('page_number'),
                    section_title=(spec.get('section_title') or '')[:255],
                    chunk_type=spec.get('chunk_type', 'paragraph'),
                    char_start=spec.get('char_start', 0),
                    char_end=spec.get('char_end', len(chunk_text)),
                    metadata={
                        'injection_suspected': injection_info['suspected'],
                        'matched_patterns': injection_info['matched_patterns'],
                    },
                    embedding=embedding,
                    char_count=len(chunk_text),
                    token_count=len(chunk_text.split()),
                )
            )

        DocumentChunk.objects.bulk_create(chunk_objects)
        return injection_count


def _process_document_worker(document_id: int, actor_id: Optional[int] = None, change_note: str = ''):
    """Background worker entry point with clean Django DB connection handling."""
    from django.contrib.auth import get_user_model

    close_old_connections()
    try:
        doc = Document.objects.select_related('workspace', 'uploaded_by').get(id=document_id)
        actor = None
        if actor_id:
            actor = get_user_model().objects.filter(id=actor_id).first()
        processor = DocumentProcessor(user=actor or doc.uploaded_by)
        processor.process_document(doc, actor=actor, change_note=change_note)
    except Document.DoesNotExist:
        pass
    finally:
        close_old_connections()


def enqueue_document_processing(
    document: Document,
    actor=None,
    change_note: str = '',
    force_sync: bool = False,
) -> None:
    """
    Process a document asynchronously in background pool during normal server runtime,
    or synchronously during pytest / when ASYNC_DOCUMENT_PROCESSING is disabled.
    """
    is_testing = 'pytest' in sys.modules or 'test' in sys.argv
    run_async = (
        not force_sync
        and not is_testing
        and getattr(settings, 'ASYNC_DOCUMENT_PROCESSING', True)
    )
    actor_id = getattr(actor, 'id', None)

    if run_async:
        _PROCESSING_EXECUTOR.submit(_process_document_worker, document.id, actor_id, change_note)
    else:
        processor = DocumentProcessor(user=actor or document.uploaded_by)
        processor.process_document(document, actor=actor, change_note=change_note)
