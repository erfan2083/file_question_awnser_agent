# System Architecture Documentation — KnowFlow AI

## High-Level Architecture

**KnowFlow AI** evolves the original three-tier Hexagonal Architecture into a multi-tenant, collaborative **AI-Powered Knowledge Management Platform**:

1. **Presentation Layer** (`frontend/src/`): Responsive bilingual (English LTR / Persian RTL) React 18 SPA with React Router v6, React Query, Axios JWT refresh interceptors, interactive SVG Knowledge Graph, Document/Citation Inspector, and Smart Learning Studio.
2. **Application & Domain Layer** (`backend/core/`, `workspaces/`, `documents/`, `chat/`, `rag/`, `knowledge/`, `evaluation/`): Django 5 + DRF with JWT authentication, workspace RBAC (`OWNER`, `ADMIN`, `EDITOR`, `VIEWER`), LangGraph multi-agent orchestration, and background processing pool.
3. **Data Layer**: PostgreSQL 16 with `pgvector` (768-dim Gemini embeddings) in production/Docker, plus SQLite dual-engine support for fast local standalone development and testing.

## Backend Modules

| App / Module | Responsibility |
|---|---|
| `core/` | Framework-free Hexagonal domain entities (`Document`, `DocumentChunk`, `ChatSession`, `ChatMessage`, `FileType`), ports, use cases, and canonical ORM re-exports (`core/infrastructure/persistence/models.py`). |
| `workspaces/` | JWT Auth (`/api/auth/...`), `Workspace`, `WorkspaceMembership` RBAC, `WorkspaceInvitation`, hierarchical `Collection`, `ActivityLog`, `Notification`. |
| `documents/` | Multi-file upload, SHA-256 duplicate detection, page/section-aware `DocumentProcessor` (PDF, DOCX, PPTX, TXT, Markdown, scanned PDF/Image OCR), `DocumentVersion` + unified diff compare, `Tag`, threaded `DocumentComment`. |
| `rag/` | `RAGOrchestrator` (LangGraph Router -> Scoped Hybrid Retriever -> Grounded Reasoner / Utility Agent), `rag/security.py` prompt-injection detector & `<document_excerpt>` isolation, `[Source N]` verified citation extraction, `[INSUFFICIENT_EVIDENCE]` detection. |
| `chat/` | Scoped `ChatSession` (workspace/collection/document filters), 8 assistant modes, workspace session sharing, `MessageFeedback`, 1-click Save-to-Note. |
| `knowledge/` | `DashboardView`, `AdvancedSearchView` (hybrid/semantic/keyword + surrounding context), `Note` & bidirectional links, `KnowledgeEntry` & `KnowledgeRelation` extraction, `KnowledgeGraphView`, `DocumentComparison`, `ResearchReport`, `StudySet` & graded `QuizAttempt`, `KnowledgeAnalyticsView`. |
| `evaluation/` | `TestQuery`, `EvaluationRun` (retrieval, relevance, citation accuracy, groundedness, latency), run-to-run version comparison, and live telemetry aggregation. |

## Security & Isolation Model

- **Authentication**: JWT Bearer tokens (`djangorestframework-simplejwt`) with global `IsAuthenticated` default permission and DRF throttling (`60/min` anon, `600/min` user).
- **Server-Side Workspace RBAC**: Every query, retrieval, search, chat session, note, comparison, and document mutation enforces `get_accessible_workspaces` / `get_accessible_documents` / `user_has_workspace_role`.
- **Upload Validation**: File extension allowlist, `MAX_FILE_SIZE` limit, and magic-byte header verification rejecting executables (`MZ`, `\x7fELF`) and invalid PDFs.
- **Prompt-Injection Defense**: Document chunks are scanned at ingestion for injection patterns and wrapped in `<document_excerpt>` delimiters with explicit system guardrails during LLM inference.
