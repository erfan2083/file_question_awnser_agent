import React, { useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { useSearchParams } from 'react-router-dom';
import { AlertTriangle, FileText, GitCompare, Trash2 } from 'lucide-react';
import { comparisonsApi, documentsApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';

const ComparisonPage = ({ onInspectCitation }) => {
  const [searchParams] = useSearchParams();
  const { activeWorkspace } = useWorkspace();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const initialDocs = (searchParams.get('docs') || '')
    .split(',')
    .map((x) => Number(x))
    .filter(Boolean);

  const [selectedDocs, setSelectedDocs] = useState(initialDocs);
  const [focusPrompt, setFocusPrompt] = useState('');
  const [running, setRunning] = useState(false);
  const [activeComp, setActiveComp] = useState(null);

  const { data: readyDocs = [] } = useQuery(
    ['ready-docs', activeWorkspace?.id],
    () =>
      documentsApi
        .list({ workspace_id: activeWorkspace?.id, status: 'READY' })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: comparisons = [] } = useQuery(
    ['comparisons', activeWorkspace?.id],
    () =>
      comparisonsApi
        .list({ workspace_id: activeWorkspace?.id })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    {
      enabled: Boolean(activeWorkspace?.id),
      onSuccess: (list) => {
        if (!activeComp && list.length > 0) setActiveComp(list[0]);
      },
    }
  );

  const toggleDoc = (id) => {
    setSelectedDocs((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const handleCompare = async (e) => {
    e.preventDefault();
    if (selectedDocs.length < 2) {
      showToast('Select at least 2 ready documents to compare.', 'warning');
      return;
    }
    setRunning(true);
    try {
      const res = await comparisonsApi.create({
        workspace_id: activeWorkspace?.id,
        document_ids: selectedDocs,
        focus_prompt: focusPrompt,
      });
      setActiveComp(res.data);
      queryClient.invalidateQueries('comparisons');
      showToast('Comparison generated.', 'success');
    } catch (err) {
      showToast(err.response?.data?.error || 'Comparison failed', 'error');
    } finally {
      setRunning(false);
    }
  };

  const handleDelete = async (id, e) => {
    e.stopPropagation();
    await comparisonsApi.delete(id);
    if (activeComp?.id === id) setActiveComp(null);
    queryClient.invalidateQueries('comparisons');
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Multi-Document Comparison</h1>
          <p className="page-subtitle">
            Compare methodologies, findings, strengths, limitations, and verified contradictions
          </p>
        </div>
      </div>

      <form className="card" onSubmit={handleCompare} style={{ marginBottom: '1rem' }}>
        <div className="form-label" style={{ marginBottom: '0.4rem' }}>
          Select 2 or more Ready Documents ({selectedDocs.length} selected)
        </div>
        <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap', marginBottom: '0.8rem' }}>
          {readyDocs.length === 0 ? (
            <small style={{ color: '#64748b' }}>No READY documents in this workspace yet.</small>
          ) : (
            readyDocs.map((d) => (
              <button
                key={d.id}
                type="button"
                className={`pill ${selectedDocs.includes(d.id) ? 'active' : ''}`}
                onClick={() => toggleDoc(d.id)}
              >
                {d.title}
              </button>
            ))
          )}
        </div>

        <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
          <input
            className="input"
            style={{ flex: 1 }}
            placeholder="Optional comparison focus (e.g. Compare accuracy, latency, and evaluation methodology)"
            value={focusPrompt}
            onChange={(e) => setFocusPrompt(e.target.value)}
          />
          <button className="btn btn-primary" type="submit" disabled={running || selectedDocs.length < 2}>
            <GitCompare size={15} /> {running ? 'Comparing...' : 'Compare Documents'}
          </button>
        </div>
      </form>

      <div style={{ display: 'grid', gridTemplateColumns: '260px 1fr', gap: '1rem' }}>
        <div className="card">
          <div className="card-title" style={{ marginBottom: '0.6rem' }}>Saved Comparisons</div>
          {comparisons.length === 0 ? (
            <div style={{ color: '#64748b', fontSize: '0.84rem' }}>No comparisons run yet.</div>
          ) : (
            comparisons.map((c) => (
              <div
                key={c.id}
                onClick={() => setActiveComp(c)}
                style={{
                  padding: '0.55rem',
                  borderRadius: '8px',
                  cursor: 'pointer',
                  background: activeComp?.id === c.id ? '#eef2ff' : 'transparent',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  marginBottom: '0.3rem',
                }}
              >
                <div style={{ minWidth: 0 }}>
                  <div style={{ fontWeight: 600, fontSize: '0.83rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {c.title}
                  </div>
                  <div style={{ fontSize: '0.72rem', color: '#64748b' }}>
                    {(c.document_titles || []).length} docs
                  </div>
                </div>
                <button className="btn btn-ghost btn-sm" onClick={(e) => handleDelete(c.id, e)}>
                  <Trash2 size={13} />
                </button>
              </div>
            ))
          )}
        </div>

        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', minWidth: 0 }}>
          {!activeComp ? (
            <div className="card empty-state">
              <h3>Select documents above to compare</h3>
              <p>A structured comparison table and grounded analysis will appear here.</p>
            </div>
          ) : (
            <>
              <div className="card">
                <h2 style={{ fontSize: '1.1rem', marginBottom: '0.5rem' }}>{activeComp.title}</h2>
                <p style={{ whiteSpace: 'pre-wrap' }}>{activeComp.summary}</p>
              </div>

              {activeComp.comparison_table?.columns?.length > 0 && (
                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.6rem' }}>Comparison Matrix</div>
                  <div className="table-wrap">
                    <table className="data-table">
                      <thead>
                        <tr>
                          {activeComp.comparison_table.columns.map((col, i) => (
                            <th key={i}>{col}</th>
                          ))}
                        </tr>
                      </thead>
                      <tbody>
                        {(activeComp.comparison_table.rows || []).map((row, rIdx) => (
                          <tr key={rIdx}>
                            {row.map((cell, cIdx) => (
                              <td key={cIdx}>{cell}</td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              <div className="grid-2">
                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.5rem' }}>Similarities</div>
                  {(activeComp.similarities || []).length === 0 ? (
                    <small style={{ color: '#64748b' }}>None highlighted.</small>
                  ) : (
                    <ul style={{ paddingInlineStart: '1.15rem' }}>
                      {activeComp.similarities.map((s, i) => (
                        <li key={i} style={{ marginBottom: '0.35rem' }}>{s.point || JSON.stringify(s)}</li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.5rem' }}>Key Differences</div>
                  {(activeComp.differences || []).length === 0 ? (
                    <small style={{ color: '#64748b' }}>None highlighted.</small>
                  ) : (
                    activeComp.differences.map((d, i) => (
                      <div key={i} style={{ marginBottom: '0.5rem' }}>
                        <strong>{d.aspect}</strong>: {d.details}
                      </div>
                    ))
                  )}
                </div>
              </div>

              <div className="grid-2">
                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.5rem' }}>Methods & Findings</div>
                  {(activeComp.methods_comparison || []).map((m, i) => (
                    <div key={`m-${i}`} style={{ marginBottom: '0.45rem' }}>
                      <strong>{m.document} (Methods):</strong> {m.methods}
                    </div>
                  ))}
                  {(activeComp.findings_comparison || []).map((f, i) => (
                    <div key={`f-${i}`} style={{ marginBottom: '0.45rem' }}>
                      <strong>{f.document} (Findings):</strong> {f.findings}
                    </div>
                  ))}
                </div>

                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.5rem' }}>Strengths & Limitations</div>
                  {(activeComp.strengths_limitations || []).map((sl, i) => (
                    <div key={i} style={{ marginBottom: '0.55rem' }}>
                      <strong>{sl.document}</strong>
                      <div style={{ fontSize: '0.82rem', color: '#15803d' }}>+ {sl.strengths}</div>
                      <div style={{ fontSize: '0.82rem', color: '#b45309' }}>- {sl.limitations}</div>
                    </div>
                  ))}
                </div>
              </div>

              {(activeComp.contradictions || []).length > 0 && (
                <div className="card" style={{ borderColor: '#fecaca', background: '#fef2f2' }}>
                  <div className="card-title" style={{ color: '#b91c1c', marginBottom: '0.5rem' }}>
                    <AlertTriangle size={15} style={{ verticalAlign: 'middle', marginInlineEnd: 5 }} />
                    Verified Contradictions
                  </div>
                  {activeComp.contradictions.map((con, i) => (
                    <div key={i} style={{ marginBottom: '0.5rem', fontSize: '0.85rem' }}>
                      <strong>{con.topic}</strong>: "{con.claim_a}" vs "{con.claim_b}" — {con.assessment}
                    </div>
                  ))}
                </div>
              )}

              {(activeComp.citations || []).length > 0 && (
                <div className="card">
                  <div className="card-title" style={{ marginBottom: '0.5rem' }}>Source References</div>
                  <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                    {activeComp.citations.map((cit, i) => (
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

export default ComparisonPage;
