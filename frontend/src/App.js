import React, { useState } from 'react';
import { QueryClient, QueryClientProvider } from 'react-query';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from './context/AuthContext';
import { WorkspaceProvider } from './context/WorkspaceContext';
import { LanguageProvider } from './context/LanguageContext';
import { ToastProvider } from './context/ToastContext';
import AppShell from './components/layout/AppShell';
import AuthPage from './pages/AuthPage';
import DashboardPage from './pages/DashboardPage';
import DocumentsPage from './pages/DocumentsPage';
import DocumentDetailPage from './pages/DocumentDetailPage';
import ChatPage from './pages/ChatPage';
import SearchPage from './pages/SearchPage';
import ComparisonPage from './pages/ComparisonPage';
import KnowledgeStudioPage from './pages/KnowledgeStudioPage';
import ResearchPage from './pages/ResearchPage';
import LearningPage from './pages/LearningPage';
import NotesPage from './pages/NotesPage';
import AnalyticsEvaluationPage from './pages/AnalyticsEvaluationPage';
import AIModelsPage from './pages/AIModelsPage';
import WorkspaceSettingsPage from './pages/WorkspaceSettingsPage';
import './styles/theme.css';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

const AuthenticatedApp = () => {
  const { isAuthenticated, loading } = useAuth();
  const [activeCitation, setActiveCitation] = useState(null);

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh' }}>
        Loading KnowFlow AI...
      </div>
    );
  }

  if (!isAuthenticated) {
    return <AuthPage />;
  }

  return (
    <WorkspaceProvider>
      <AppShell activeCitation={activeCitation} onCloseCitation={() => setActiveCitation(null)}>
        <Routes>
          <Route path="/dashboard" element={<DashboardPage />} />
          <Route path="/documents" element={<DocumentsPage />} />
          <Route path="/documents/:id" element={<DocumentDetailPage />} />
          <Route path="/chat" element={<ChatPage onInspectCitation={setActiveCitation} />} />
          <Route path="/chat/:sessionId" element={<ChatPage onInspectCitation={setActiveCitation} />} />
          <Route path="/search" element={<SearchPage />} />
          <Route path="/compare" element={<ComparisonPage onInspectCitation={setActiveCitation} />} />
          <Route path="/knowledge" element={<KnowledgeStudioPage />} />
          <Route path="/research" element={<ResearchPage onInspectCitation={setActiveCitation} />} />
          <Route path="/learning" element={<LearningPage />} />
          <Route path="/notes" element={<NotesPage />} />
          <Route path="/analytics" element={<AnalyticsEvaluationPage />} />
          <Route path="/ai-models" element={<AIModelsPage />} />
          <Route path="/workspace" element={<WorkspaceSettingsPage />} />
          <Route path="*" element={<Navigate to="/dashboard" replace />} />
        </Routes>
      </AppShell>
    </WorkspaceProvider>
  );
};

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <LanguageProvider>
        <ToastProvider>
          <AuthProvider>
            <BrowserRouter>
              <AuthenticatedApp />
            </BrowserRouter>
          </AuthProvider>
        </ToastProvider>
      </LanguageProvider>
    </QueryClientProvider>
  );
}

export default App;
