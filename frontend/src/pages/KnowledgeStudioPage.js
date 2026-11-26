import React, { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { useNavigate } from 'react-router-dom';
import { BookmarkPlus, ExternalLink, Network, Sparkles } from 'lucide-react';
import { documentsApi, knowledgeApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';

const NODE_COLORS = {
  DOCUMENT: '#f4a553',
  CONCEPT: '#2997ff',
  PERSON: '#ff375f',
  METHOD: '#30d158',
  ALGORITHM: '#bf5af2',
  METRIC_DATE: '#ff9f0a',
  FINDING: '#64d2ff',
  PRO_CON: '#ff6961',
  DEFINITION: '#5e5ce6',
  NOTE: '#ffd60a',
};

const KnowledgeStudioPage = () => {
  const { activeWorkspace, canEdit } = useWorkspace();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [tab, setTab] = useState('entries');
  const [entityType, setEntityType] = useState('');
  const [searchQ, setSearchQ] = useState('');
  const [selectedDocs, setSelectedDocs] = useState([]);
  const [extracting, setExtracting] = useState(false);
  const [selectedNode, setSelectedNode] = useState(null);
  const [zoom, setZoom] = useState(1);

  const { data: readyDocs = [] } = useQuery(
    ['ready-docs', activeWorkspace?.id],
    () =>
      documentsApi
        .list({ workspace_id: activeWorkspace?.id, status: 'READY' })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: entries = [] } = useQuery(
    ['knowledge-entries', activeWorkspace?.id, entityType, searchQ],
    () =>
      knowledgeApi
        .entries({
          workspace_id: activeWorkspace?.id,
          entity_type: entityType || undefined,
          q: searchQ || undefined,
        })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: graphData } = useQuery(
    ['knowledge-graph', activeWorkspace?.id],
    () => knowledgeApi.graph(activeWorkspace?.id).then((res) => res.data),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const handleExtract = async () => {
    if (!activeWorkspace) return;
    setExtracting(true);
    try {
      const res = await knowledgeApi.extract({
        workspace_id: activeWorkspace.id,
        document_ids: selectedDocs.length ? selectedDocs : readyDocs.map((d) => d.id),
      });
      showToast(
        `Extracted ${res.data.entries_created} entities and ${res.data.relations_created} relationships!`,
        'success'
      );
      queryClient.invalidateQueries('knowledge-entries');
      queryClient.invalidateQueries('knowledge-graph');
    } catch (err) {
      showToast(err.response?.data?.error || 'Extraction failed', 'error');
    } finally {
      setExtracting(false);
    }
  };

  const handleToNote = async (entryId) => {
    await knowledgeApi.entryToNote(entryId);
    showToast('Converted knowledge entry into a Note.', 'success');
    queryClient.invalidateQueries('notes');
  };

  // Compute clean circular/force-inspired coordinates for SVG graph
  const layout = useMemo(() => {
    const rawNodes = graphData?.nodes || [];
    const rawEdges = graphData?.edges || [];
    const width = 880;
    const height = 520;
    const cx = width / 2;
    const cy = height / 2;

    const docs = rawNodes.filter((n) => n.node_type === 'DOCUMENT');
    const others = rawNodes.filter((n) => n.node_type !== 'DOCUMENT');

    const pos = {};
    docs.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(1, docs.length);
      const r = docs.length === 1 ? 0 : 120;
      pos[n.id] = { ...n, x: cx + r * Math.cos(angle), y: cy + r * Math.sin(angle) };
    });

    others.forEach((n, idx) => {
      const angle = (2 * Math.PI * idx) / Math.max(1, others.length);
      const r = 190 + (idx % 3) * 34;
      pos[n.id] = { ...n, x: cx + r * Math.cos(angle), y: cy + r * Math.sin(angle) };
    });

    return { width, height, nodes: Object.values(pos), posMap: pos, edges: rawEdges };
  }, [graphData]);

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Knowledge Extraction & Graph</h1>
          <p className="page-subtitle">
            Extract researchers, concepts, methods, algorithms, definitions, and explore visual connections
          </p>
        </div>
        {canEdit && (
          <button className="btn btn-primary" onClick={handleExtract} disabled={extracting || readyDocs.length === 0}>
            <Sparkles size={15} /> {extracting ? 'Extracting...' : 'Extract Knowledge'}
          </button>
        )}
      </div>

      {readyDocs.length > 0 && canEdit && (
        <div className="card" style={{ marginBottom: '1rem', padding: '0.75rem 1rem' }}>
          <div className="form-label" style={{ marginBottom: '0.4rem' }}>
            Target Documents for Extraction (leave empty to extract from all Ready docs)
          </div>
          <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
            {readyDocs.map((d) => {
              const active = selectedDocs.includes(d.id);
              return (
                <button
                  key={d.id}
                  type="button"
                  className={`pill ${active ? 'active' : ''}`}
                  onClick={() =>
                    setSelectedDocs((prev) => (active ? prev.filter((x) => x !== d.id) : [...prev, d.id]))
                  }
                >
                  {d.title}
                </button>
              );
            })}
          </div>
        </div>
      )}

      <div className="tab-bar">
        <button className={`tab-btn ${tab === 'entries' ? 'active' : ''}`} onClick={() => setTab('entries')}>
          Structured Entities ({entries.length})
        </button>
        <button className={`tab-btn ${tab === 'graph' ? 'active' : ''}`} onClick={() => setTab('graph')}>
          <Network size={14} style={{ verticalAlign: 'middle', marginInlineEnd: 4 }} />
          Interactive Knowledge Graph ({graphData?.stats?.total_nodes || 0} nodes)
        </button>
      </div>

      {tab === 'entries' && (
        <div>
          <div className="card" style={{ marginBottom: '1rem', padding: '0.75rem 1rem' }}>
            <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
              <input
                className="input"
                style={{ flex: 2, minWidth: 200 }}
                placeholder="Search extracted entities..."
                value={searchQ}
                onChange={(e) => setSearchQ(e.target.value)}
              />
              <select className="select" style={{ flex: 1, minWidth: 160 }} value={entityType} onChange={(e) => setEntityType(e.target.value)}>
                <option value="">All Entity Types</option>
                <option value="CONCEPT">Concept</option>
                <option value="PERSON">Person / Researcher</option>
                <option value="METHOD">Method / Technique</option>
                <option value="ALGORITHM">Algorithm</option>
                <option value="DEFINITION">Definition</option>
                <option value="FINDING">Key Finding</option>
                <option value="METRIC_DATE">Date / Number / Metric</option>
                <option value="PRO_CON">Advantage / Limitation</option>
              </select>
            </div>
          </div>

          {entries.length === 0 ? (
            <div className="card empty-state">
              <h3>No structured knowledge extracted yet</h3>
              {readyDocs.length === 0 ? (
                <>
                  <p>Upload and index at least one Ready document before extracting entities and relationships.</p>
                  <button
                    className="btn btn-secondary btn-sm"
                    style={{ marginTop: '0.75rem' }}
                    onClick={() => navigate('/documents')}
                  >
                    Manage &amp; Upload Documents
                  </button>
                </>
              ) : (
                <p>Click "Extract Knowledge" above to analyze your documents.</p>
              )}
            </div>
          ) : (
            <div className="grid-3">
              {entries.map((e) => (
                <div key={e.id} className="card" style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
                  <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.4rem' }}>
                      <span
                        className="badge"
                        style={{
                          background: `${NODE_COLORS[e.entity_type] || '#f4a553'}24`,
                          color: NODE_COLORS[e.entity_type] || 'var(--primary)',
                        }}
                      >
                        {e.entity_type}
                      </span>
                      <small className="text-muted">p.{e.page_number || 1}</small>
                    </div>
                    <strong style={{ fontSize: '0.95rem' }}>{e.name}</strong>
                    <p className="text-secondary" style={{ fontSize: '0.82rem', marginTop: '0.35rem' }}>{e.description}</p>
                  </div>
                  <div className="divider-top" style={{ marginTop: '0.75rem', paddingTop: '0.5rem', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <button
                      className="btn btn-ghost btn-sm"
                      onClick={() => navigate(`/documents/${e.document}?page=${e.page_number || 1}`)}
                    >
                      <ExternalLink size={12} /> {e.document_title?.slice(0, 20)}
                    </button>
                    {canEdit && (
                      <button className="btn btn-secondary btn-sm" onClick={() => handleToNote(e.id)}>
                        <BookmarkPlus size={12} /> To Note
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === 'graph' && (
        <div className="split-layout-end">
          <div className="card" style={{ padding: '0.75rem', overflow: 'hidden' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.5rem' }}>
              <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
                {Object.entries(NODE_COLORS).slice(0, 6).map(([k, col]) => (
                  <span key={k} className="badge" style={{ background: `${col}24`, color: col }}>
                    {k}
                  </span>
                ))}
              </div>
              <div style={{ display: 'flex', gap: '0.35rem' }}>
                <button className="btn btn-secondary btn-sm" onClick={() => setZoom((z) => Math.max(0.6, z - 0.15))}>-</button>
                <button className="btn btn-secondary btn-sm" onClick={() => setZoom((z) => Math.min(2, z + 0.15))}>+</button>
              </div>
            </div>

            {layout.nodes.length === 0 ? (
              <div className="empty-state">No graph nodes yet. Upload documents and extract knowledge.</div>
            ) : (
              <svg
                viewBox={`0 0 ${layout.width} ${layout.height}`}
                style={{ width: '100%', height: 500, background: 'var(--bg-subtle)', borderRadius: '12px', border: '1px solid var(--border)' }}
              >
                <g transform={`translate(${(1 - zoom) * 440}, ${(1 - zoom) * 260}) scale(${zoom})`}>
                  {layout.edges.map((edge, idx) => {
                    const s = layout.posMap[edge.source];
                    const t = layout.posMap[edge.target];
                    if (!s || !t) return null;
                    return (
                      <line
                        key={idx}
                        x1={s.x}
                        y1={s.y}
                        x2={t.x}
                        y2={t.y}
                        stroke={edge.type === 'cross_doc' ? 'var(--primary)' : 'var(--border-strong)'}
                        strokeWidth={edge.type === 'cross_doc' ? 2 : 1.2}
                        strokeDasharray={edge.type === 'cross_doc' ? '4 3' : undefined}
                      />
                    );
                  })}
                  {layout.nodes.map((node) => {
                    const color = NODE_COLORS[node.node_type] || '#f4a553';
                    const isSelected = selectedNode?.id === node.id;
                    const radius = node.node_type === 'DOCUMENT' ? 16 : 11;
                    return (
                      <g
                        key={node.id}
                        style={{ cursor: 'pointer' }}
                        onClick={() => setSelectedNode(node)}
                      >
                        <circle
                          cx={node.x}
                          cy={node.y}
                          r={radius}
                          fill={color}
                          stroke={isSelected ? 'var(--text-primary)' : 'var(--bg-surface)'}
                          strokeWidth={isSelected ? 3 : 2}
                        />
                        <text
                          x={node.x}
                          y={node.y + radius + 12}
                          textAnchor="middle"
                          fontSize="10"
                          fill="var(--text-primary)"
                          fontWeight={node.node_type === 'DOCUMENT' ? '700' : '500'}
                        >
                          {(node.label || '').slice(0, 20)}
                        </text>
                      </g>
                    );
                  })}
                </g>
              </svg>
            )}
          </div>

          <div className="card">
            <div className="card-title" style={{ marginBottom: '0.6rem' }}>Node Inspector</div>
            {!selectedNode ? (
              <p className="text-muted" style={{ fontSize: '0.84rem' }}>
                Click any node on the graph to inspect its type, summary, and linked source documents.
              </p>
            ) : (
              <div>
                <span className="badge badge-primary" style={{ marginBottom: '0.45rem' }}>
                  {selectedNode.node_type}
                </span>
                <h3 style={{ fontSize: '1rem', marginBottom: '0.4rem' }}>{selectedNode.label}</h3>
                {selectedNode.subtitle && (
                  <p className="text-secondary" style={{ fontSize: '0.83rem', marginBottom: '0.75rem' }}>
                    {selectedNode.subtitle}
                  </p>
                )}
                {selectedNode.document_id && (
                  <button
                    className="btn btn-primary btn-sm"
                    onClick={() =>
                      navigate(`/documents/${selectedNode.document_id}?page=${selectedNode.page_number || 1}`)
                    }
                  >
                    <ExternalLink size={13} /> Open Source Document
                  </button>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export default KnowledgeStudioPage;
