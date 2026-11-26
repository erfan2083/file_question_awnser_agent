import React, { useEffect, useState } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { ExternalLink, Search } from 'lucide-react';
import { searchApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { detectTextDir } from '../context/LanguageContext';

const SearchPage = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const { activeWorkspace, collections } = useWorkspace();

  const [query, setQuery] = useState(searchParams.get('q') || '');
  const [mode, setMode] = useState('hybrid');
  const [collectionId, setCollectionId] = useState('');
  const [fileType, setFileType] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [expandedContext, setExpandedContext] = useState({});

  const executeSearch = async (qText) => {
    const q = (qText ?? query).trim();
    if (!q) return;
    setLoading(true);
    try {
      const res = await searchApi.search({
        q,
        mode,
        workspace_id: activeWorkspace?.id,
        collection_id: collectionId || undefined,
        file_type: fileType || undefined,
        date_from: dateFrom || undefined,
        date_to: dateTo || undefined,
      });
      setData(res.data);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    const initialQ = searchParams.get('q');
    if (initialQ && activeWorkspace?.id) {
      setQuery(initialQ);
      executeSearch(initialQ);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeWorkspace?.id]);

  const handleSubmit = (e) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSearchParams({ q: query.trim() });
    executeSearch(query.trim());
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Advanced Knowledge Search</h1>
          <p className="page-subtitle">
            Direct hybrid, semantic, and keyword retrieval with surrounding context inspection
          </p>
        </div>
      </div>

      <form className="card" onSubmit={handleSubmit} style={{ marginBottom: '1rem' }}>
        <div style={{ display: 'flex', gap: '0.6rem', marginBottom: '0.75rem' }}>
          <input
            className="input"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search concepts, phrases, authors, or Persian/English terms..."
          />
          <button className="btn btn-primary" type="submit" disabled={loading}>
            <Search size={15} /> {loading ? 'Searching...' : 'Search'}
          </button>
        </div>

        <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
          <select className="select" style={{ width: 'auto' }} value={mode} onChange={(e) => setMode(e.target.value)}>
            <option value="hybrid">Hybrid (Semantic + Keyword)</option>
            <option value="semantic">Semantic (Vector)</option>
            <option value="keyword">Keyword (BM25)</option>
          </select>

          <select className="select" style={{ width: 'auto' }} value={collectionId} onChange={(e) => setCollectionId(e.target.value)}>
            <option value="">All Collections</option>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>

          <select className="select" style={{ width: 'auto' }} value={fileType} onChange={(e) => setFileType(e.target.value)}>
            <option value="">All File Types</option>
            <option value="pdf">PDF</option>
            <option value="docx">DOCX</option>
            <option value="pptx">PPTX</option>
            <option value="md">Markdown</option>
            <option value="txt">TXT</option>
          </select>

          <input type="date" className="input" style={{ width: 'auto' }} value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} title="From date" />
          <input type="date" className="input" style={{ width: 'auto' }} value={dateTo} onChange={(e) => setDateTo(e.target.value)} title="To date" />
        </div>
      </form>

      {data && (
        <div>
          <div className="text-muted" style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.75rem', fontSize: '0.84rem' }}>
            <span>
              Found <strong>{data.count}</strong> result(s) in {data.response_time_ms} ms (mode: {data.mode})
            </span>
            {data.fallback_notice && <span className="badge badge-warning">{data.fallback_notice}</span>}
          </div>

          {data.results.length === 0 ? (
            <div className="card empty-state">
              <h3>No matching passages found</h3>
              <p>Try switching search mode or broadening your collection/date filters.</p>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              {data.results.map((r) => {
                const isOpen = Boolean(expandedContext[r.chunk_id]);
                return (
                  <div key={r.chunk_id} className="card">
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '0.75rem', marginBottom: '0.5rem' }}>
                      <div>
                        <strong
                          className="text-primary-accent"
                          style={{ cursor: 'pointer', fontSize: '0.96rem' }}
                          onClick={() => navigate(`/documents/${r.document_id}?page=${r.page_number || 1}&chunk=${r.chunk_index}`)}
                        >
                          {r.document_title}
                        </strong>
                        <div className="text-muted" style={{ fontSize: '0.76rem' }}>
                          {r.file_type.toUpperCase()} • Page {r.page_number || 'N/A'}
                          {r.section_title ? ` • ${r.section_title}` : ''}
                          {r.collection_name ? ` • ${r.collection_name}` : ''}
                        </div>
                      </div>
                      <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center' }}>
                        <span className="badge badge-primary">Relevance: {(r.score * 100).toFixed(0)}%</span>
                        <button
                          className="btn btn-secondary btn-sm"
                          onClick={() => navigate(`/documents/${r.document_id}?page=${r.page_number || 1}&chunk=${r.chunk_index}`)}
                        >
                          <ExternalLink size={13} /> Open Page
                        </button>
                      </div>
                    </div>

                    <div dir={detectTextDir(r.text)} style={{ whiteSpace: 'pre-wrap', fontSize: '0.88rem' }}>
                      {isOpen ? r.text : r.highlighted_snippet}
                    </div>

                    <div style={{ marginTop: '0.6rem', display: 'flex', gap: '0.5rem', alignItems: 'center' }}>
                      <button
                        className="btn btn-ghost btn-sm"
                        onClick={() => setExpandedContext((prev) => ({ ...prev, [r.chunk_id]: !isOpen }))}
                      >
                        {isOpen ? 'Hide Original Context' : 'View in Original Context'}
                      </button>
                    </div>

                    {isOpen && (r.surrounding_context?.previous || r.surrounding_context?.next) && (
                      <div className="surface-subtle text-secondary" style={{ marginTop: '0.6rem', padding: '0.75rem', fontSize: '0.8rem' }}>
                        {r.surrounding_context.previous && (
                          <div style={{ marginBottom: '0.45rem' }}>
                            <strong>Previous passage:</strong> {r.surrounding_context.previous}
                          </div>
                        )}
                        {r.surrounding_context.next && (
                          <div>
                            <strong>Following passage:</strong> {r.surrounding_context.next}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default SearchPage;
