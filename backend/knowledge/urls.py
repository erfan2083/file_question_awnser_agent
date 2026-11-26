"""
URL configuration for knowledge, dashboard, search, comparison, research, and learning.
"""

from django.urls import include, path
from rest_framework.routers import DefaultRouter

from knowledge.views import (
    AdvancedSearchView,
    DashboardView,
    DocumentComparisonViewSet,
    ExtractKnowledgeView,
    KnowledgeAnalyticsView,
    KnowledgeEntryViewSet,
    KnowledgeGraphView,
    NoteViewSet,
    ResearchReportViewSet,
    StudySetViewSet,
)

router = DefaultRouter()
router.register(r'notes', NoteViewSet, basename='note')
router.register(r'entries', KnowledgeEntryViewSet, basename='knowledgeentry')
router.register(r'comparisons', DocumentComparisonViewSet, basename='comparison')
router.register(r'research', ResearchReportViewSet, basename='research')
router.register(r'learning', StudySetViewSet, basename='studyset')

urlpatterns = [
    path('dashboard/', DashboardView.as_view(), name='knowledge-dashboard'),
    path('search/', AdvancedSearchView.as_view(), name='knowledge-search'),
    path('extract/', ExtractKnowledgeView.as_view(), name='knowledge-extract'),
    path('graph/', KnowledgeGraphView.as_view(), name='knowledge-graph'),
    path('analytics/', KnowledgeAnalyticsView.as_view(), name='knowledge-analytics'),
    path('', include(router.urls)),
]
