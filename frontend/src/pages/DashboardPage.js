import React from 'react';
import { useQuery } from 'react-query';
import { useNavigate } from 'react-router-dom';
import {
  Activity,
  CheckCircle2,
  FileText,
  FolderKanban,
  Lightbulb,
  MessageSquare,
  Network,
  StickyNote,
  Upload,
} from 'lucide-react';
import { dashboardApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';

const STATUS_BADGE = {
  READY: 'badge-success',
  PROCESSING: 'badge-warning',
  UPLOADED: 'badge-info',
  FAILED: 'badge-danger',
};

const DashboardPage = () => {
  const { activeWorkspace, canEdit } = useWorkspace();
  const navigate = useNavigate();

  const { data, isLoading } = useQuery(
    ['dashboard', activeWorkspace?.id],
    () => dashboardApi.summary(activeWorkspace?.id).then((res) => res.data),
    { enabled: Boolean(activeWorkspace?.id), refetchInterval: 10000 }
  );

  if (isLoading || !data) {
    return <div className="card">Loading dashboard...</div>;
  }

  const { stats, knowledge_overview, recent_documents, processing_queue, recent_conversations, recent_activities, smart_suggestions } = data;
  const breakdown = stats.status_breakdown || {};
  const storageMB = ((stats.storage_bytes || 0) / (1024 * 1024)).toFixed(2);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Knowledge Dashboard</h1>
          <p className="page-subtitle">
            Workspace overview for <strong>{activeWorkspace?.name}</strong> • {storageMB} MB indexed
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
          {canEdit && (
            <button className="btn btn-primary" onClick={() => navigate('/documents')}>
              <Upload size={15} /> Manage & Upload Docs
            </button>
          )}
          <button className="btn btn-secondary" onClick={() => navigate('/chat')}>
            <MessageSquare size={15} /> Ask AI Assistant
          </button>
          <button className="btn btn-secondary" onClick={() => navigate('/search')}>
            Search Knowledge
          </button>
        </div>
      </div>

      {/* KPI Row */}
      <div className="grid-4" style={{ marginBottom: '1.15rem' }}>
        <div className="kpi-card">
          <div>
            <div className="kpi-value">{stats.total_documents}</div>
            <div className="kpi-label">Documents ({breakdown.completed || 0} Ready)</div>
          </div>
          <div className="kpi-icon"><FileText size={20} /></div>
        </div>
        <div className="kpi-card">
          <div>
            <div className="kpi-value">{stats.workspaces_count} / {stats.collections_count}</div>
            <div className="kpi-label">Workspaces / Collections</div>
          </div>
          <div className="kpi-icon"><FolderKanban size={20} /></div>
        </div>
        <div className="kpi-card">
          <div>
            <div className="kpi-value">{stats.knowledge_entries_count}</div>
            <div className="kpi-label">Extracted Knowledge Entities</div>
          </div>
          <div className="kpi-icon"><Network size={20} /></div>
        </div>
        <div className="kpi-card">
          <div>
            <div className="kpi-value">{stats.notes_count}</div>
            <div className="kpi-label">Saved Notes & Pages</div>
          </div>
          <div className="kpi-icon"><StickyNote size={20} /></div>
        </div>
      </div>

      {/* Processing Status & Smart Suggestions */}
      <div className="grid-2" style={{ marginBottom: '1.15rem' }}>
        <div className="card">
          <div className="card-header">
            <span className="card-title">Document Processing Pipeline</span>
            <span className="badge badge-neutral">{stats.total_chunks} chunks</span>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.85rem' }}>
            <span className="badge badge-info">Pending: {breakdown.pending || 0}</span>
            <span className="badge badge-warning">Processing: {breakdown.processing || 0}</span>
            <span className="badge badge-success">Completed: {breakdown.completed || 0}</span>
            <span className="badge badge-danger">Failed: {breakdown.failed || 0}</span>
          </div>
          {processing_queue.length > 0 ? (
            processing_queue.map((doc) => (
              <div
                key={doc.id}
                style={{
                  padding: '0.5rem 0',
                  borderTop: '1px solid #f1f5f9',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                }}
              >
                <span>{doc.title}</span>
                <span className="badge badge-warning">
                  {doc.processing_stage || doc.status} ({doc.processing_progress || 0}%)
                </span>
              </div>
            ))
          ) : (
            <div style={{ color: '#64748b', fontSize: '0.84rem', display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
              <CheckCircle2 size={15} color="#16a34a" /> All queued documents have finished processing.
            </div>
          )}

          {knowledge_overview?.file_types?.length > 0 && (
            <div style={{ marginTop: '0.9rem', paddingTop: '0.75rem', borderTop: '1px solid #e2e8f0' }}>
              <div className="form-label" style={{ marginBottom: '0.35rem' }}>Format Distribution</div>
              <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                {knowledge_overview.file_types.map((ft) => (
                  <span key={ft.file_type} className="badge badge-primary">
                    {ft.file_type.toUpperCase()}: {ft.count}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">
              <Lightbulb size={16} color="#d97706" style={{ verticalAlign: 'middle', marginInlineEnd: 6 }} />
              Smart Suggestions
            </span>
          </div>
          {smart_suggestions.length === 0 ? (
            <div style={{ color: '#64748b', fontSize: '0.85rem' }}>
              Upload documents to receive personalized extraction, comparison, and learning recommendations.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem' }}>
              {smart_suggestions.map((s, idx) => (
                <div
                  key={idx}
                  onClick={() => navigate(s.action_path)}
                  style={{
                    padding: '0.65rem 0.8rem',
                    borderRadius: '8px',
                    border: '1px solid #e2e8f0',
                    background: '#f8fafc',
                    cursor: 'pointer',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong style={{ fontSize: '0.86rem' }}>{s.title}</strong>
                    <span className={`badge ${s.priority === 'high' ? 'badge-danger' : 'badge-primary'}`}>
                      {s.priority}
                    </span>
                  </div>
                  <div style={{ fontSize: '0.79rem', color: '#64748b', marginTop: '0.15rem' }}>
                    {s.description}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Bottom Row: Recent Docs, Conversations, Activity */}
      <div className="grid-3">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Recent Documents</span>
            <button className="btn btn-ghost btn-sm" onClick={() => navigate('/documents')}>View all</button>
          </div>
          {recent_documents.length === 0 ? (
            <div className="empty-state" style={{ padding: '1.2rem' }}>No documents uploaded yet.</div>
          ) : (
            recent_documents.map((doc) => (
              <div
                key={doc.id}
                onClick={() => navigate(`/documents/${doc.id}`)}
                style={{
                  padding: '0.5rem 0',
                  borderBottom: '1px solid #f1f5f9',
                  cursor: 'pointer',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  gap: '0.5rem',
                }}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {doc.title}
                  </div>
                  <div style={{ fontSize: '0.74rem', color: '#64748b' }}>
                    {doc.file_type.toUpperCase()} • {doc.num_pages}p • v{doc.current_version}
                  </div>
                </div>
                <span className={`badge ${STATUS_BADGE[doc.status] || 'badge-neutral'}`}>{doc.status}</span>
              </div>
            ))
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Recent AI Conversations</span>
            <button className="btn btn-ghost btn-sm" onClick={() => navigate('/chat')}>Open Chat</button>
          </div>
          {recent_conversations.length === 0 ? (
            <div className="empty-state" style={{ padding: '1.2rem' }}>No conversations yet.</div>
          ) : (
            recent_conversations.map((s) => (
              <div
                key={s.id}
                onClick={() => navigate(`/chat/${s.id}`)}
                style={{
                  padding: '0.55rem 0',
                  borderBottom: '1px solid #f1f5f9',
                  cursor: 'pointer',
                }}
              >
                <div style={{ fontWeight: 600 }}>{s.title}</div>
                <div style={{ fontSize: '0.75rem', color: '#64748b' }}>
                  Mode: {s.assistant_mode} • {s.message_count} messages
                </div>
              </div>
            ))
          )}
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">
              <Activity size={15} style={{ verticalAlign: 'middle', marginInlineEnd: 5 }} />
              Recent Activity
            </span>
          </div>
          {recent_activities.length === 0 ? (
            <div className="empty-state" style={{ padding: '1.2rem' }}>No activity logged yet.</div>
          ) : (
            recent_activities.map((a) => (
              <div key={a.id} style={{ padding: '0.45rem 0', borderBottom: '1px solid #f1f5f9', fontSize: '0.8rem' }}>
                <div>
                  <strong>{a.actor_name}</strong> • {a.action_type.replace(/_/g, ' ')}
                </div>
                {a.target_title && <div style={{ color: '#64748b' }}>{a.target_title}</div>}
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};

export default DashboardPage;
