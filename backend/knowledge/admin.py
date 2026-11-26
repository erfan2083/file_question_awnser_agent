from django.contrib import admin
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

admin.site.register(Note)
admin.site.register(KnowledgeEntry)
admin.site.register(KnowledgeRelation)
admin.site.register(DocumentComparison)
admin.site.register(ResearchReport)
admin.site.register(StudySet)
admin.site.register(QuizAttempt)
admin.site.register(SearchQueryLog)
