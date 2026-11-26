"""
Persistence model re-exports for hexagonal infrastructure layer.

Re-exports the canonical migrated Django ORM models from `documents.models`
to avoid duplicate unmigrated model definitions.
"""

from documents.models import Document, DocumentChunk

__all__ = ["Document", "DocumentChunk"]
