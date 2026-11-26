"""
Tests for multi-format extraction (MD, PPTX, DOCX, PDF page preservation),
multi-file upload, DocumentVersion comparison, and threaded comments.
"""

import io
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from docx import Document as DocxBuilder
from pptx import Presentation
from rest_framework import status
from unittest.mock import patch

from documents.models import Document, DocumentChunk
from documents.services import DocumentProcessor


@pytest.mark.django_db
class TestIntelligentDocumentProcessing:
    """Test structured extraction across MD, PPTX, DOCX, and multi-file upload."""

    @patch('documents.services.genai.embed_content', return_value={'embedding': [0.2] * 768})
    def test_markdown_extraction_preserves_headings_and_outline(self, mock_embed, api_client):
        md_content = (
            "# System Overview\n"
            "KnowFlow organizes documents into searchable chunks.\n\n"
            "## Retrieval Pipeline\n"
            "Hybrid retrieval combines semantic vector similarity with BM25.\n"
        ).encode('utf-8')
        md_file = SimpleUploadedFile('guide.md', md_content, content_type='text/markdown')

        resp = api_client.post('/api/documents/upload/', {'file': md_file}, format='multipart')
        assert resp.status_code == status.HTTP_201_CREATED
        data = resp.json()
        assert data['status'] == 'READY'
        assert data['file_type'] == 'md'
        assert len(data['structure_outline']) >= 2

        content_resp = api_client.get(f'/api/documents/{data["id"]}/content/')
        assert content_resp.status_code == status.HTTP_200_OK
        assert len(content_resp.json()['pages']) >= 1

    @patch('documents.services.genai.embed_content', return_value={'embedding': [0.2] * 768})
    def test_pptx_slide_extraction(self, mock_embed, api_client):
        prs = Presentation()
        slide1 = prs.slides.add_slide(prs.slide_layouts[1])
        slide1.shapes.title.text = 'Q4 Architecture Review'
        slide1.placeholders[1].text = 'Migrated retrieval layer to hybrid scoring.'
        slide2 = prs.slides.add_slide(prs.slide_layouts[1])
        slide2.shapes.title.text = 'Benchmark Results'
        slide2.placeholders[1].text = 'Latency reduced by 35 percent.'

        buf = io.BytesIO()
        prs.save(buf)
        pptx_file = SimpleUploadedFile(
            'deck.pptx',
            buf.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.presentationml.presentation',
        )

        resp = api_client.post('/api/documents/upload/', {'file': pptx_file}, format='multipart')
        assert resp.status_code == status.HTTP_201_CREATED
        doc_id = resp.json()['id']
        assert resp.json()['status'] == 'READY'
        assert resp.json()['num_pages'] == 2

        chunks = list(DocumentChunk.objects.filter(document_id=doc_id).order_by('index'))
        assert chunks[0].page_number == 1
        assert chunks[0].section_title == 'Q4 Architecture Review'
        assert chunks[1].page_number == 2

    @patch('documents.services.genai.embed_content', return_value={'embedding': [0.2] * 768})
    def test_docx_heading_extraction(self, mock_embed, tmp_path):
        doc = DocxBuilder()
        doc.add_heading('Executive Summary', level=1)
        doc.add_paragraph('This report evaluates retrieval precision.')
        path = tmp_path / 'sample.docx'
        doc.save(str(path))

        processor = DocumentProcessor()
        sections, num_pages, outline, _ = processor._extract_structured_docx(str(path))
        assert num_pages >= 1
        assert any(o['title'] == 'Executive Summary' for o in outline)
        assert any('retrieval precision' in s.text for s in sections)

    @patch('documents.services.genai.embed_content', return_value={'embedding': [0.2] * 768})
    def test_multi_file_upload_and_versions_and_comments(self, mock_embed, api_client):
        f1 = SimpleUploadedFile('alpha.txt', b'Alpha version one text.\nLine two.', content_type='text/plain')
        f2 = SimpleUploadedFile('beta.txt', b'Beta document text.', content_type='text/plain')

        up_resp = api_client.post('/api/documents/upload/', {'files': [f1, f2]}, format='multipart')
        assert up_resp.status_code == status.HTTP_201_CREATED
        assert up_resp.json()['count'] == 2
        doc1_id = up_resp.json()['documents'][0]['id']

        # Upload version 2 for doc1
        v2_file = SimpleUploadedFile('alpha_v2.txt', b'Alpha version two text.\nLine two.\nAdded new findings.', content_type='text/plain')
        ver_resp = api_client.post(
            f'/api/documents/{doc1_id}/versions/',
            {'file': v2_file, 'change_note': 'Added findings'},
            format='multipart',
        )
        assert ver_resp.status_code == status.HTTP_201_CREATED
        assert ver_resp.json()['document']['current_version'] == 2
        assert len(ver_resp.json()['versions']) == 2

        # Compare v1 vs v2
        diff_resp = api_client.get(f'/api/documents/{doc1_id}/versions/compare/?v1=1&v2=2')
        assert diff_resp.status_code == status.HTTP_200_OK
        assert diff_resp.json()['added_lines'] >= 1

        # Add comment and reply
        c_resp = api_client.post(
            f'/api/documents/{doc1_id}/comments/',
            {'content': 'Please verify this metric.', 'page_number': 1},
            format='json',
        )
        assert c_resp.status_code == status.HTTP_201_CREATED
        cid = c_resp.json()['id']

        r_resp = api_client.post(
            f'/api/documents/{doc1_id}/comments/',
            {'content': 'Verified against table 2.', 'parent': cid},
            format='json',
        )
        assert r_resp.status_code == status.HTTP_201_CREATED

        list_comments = api_client.get(f'/api/documents/{doc1_id}/comments/').json()
        assert len(list_comments) == 1
        assert len(list_comments[0]['replies']) == 1
