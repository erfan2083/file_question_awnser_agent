from django.contrib import admin
from documents.models import Document, DocumentChunk, DocumentComment, DocumentVersion, Tag

admin.site.register(Tag)
admin.site.register(Document)
admin.site.register(DocumentChunk)
admin.site.register(DocumentVersion)
admin.site.register(DocumentComment)
