import React, { useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { BarChart3, CheckCircle2, Play, Plus, Trash2 } from 'lucide-react';
import { analyticsApi, evaluationApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';

const AnalyticsEvaluationPage = () => {
  const { activeWorkspace } = useWorkspace();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState('analytics');
  const [runName, setRunName] = useState('');
  const [sysVersion, setSysVersion] = useState('v2.0-hybrid');
  const [searchMode, setSearchMode] = useState('hybrid');
  const [runningEval, setRunningEval] = useState(false);

  const [newQuery, setNewQuery] = useState({
    query: '',
    expected_answer: '',
    expected_keywords: '',
    category: 'factual',
  });
  const [compareA, setCompareA] = useState('');
  const [compareB, setCompareB] = useState('');
  const [compareResult, setCompareResult] = useState(null);

  const { data: analytics } = useQuery(
    ['knowledge-analytics', activeWorkspace?.id],
    () => analyticsApi.summary(activeWorkspace?.id).then((res) => res.data),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: liveMetrics } = useQuery(
    ['eval-live-metrics', activeWorkspace?.id],
    () => evaluationApi.liveMetrics(activeWorkspace?.id).then((res) => res.data),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: testQueries = [] } = useQuery(
    ['eval-queries', activeWorkspace?.id],
    () =>
      evaluationApi
        .listQueries({ workspace_id: activeWorkspace?.id })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: evalRuns = [] } = useQuery(
    ['eval-runs', activeWorkspace?.id],
    () =>
      evaluationApi
        .listRuns({ workspace_id: activeWorkspace?.id })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const handleAddQuery = async (e) => {
    e.preventDefault();
    if (!newQuery.query.trim()) return;
    await evaluationApi.createQuery({
      workspace: activeWorkspace?.id,
      query: newQuery.query.trim(),
      expected_answer: newQuery.expected_answer.trim(),
      expected_keywords: newQuery.expected_keywords
        .split(',')
        .map((s) => s.trim())
        .filter(Boolean),
      category: newQuery.category,
    });
    setNewQuery({ query: '', expected_answer: '', expected_keywords: '', category: 'factual' });
    queryClient.invalidateQueries('eval-queries');
    showToast('Test query added.', 'success');
  };

  const handleRunEval = async () => {
    setRunningEval(true);
    try {
      await evaluationApi.runEvaluation({
        run_name: runName || `Eval ${new Date().toLocaleTimeString()}`,
        workspace_id: activeWorkspace?.id,
        system_version: sysVersion,
        search_mode: searchMode,
      });
      setRunName('');
      queryClient.invalidateQueries('eval-runs');
      showToast('Evaluation run completed!', 'success');
    } catch (err) {
      showToast(err.response?.data?.error || 'Evaluation failed', 'error');
    } finally {
      setRunningEval(false);
    }
  };

  const handleCompareRuns = async () => {
    if (!compareA || !compareB) return;
    const res = await evaluationApi.compareRuns(compareA, compareB);
    setCompareResult(res.data);
  };

  const maxTopic = Math.max(1, ...(analytics?.frequent_topics || []).map((t) => t.count));

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Knowledge Analytics & AI Evaluation</h1>
          <p className="page-subtitle">
            Monitor knowledge coverage, unanswered gaps, retrieval accuracy, groundedness, and version benchmarks
          </p>
        </div>
      </div>

      <div className="tab-bar">
        <button className={`tab-btn ${tab === 'analytics' ? 'active' : ''}`} onClick={() => setTab('analytics')}>
          <BarChart3 size={14} style={{ verticalAlign: 'middle', marginInlineEnd: 4 }} />
          Knowledge Analytics
        </button>
        <button className={`tab-btn ${tab === 'evaluation' ? 'active' : ''}`} onClick={() => setTab('evaluation')}>
          <CheckCircle2 size={14} style={{ verticalAlign: 'middle', marginInlineEnd: 4 }} />
          AI Quality Evaluation
        </button>
      </div>

      {tab === 'analytics' && analytics && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div className="grid-4">
            <div className="kpi-card">
              <div>
                <div className="kpi-value">
                  {analytics.totals?.ready_documents ?? 0} / {analytics.totals?.documents ?? 0}
                </div>
                <div className="kpi-label">Ready / Total Documents</div>
              </div>
            </div>
            <div className="kpi-card">
              <div>
                <div className="kpi-value">{analytics.totals?.searches || 0}</div>
                <div className="kpi-label">Search Queries Logged</div>
              </div>
            </div>
            <div className="kpi-card">
              <div>
                <div className="kpi-value">{analytics.totals?.conversations || 0}</div>
                <div className="kpi-label">AI Conversations</div>
              </div>
            </div>
            <div className="kpi-card">
              <div>
                <div className="kpi-value">{(analytics.unanswered_questions || []).length}</div>
                <div className="kpi-label">Unanswered / Evidence Gaps</div>
              </div>
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <div className="card-title" style={{ marginBottom: '0.75rem' }}>Frequent Topics &amp; Concepts</div>
              {(analytics.frequent_topics || []).length === 0 ? (
                <small className="text-muted">No topic data yet.</small>
              ) : (
                analytics.frequent_topics.map((t, i) => (
                  <div key={i} style={{ marginBottom: '0.5rem' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.82rem' }}>
                      <span>{t.topic}</span>
                      <strong>{t.count}</strong>
                    </div>
                    <div style={{ height: 7, background: 'var(--bg-subtle)', borderRadius: 99, overflow: 'hidden', border: '1px solid var(--border-subtle)' }}>
                      <div
                        style={{
                          width: `${Math.round((t.count / maxTopic) * 100)}%`,
                          height: '100%',
                          background: 'var(--primary)',
                        }}
                      />
                    </div>
                  </div>
                ))
              )}
            </div>

            <div className="card">
              <div className="card-title" style={{ marginBottom: '0.75rem' }}>Most Cited &amp; Viewed Documents</div>
              {(analytics.top_documents || []).length === 0 ? (
                <small className="text-muted">No documents yet.</small>
              ) : (
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Document</th>
                        <th>Citations</th>
                        <th>Views</th>
                      </tr>
                    </thead>
                    <tbody>
                      {analytics.top_documents.map((d) => (
                        <tr key={d.id}>
                          <td>{d.title}</td>
                          <td><span className="badge badge-primary">{d.citation_count}</span></td>
                          <td>{d.view_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>

          <div className="grid-2">
            <div className="card">
              <div className="card-title" style={{ marginBottom: '0.6rem' }}>Frequent Searches &amp; Questions</div>
              {(analytics.frequent_queries || []).length === 0 ? (
                <small className="text-muted">No queries recorded yet.</small>
              ) : (
                analytics.frequent_queries.map((fq, i) => (
                  <div key={i} className="divider-row" style={{ padding: '0.4rem 0', display: 'flex', justifyContent: 'space-between' }}>
                    <span>{fq.query}</span>
                    <span className="badge badge-neutral">{fq.count}</span>
                  </div>
                ))
              )}
            </div>

            <div className="card">
              <div className="card-title" style={{ marginBottom: '0.6rem' }}>Unanswered / Evidence-Gap Questions</div>
              {(analytics.unanswered_questions || []).length === 0 ? (
                <small className="text-success">No evidence gaps recorded.</small>
              ) : (
                analytics.unanswered_questions.map((uq, i) => (
                  <div key={i} className="divider-row" style={{ padding: '0.45rem 0', fontSize: '0.83rem' }}>
                    <strong>{uq.query}</strong>
                    <div className="text-warning" style={{ fontSize: '0.75rem' }}>
                      {uq.source} • {uq.reason}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {tab === 'evaluation' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          {liveMetrics && (
            <div className="grid-4">
              <div className="kpi-card">
                <div>
                  <div className="kpi-value">{((liveMetrics.citation_coverage_rate || 0) * 100).toFixed(0)}%</div>
                  <div className="kpi-label">Live Citation Coverage</div>
                </div>
              </div>
              <div className="kpi-card">
                <div>
                  <div className="kpi-value">{((liveMetrics.avg_groundedness || 0) * 100).toFixed(0)}%</div>
                  <div className="kpi-label">Avg Groundedness</div>
                </div>
              </div>
              <div className="kpi-card">
                <div>
                  <div className="kpi-value">{liveMetrics.avg_response_time_ms || 0} ms</div>
                  <div className="kpi-label">Avg AI Latency</div>
                </div>
              </div>
              <div className="kpi-card">
                <div>
                  <div className="kpi-value">{((liveMetrics.helpful_rate || 0) * 100).toFixed(0)}%</div>
                  <div className="kpi-label">User Helpful Rate ({liveMetrics.feedback_total})</div>
                </div>
              </div>
            </div>
          )}

          <div className="grid-2">
            <div className="card">
              <div className="card-title" style={{ marginBottom: '0.6rem' }}>Run Quality Benchmark</div>
              <div className="form-group">
                <label className="form-label">Run Name</label>
                <input className="input" placeholder="e.g. Hybrid v2 Baseline" value={runName} onChange={(e) => setRunName(e.target.value)} />
              </div>
              <div className="grid-2">
                <div className="form-group">
                  <label className="form-label">System Version Tag</label>
                  <input className="input" value={sysVersion} onChange={(e) => setSysVersion(e.target.value)} />
                </div>
                <div className="form-group">
                  <label className="form-label">Search Mode</label>
                  <select className="select" value={searchMode} onChange={(e) => setSearchMode(e.target.value)}>
                    <option value="hybrid">Hybrid</option>
                    <option value="semantic">Semantic</option>
                    <option value="keyword">Keyword</option>
                  </select>
                </div>
              </div>
              <button className="btn btn-primary" onClick={handleRunEval} disabled={runningEval || testQueries.length === 0}>
                <Play size={14} /> {runningEval ? 'Running Benchmark...' : `Run Evaluation (${testQueries.length} queries)`}
              </button>
            </div>

            <form className="card" onSubmit={handleAddQuery}>
              <div className="card-title" style={{ marginBottom: '0.6rem' }}>Add Evaluation Test Query</div>
              <div className="form-group">
                <input
                  className="input"
                  required
                  placeholder="Test question..."
                  value={newQuery.query}
                  onChange={(e) => setNewQuery({ ...newQuery, query: e.target.value })}
                />
              </div>
              <div className="form-group">
                <input
                  className="input"
                  placeholder="Expected answer summary..."
                  value={newQuery.expected_answer}
                  onChange={(e) => setNewQuery({ ...newQuery, expected_answer: e.target.value })}
                />
              </div>
              <div className="grid-2">
                <input
                  className="input"
                  placeholder="Expected keywords (comma separated)"
                  value={newQuery.expected_keywords}
                  onChange={(e) => setNewQuery({ ...newQuery, expected_keywords: e.target.value })}
                />
                <button className="btn btn-secondary" type="submit">
                  <Plus size={14} /> Add Query
                </button>
              </div>
            </form>
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Evaluation Run History & Version Comparison</span>
              <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center' }}>
                <select className="select" style={{ width: 'auto' }} value={compareA} onChange={(e) => setCompareA(e.target.value)}>
                  <option value="">Run A...</option>
                  {evalRuns.map((r) => <option key={r.id} value={r.id}>{r.run_name} ({r.system_version})</option>)}
                </select>
                <select className="select" style={{ width: 'auto' }} value={compareB} onChange={(e) => setCompareB(e.target.value)}>
                  <option value="">Run B...</option>
                  {evalRuns.map((r) => <option key={r.id} value={r.id}>{r.run_name} ({r.system_version})</option>)}
                </select>
                <button className="btn btn-secondary btn-sm" onClick={handleCompareRuns} disabled={!compareA || !compareB}>
                  Compare Versions
                </button>
              </div>
            </div>

            {compareResult && (
              <div className="surface-subtle" style={{ padding: '0.75rem', marginBottom: '0.85rem' }}>
                <strong>Delta (Run B - Run A):</strong>{' '}
                Score {compareResult.deltas.average_score >= 0 ? '+' : ''}{compareResult.deltas.average_score} •{' '}
                Retrieval {compareResult.deltas.avg_retrieval_score >= 0 ? '+' : ''}{compareResult.deltas.avg_retrieval_score} •{' '}
                Groundedness {compareResult.deltas.avg_groundedness >= 0 ? '+' : ''}{compareResult.deltas.avg_groundedness} •{' '}
                Citation Acc {compareResult.deltas.avg_citation_accuracy >= 0 ? '+' : ''}{compareResult.deltas.avg_citation_accuracy}
              </div>
            )}

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Version</th>
                    <th>Passed</th>
                    <th>Overall Score</th>
                    <th>Retrieval</th>
                    <th>Citation Acc</th>
                    <th>Groundedness</th>
                    <th>Latency</th>
                  </tr>
                </thead>
                <tbody>
                  {evalRuns.map((r) => (
                    <tr key={r.id}>
                      <td><strong>{r.run_name}</strong></td>
                      <td><span className="badge badge-neutral">{r.system_version}</span></td>
                      <td>{r.successful_queries}/{r.total_queries}</td>
                      <td>{(r.average_score * 100).toFixed(1)}%</td>
                      <td>{((r.avg_retrieval_score || 0) * 100).toFixed(1)}%</td>
                      <td>{((r.avg_citation_accuracy || 0) * 100).toFixed(1)}%</td>
                      <td>{((r.avg_groundedness || 0) * 100).toFixed(1)}%</td>
                      <td>{(r.average_response_time || 0).toFixed(2)}s</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {testQueries.length > 0 && (
            <div className="card">
              <div className="card-title" style={{ marginBottom: '0.5rem' }}>Test Queries ({testQueries.length})</div>
              {testQueries.map((tq) => (
                <div key={tq.id} className="divider-row" style={{ display: 'flex', justifyContent: 'space-between', padding: '0.4rem 0' }}>
                  <span>{tq.query}</span>
                  <button
                    className="btn btn-ghost btn-sm"
                    onClick={async () => {
                      await evaluationApi.deleteQuery(tq.id);
                      queryClient.invalidateQueries('eval-queries');
                    }}
                  >
                    <Trash2 size={13} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default AnalyticsEvaluationPage;
