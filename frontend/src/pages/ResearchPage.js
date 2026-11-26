import React, { useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { BookmarkPlus, Compass, FileText, Trash2 } from 'lucide-react';
import { notesApi, researchApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';
import { detectTextDir } from '../context/LanguageContext';

const ResearchPage = ({ onInspectCitation }) => {
  const { activeWorkspace, collections } = useWorkspace();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [topic, setTopic] = useState('');
  const [collectionId, setCollectionId] = useState('');
  const [running, setRunning] = useState(false);
  const [activeReport, setActiveReport] = useState(null);

  const { data: reports = [] } = useQuery(
    ['research-reports', activeWorkspace?.id],
    () =>
      researchApi
        .list({ workspace_id: activeWorkspace?.id })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    {
      enabled: Boolean(activeWorkspace?.id),
      onSuccess: (list) => {
        if (!activeReport && list.length > 0) setActiveReport(list[0]);
      },
    }
  );

  const handleRun = async (e) => {
    e.preventDefault();
    if (!topic.trim() || !activeWorkspace) return;
    setRunning(true);
    try {
      const res = await researchApi.run({
        workspace_id: activeWorkspace.id,
        collection_id: collectionId ? Number(collectionId) : null,
        topic: topic.trim(),
      });
      setActiveReport(res.data);
      setTopic('');
      queryClient.invalidateQueries('research-reports');
      showToast('Research synthesis completed!', 'success');
    } catch (err) {
      showToast(err.response?.data?.error || 'Research run failed', 'error');
    } finally {
      setRunning(false);
    }
  };

  const handleSaveReportAsNote = async () => {
    if (!activeReport || !activeWorkspace) return;
    await notesApi.create({
      workspace: activeWorkspace.id,
      title: `Research: ${activeReport.topic.slice(0, 120)}`,
      content: activeReport.report_markdown || activeReport.executive_summary,
      category: 'Research Reports',
      note_type: 'knowledge_page',
    });
    showToast('Research report saved to Knowledge Base!', 'success');
    queryClient.invalidateQueries('notes');
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Deep Research Mode</h1>
          <p className="page-subtitle">
            Synthesize multi-source evidence, consensus, divergences, and structured research reports
          </p>
        </div>
      </div>

      <form className="card" onSubmit={handleRun} style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
          <input
            className="input"
            style={{ flex: 2, minWidth: 240 }}
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="Enter research question or topic across your documents..."
          />
          <select
            className="select"
            style={{ flex: 1, minWidth: 160 }}
            value={collectionId}
            onChange={(e) => setCollectionId(e.target.value)}
          >
            <option value="">Entire Workspace</option>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
          <button className="btn btn-primary" type="submit" disabled={running || !topic.trim()}>
            <Compass size={15} /> {running ? 'Synthesizing...' : 'Run Research'}
          </button>
        </div>
      </form>

      <div style={{ display: 'grid', gridTemplateColumns: '260px 1fr', gap: '1rem' }}>
        <div className="card">
          <div className="card-title" style={{ marginBottom: '0.6rem' }}>Research History</div>
          {reports.length === 0 ? (
            <div style={{ color: '#64748b', fontSize: '0.84rem' }}>No research reports yet.</div>
          ) : (
            reports.map((r) => (
              <div
                key={r.id}
                onClick={() => setActiveReport(r)}
                style={{
                  padding: '0.55rem',
                  borderRadius: '8px',
                  cursor: 'pointer',
                  background: activeReport?.id === r.id ? '#eef2ff' : 'transparent',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  marginBottom: '0.3rem',
                }}
              >
                <div style={{ fontWeight: 600, fontSize: '0.83rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {r.topic}
                </div>
                <button
                  className="btn btn-ghost btn-sm"
                  onClick={async (e) => {
                    e.stopPropagation();
                    await researchApi.delete(r.id);
                    if (activeReport?.id === r.id) setActiveReport(null);
                    queryClient.invalidateQueries('research-reports');
                  }}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))
          )}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', minWidth: 0 }}>
          {!activeReport ? (
            <div className="card empty-state">
              <h3>Start a Research Synthesis</h3>
              <p>Enter a topic above to generate a cited multi-document report.</p>
            </div>
          ) : (
            <>
              <div className="card">
                <div className="card-header">
                  <h2 style={{ fontSize: '1.1rem' }}>{activeReport.topic}</h2>
                  <button className="btn btn-secondary btn-sm" onClick={handleSaveReportAsNote}>
                    <BookmarkPlus size={14} /> Save to Notes
                  </button>
                </div>
                <div dir={detectTextDir(activeReport.executive_summary)} style={{ whiteSpace: 'pre-wrap' }}>
                  {activeReport.executive_summary}
                </div>
              </div>

              <div className="grid-2">
                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.5rem' }}>Key Findings</div>
                  {(activeReport.key_findings || []).map((f, i) => (
                    <div key={i} style={{ marginBottom: '0.55rem', fontSize: '0.85rem' }}>
                      <strong>• {f.claim}</strong>
                      {f.evidence && <div style={{ color: '#64748b' }}>{f.evidence}</div>}
                    </div>
                  ))}
                </div>
                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.5rem' }}>Consensus & Divergences</div>
                  {(activeReport.consensus_points || []).map((c, i) => (
                    <div key={`c-${i}`} style={{ marginBottom: '0.4rem', color: '#15803d', fontSize: '0.84rem' }}>
                      ✓ {c.point}
                    </div>
                  ))}
                  {(activeReport.divergence_points || []).map((d, i) => (
                    <div key={`d-${i}`} style={{ marginBottom: '0.4rem', color: '#b45309', fontSize: '0.84rem' }}>
                      ⚡ <strong>{d.topic}</strong>: {d.perspectives}
                    </div>
                  ))}
                </div>
              </div>

              {activeReport.report_markdown && (
                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.5rem' }}>Full Structured Report</div>
                  <div dir={detectTextDir(activeReport.report_markdown)} style={{ whiteSpace: 'pre-wrap', fontSize: '0.88rem' }}>
                    {activeReport.report_markdown}
                  </div>
                </div>
              )}

              {(activeReport.citations || []).length > 0 && (
                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.5rem' }}>Cited Sources</div>
                  <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                    {activeReport.citations.map((cit, i) => (
                      <button
                        key={i}
                        className="citation-chip"
                        onClick={() => onInspectCitation && onInspectCitation(cit)}
                      >
                        <FileText size={12} /> [{cit.source_index}] {cit.document_title} (p.{cit.page || 1})
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
};

export default ResearchPage;
