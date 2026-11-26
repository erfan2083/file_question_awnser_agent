# KnowFlow AI — AI-Powered Knowledge Management Platform

An evolved, commercial-grade **AI-Powered Knowledge Management Platform** built on **Hexagonal Architecture**, **Django 5 + DRF**, **React 18**, **LangChain / LangGraph**, **PostgreSQL 16 + pgvector**, and **Google Gemini AI** (supporting English and Persian / فارسی).

---

## Overview

KnowFlow AI transforms raw documents into a collaborative, searchable, interconnected knowledge base:

- **Workspace & Team Collaboration**: Independent personal and team workspaces with role-based access control (`OWNER`, `ADMIN`, `EDITOR`, `VIEWER`), hierarchical Collections, email/username invitations, threaded document comments, shared AI chat sessions, audit activity logs, and a live notification center.
- **Intelligent Document Management & Processing**: Drag & drop multi-file upload for `PDF`, `DOCX`, `PPTX`, `TXT`, `Markdown`, and images (`JPG`, `JPEG`, `PNG`). Features page-aware and heading-aware chunking, scanned PDF/image multimodal OCR, SHA-256 duplicate detection, document version history with line-by-line diff comparison, and non-blocking background processing.
- **Advanced Hybrid Retrieval & AI Assistant**: Scoped retrieval combining `pgvector` cosine similarity (or NumPy fallback) + bilingual English/Persian BM25 + cross-document diversity reranking. Multi-mode assistant (`Q&A`, `Summarize`, `Explain`, `Extract`, `Compare`, `Definitions`, `Methods & Results`, `Generate Notes`) with verified `[Source N]` citations, clickable source inspection, explicit `[INSUFFICIENT_EVIDENCE]` reporting, and prompt-injection guardrails.
- **Standalone Advanced Search**: Hybrid, semantic, and keyword search with workspace, collection, file-type, tag, and date filters plus surrounding context expansion.
- **Multi-Document Comparison**: Side-by-side comparison matrix covering similarities, differences, methods, findings, strengths/limitations, and verified contradictions.
- **Structured Knowledge Extraction & Interactive Knowledge Graph**: Extract `PERSON`, `CONCEPT`, `METHOD`, `ALGORITHM`, `METRIC_DATE`, `FINDING`, `PRO_CON`, and `DEFINITION` entities with directed relationships and explore them in an interactive SVG Knowledge Graph.
- **Notes & Personal Knowledge Base**: Markdown notes, hierarchical knowledge pages, 1-click saving of AI answers and extracted insights, document linking, and bidirectional note-to-note linking.
- **Deep Research Mode & Smart Learning Mode**: Synthesize cited multi-document research reports and generate educational summaries, interactive flip flashcards, practice questions, and graded quizzes.
- **Knowledge Analytics & AI Quality Evaluation**: Track frequent topics, most-cited documents, unanswered evidence-gap questions, live telemetry, and side-by-side evaluation run comparisons across system versions.

---

## Quick Start

### Option 1: Docker Compose (PostgreSQL + pgvector + Backend + Frontend)

```bash
cp backend/.env.example backend/.env
# Add your GOOGLE_API_KEY to backend/.env
docker-compose up --build
```

- Frontend: `http://localhost:3000`
- Backend API: `http://localhost:8000`
- Django Admin: `http://localhost:8000/admin`

### Option 2: Local Development (SQLite Standalone)

**Backend:**
```bash
cd backend
cp .env.example .env
# Set DB_ENGINE=sqlite in .env (or pass DB_ENGINE=sqlite)
DB_ENGINE=sqlite .venv/bin/python manage.py migrate
DB_ENGINE=sqlite .venv/bin/python manage.py runserver 0.0.0.0:8000
```

**Frontend:**
```bash
cd frontend
npm install
npm start
```

---

## Key API Endpoints

All endpoints are exposed under both `/api/...` and `/api/v1/...`:

| Area | Endpoints |
|------|-----------|
| **Auth & Profile** | `POST /api/auth/register/`, `POST /api/auth/login/`, `POST /api/auth/refresh/`, `POST /api/auth/demo/`, `GET/PATCH /api/auth/me/` |
| **Workspaces & RBAC** | `CRUD /api/workspaces/`, `GET /api/workspaces/{id}/members/`, `POST /api/workspaces/{id}/invite/`, `POST /api/invitations/{token}/respond/`, `CRUD /api/workspaces/{id}/collections/`, `GET /api/workspaces/{id}/activities/` |
| **Notifications** | `GET /api/notifications/`, `POST /api/notifications/{id}/read/`, `POST /api/notifications/mark-all-read/` |
| **Documents** | `POST /api/documents/upload/` (single or multi-file), `GET/PATCH/DELETE /api/documents/{id}/`, `GET /api/documents/{id}/content/`, `POST /api/documents/{id}/reprocess/`, `GET/POST /api/documents/{id}/versions/`, `GET /api/documents/{id}/versions/compare/`, `GET/POST /api/documents/{id}/comments/`, `CRUD /api/documents/tags/` |
| **AI Chat** | `CRUD /api/chat/sessions/`, `GET/POST /api/chat/sessions/{id}/messages/`, `POST /api/chat/sessions/{id}/share/`, `POST /api/chat/messages/{id}/feedback/`, `POST /api/chat/messages/{id}/save-note/` |
| **Knowledge & Search** | `GET /api/knowledge/dashboard/`, `GET/POST /api/knowledge/search/`, `POST /api/knowledge/extract/`, `GET /api/knowledge/graph/`, `CRUD /api/knowledge/notes/`, `POST /api/knowledge/notes/{id}/link-note/`, `CRUD /api/knowledge/comparisons/`, `POST /api/knowledge/research/run/`, `POST /api/knowledge/learning/generate/`, `POST /api/knowledge/learning/{id}/submit-quiz/`, `GET /api/knowledge/analytics/` |
| **Evaluation** | `CRUD /api/evaluation/test-queries/`, `POST /api/evaluation/runs/run/`, `GET /api/evaluation/runs/compare/`, `GET /api/evaluation/runs/live-metrics/` |

---

## Testing

```bash
cd backend
.venv/bin/pytest --no-cov -v
```

Frontend production build check:
```bash
cd frontend
CI=true npm run build
```
