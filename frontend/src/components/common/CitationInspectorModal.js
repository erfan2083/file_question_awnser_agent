import React, { useEffect, useState } from 'react';
import { ExternalLink, FileText, X } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import { documentsApi } from '../../services/api';
import { detectTextDir } from '../../context/LanguageContext';

const CitationInspectorModal = ({ citation, onClose }) => {
  const navigate = useNavigate();
  const [docData, setDocData] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!citation?.document_id) return;
    let active = true;
    setLoading(true);
    documentsApi
      .content(citation.document_id)
      .then((res) => {
        if (active) setDocData(res.data);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [citation]);

  if (!citation) return null;

  const targetPage = citation.page || citation.page_number || 1;
  const pageObj = docData?.pages?.find((p) => p.page_number === targetPage) || docData?.pages?.[0];

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <FileText size={18} color="var(--primary)" />
            <div>
              <strong>{citation.document_title || 'Source Document'}</strong>
              <div className="text-muted" style={{ fontSize: '0.76rem' }}>
                Page {targetPage}
                {citation.section_title ? ` • ${citation.section_title}` : ''}
              </div>
            </div>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="Close">
            <X size={16} />
          </button>
        </div>

        <div className="modal-body">
          <div
            className="highlight-banner"
            style={{
              padding: '0.85rem',
              marginBottom: '1rem',
            }}
          >
            <div className="text-primary-accent" style={{ fontSize: '0.75rem', fontWeight: 700, marginBottom: '0.3rem' }}>
              CITED EXCERPT
            </div>
            <div
              dir={detectTextDir(citation.full_text || citation.snippet)}
              style={{ whiteSpace: 'pre-wrap', fontSize: '0.88rem' }}
            >
              {citation.full_text || citation.snippet}
            </div>
          </div>

          {loading ? (
            <p className="text-muted">Loading full page context...</p>
          ) : pageObj ? (
            <div>
              <div className="text-secondary" style={{ fontSize: '0.78rem', fontWeight: 700, marginBottom: '0.45rem' }}>
                PAGE {pageObj.page_number} CONTEXT
              </div>
              {pageObj.chunks.map((ch) => {
                const isCited =
                  ch.id === citation.chunk_id || ch.index === citation.chunk_index;
                return (
                  <div
                    key={ch.id}
                    dir={detectTextDir(ch.text)}
                    style={{
                      padding: '0.65rem 0.8rem',
                      marginBottom: '0.5rem',
                      borderRadius: '10px',
                      border: isCited ? '2px solid var(--primary)' : '1px solid var(--border)',
                      background: isCited ? 'var(--primary-soft)' : 'var(--bg-elevated)',
                      whiteSpace: 'pre-wrap',
                      fontSize: '0.84rem',
                    }}
                  >
                    {ch.section_title && (
                      <div className="text-muted" style={{ fontSize: '0.72rem', fontWeight: 700, marginBottom: '0.2rem' }}>
                        {ch.section_title}
                      </div>
                    )}
                    {ch.text}
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>

        <div className="modal-footer">
          <button className="btn btn-secondary" onClick={onClose}>
            Close
          </button>
          <button
            className="btn btn-primary"
            onClick={() => {
              const docId = citation.document_id;
              onClose();
              navigate(`/documents/${docId}?page=${targetPage}&chunk=${citation.chunk_index ?? ''}`);
            }}
          >
            <ExternalLink size={15} />
            Open Full Document
          </button>
        </div>
      </div>
    </div>
  );
};

export default CitationInspectorModal;
