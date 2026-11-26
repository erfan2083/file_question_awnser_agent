import React, { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  CheckCircle,
  GitBranch,
  History,
  MessageSquarePlus,
  Network,
  Sparkles,
  Upload,
} from 'lucide-react';
import { documentsApi, knowledgeApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';
import { detectTextDir } from '../context/LanguageContext';

const DocumentDetailPage = () => {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { activeWorkspace, canEdit, refreshWorkspaces } = useWorkspace();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const initialPage = Number(searchParams.get('page')) || 1;
  const highlightChunk = searchParams.get('chunk');

  const [tab, setTab] = useState('viewer');
  const [activePage, setActivePage] = useState(initialPage);
  const [utilityOutput, setUtilityOutput] = useState(null);
  const [utilityLoading, setUtilityLoading] = useState(false);

  // Version upload & diff
  const [newVersionFile, setNewVersionFile] = useState(null);
  const [changeNote, setChangeNote] = useState('');
  const [diffResult, setDiffResult] = useState(null);
  const [v1, setV1] = useState('');
  const [v2, setV2] = useState('');

  // Comments
  const [commentText, setCommentText] = useState('');
  const [replyParentId, setReplyParentId] = useState(null);

  useEffect(() => {
    if (initialPage) setActivePage(initialPage);
  }, [initialPage]);

  const { data: contentData, isLoading } = useQuery(
    ['doc-content', id],
    () => documentsApi.content(id).then((res) => res.data),
    { enabled: Boolean(id) }
  );

  const { data: comments = [], refetch: refetchComments } = useQuery(
    ['doc-comments', id],
    () => documentsApi.comments(id).then((res) => res.data),
    { enabled: Boolean(id) }
  );

  const { data: docKnowledge = [] } = useQuery(
    ['doc-knowledge', id],
    () =>
      knowledgeApi
        .entries({ document_id: id })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(id) }
  );

  if (isLoading || !contentData) {
    return <div className="card">Loading document viewer...</div>;
  }

  const { document: doc, outline, pages, versions } = contentData;
  const currentPageObj = pages.find((p) => p.page_number === activePage) || pages[0];

  const handleUtility = async (action) => {
    setUtilityLoading(true);
    try {
      const res = await documentsApi.utility(doc.id, action);
      setUtilityOutput(res.data);
    } catch (err) {
      showToast(err.response?.data?.error || 'Utility failed', 'error');
    } finally {
      setUtilityLoading(false);
    }
  };

  const handleUploadVersion = async (e) => {
    e.preventDefault();
    if (!newVersionFile) return;
    const formData = new FormData();
    formData.append('file', newVersionFile);
    formData.append('change_note', changeNote);
    try {
      await documentsApi.uploadVersion(doc.id, formData);
      showToast('New version uploaded & indexed.', 'success');
      setNewVersionFile(null);
      setChangeNote('');
      queryClient.invalidateQueries(['doc-content', id]);
      queryClient.invalidateQueries('documents');
      queryClient.invalidateQueries('dashboard');
      refreshWorkspaces?.();
    } catch (err) {
      showToast(err.response?.data?.error || 'Version upload failed', 'error');
    }
  };

  const handleCompareVersions = async () => {
    try {
      const res = await documentsApi.compareVersions(doc.id, v1 || undefined, v2 || undefined);
      setDiffResult(res.data);
    } catch (err) {
      showToast(err.response?.data?.error || 'Need at least 2 versions to compare', 'warning');
    }
  };

  const handleAddComment = async (e) => {
    e.preventDefault();
    if (!commentText.trim()) return;
    try {
      await documentsApi.addComment(doc.id, {
        content: commentText,
        page_number: activePage,
        parent: replyParentId,
      });
      setCommentText('');
      setReplyParentId(null);
      refetchComments();
    } catch {
      showToast('Failed to add comment.', 'error');
    }
  };

  const handleResolveComment = async (comment) => {
    await documentsApi.updateComment(comment.id, { is_resolved: !comment.is_resolved });
    refetchComments();
  };

  const handleExtractKnowledge = async () => {
    try {
      const res = await knowledgeApi.extract({
        workspace_id: activeWorkspace?.id,
        document_ids: [doc.id],
      });
      showToast(`Extracted ${res.data.entries_created} knowledge entries.`, 'success');
      queryClient.invalidateQueries(['doc-knowledge', id]);
    } catch (err) {
      showToast(err.response?.data?.error || 'Extraction failed', 'error');
    }
  };

  return (
    <div>
      <div className="page-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.75rem' }}>
          <button className="icon-btn" onClick={() => navigate('/documents')}>
            <ArrowLeft size={16} />
          </button>
          <div>
            <h1 className="page-title">{doc.title}</h1>
            <p className="page-subtitle">
              {doc.file_type.toUpperCase()} • {doc.num_pages} page(s) • {doc.num_chunks} chunks • v
              {doc.current_version} • {doc.status}
            </p>
          </div>
        </div>
        <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => navigate(`/chat?docs=${doc.id}`)}
          >
            Ask AI about this doc
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => handleUtility('summarize')}
            disabled={utilityLoading || doc.status !== 'READY'}
          >
            <Sparkles size={14} /> Summarize
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => handleUtility('translate')}
            disabled={utilityLoading || doc.status !== 'READY'}
          >
            Translate
          </button>
          <button
            className="btn btn-secondary btn-sm"
            onClick={() => handleUtility('checklist')}
            disabled={utilityLoading || doc.status !== 'READY'}
          >
            Checklist
          </button>
        </div>
      </div>

      {utilityOutput && (
        <div className="card highlight-banner" style={{ marginBottom: '1rem' }}>
          <div className="card-header">
            <strong>Quick {utilityOutput.action?.toUpperCase()}</strong>
            <button className="btn btn-ghost btn-sm" onClick={() => setUtilityOutput(null)}>Dismiss</button>
          </div>
          <div dir={detectTextDir(utilityOutput.answer)} style={{ whiteSpace: 'pre-wrap' }}>
            {utilityOutput.answer}
          </div>
        </div>
      )}

      <div className="tab-bar">
        <button className={`tab-btn ${tab === 'viewer' ? 'active' : ''}`} onClick={() => setTab('viewer')}>
          Document Viewer
        </button>
        <button className={`tab-btn ${tab === 'versions' ? 'active' : ''}`} onClick={() => setTab('versions')}>
          <History size={14} style={{ verticalAlign: 'middle', marginInlineEnd: 4 }} />
          Versions ({versions.length})
        </button>
        <button className={`tab-btn ${tab === 'knowledge' ? 'active' : ''}`} onClick={() => setTab('knowledge')}>
          <Network size={14} style={{ verticalAlign: 'middle', marginInlineEnd: 4 }} />
          Extracted Knowledge ({docKnowledge.length})
        </button>
        <button className={`tab-btn ${tab === 'comments' ? 'active' : ''}`} onClick={() => setTab('comments')}>
          <MessageSquarePlus size={14} style={{ verticalAlign: 'middle', marginInlineEnd: 4 }} />
          Comments ({comments.length})
        </button>
      </div>

      {tab === 'viewer' && (
        <div className="split-layout">
          <div className="card" style={{ maxHeight: '72vh', overflowY: 'auto' }}>
            <div className="card-title" style={{ marginBottom: '0.6rem' }}>Pages &amp; Outline</div>
            {outline.length > 0 && (
              <div style={{ marginBottom: '0.85rem' }}>
                {outline.map((item, idx) => (
                  <div
                    key={idx}
                    onClick={() => setActivePage(item.page || 1)}
                    className={`selectable-item ${activePage === item.page ? 'active' : ''}`}
                    style={{
                      padding: '0.32rem 0.5rem',
                      paddingInlineStart: `${(item.level || 1) * 0.55}rem`,
                      fontSize: '0.8rem',
                      color: activePage === item.page ? 'var(--primary)' : 'var(--text-secondary)',
                    }}
                  >
                    {item.title} (p.{item.page})
                  </div>
                ))}
              </div>
            )}
            <div className="form-label" style={{ marginBottom: '0.4rem' }}>Jump to Page</div>
            <div style={{ display: 'flex', gap: '0.3rem', flexWrap: 'wrap' }}>
              {pages.map((p) => (
                <button
                  key={p.page_number}
                  className={`pill ${activePage === p.page_number ? 'active' : ''}`}
                  onClick={() => setActivePage(p.page_number)}
                >
                  {p.page_number}
                </button>
              ))}
            </div>
          </div>

          <div className="card" style={{ maxHeight: '72vh', overflowY: 'auto' }}>
            {currentPageObj ? (
              <>
                <div className="card-header">
                  <strong>Page {currentPageObj.page_number}</strong>
                  <span className="badge badge-neutral">
                    {currentPageObj.sections.join(' • ') || 'Content'}
                  </span>
                </div>
                {currentPageObj.chunks.map((ch) => {
                  const isHighlighted =
                    highlightChunk !== null &&
                    highlightChunk !== '' &&
                    Number(highlightChunk) === ch.index;
                  return (
                    <div
                      key={ch.id}
                      dir={detectTextDir(ch.text)}
                      style={{
                        padding: '0.8rem',
                        marginBottom: '0.65rem',
                        borderRadius: '10px',
                        border: isHighlighted ? '2px solid var(--primary)' : '1px solid var(--border)',
                        background: isHighlighted ? 'var(--primary-soft)' : 'var(--bg-elevated)',
                        whiteSpace: 'pre-wrap',
                      }}
                    >
                      <div className="text-muted" style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.72rem', marginBottom: '0.25rem' }}>
                        <span>{ch.section_title || `Chunk #${ch.index + 1}`}</span>
                        <span>{ch.chunk_type}</span>
                      </div>
                      {ch.text}
                    </div>
                  );
                })}
              </>
            ) : (
              <div className="empty-state">No extracted content available for this document yet.</div>
            )}
          </div>
        </div>
      )}

      {tab === 'versions' && (
        <div className="grid-2">
          <div className="card">
            <div className="card-header">
              <span className="card-title">Version History</span>
            </div>
            {versions.map((ver) => (
              <div key={ver.id} className="divider-row" style={{ padding: '0.6rem 0' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                  <strong>Version {ver.version_number}</strong>
                  <span className="badge badge-neutral">{ver.num_chunks} chunks • {ver.num_pages}p</span>
                </div>
                <div className="text-secondary" style={{ fontSize: '0.8rem' }}>{ver.change_note}</div>
                <div className="text-muted" style={{ fontSize: '0.73rem' }}>
                  {ver.uploaded_by_name} • {new Date(ver.created_at).toLocaleString()}
                </div>
              </div>
            ))}

            {canEdit && (
              <form onSubmit={handleUploadVersion} className="divider-top" style={{ marginTop: '1rem', paddingTop: '0.8rem' }}>
                <div className="form-label">Upload New Version</div>
                <input
                  type="file"
                  accept=".pdf,.docx,.pptx,.txt,.md,.jpg,.jpeg,.png"
                  className="input"
                  style={{ marginTop: '0.35rem', marginBottom: '0.5rem' }}
                  onChange={(e) => setNewVersionFile(e.target.files[0])}
                />
                <input
                  className="input"
                  placeholder="Change note (e.g. Updated section 3 metrics)"
                  value={changeNote}
                  onChange={(e) => setChangeNote(e.target.value)}
                  style={{ marginBottom: '0.5rem' }}
                />
                <button className="btn btn-primary btn-sm" disabled={!newVersionFile}>
                  <Upload size={14} /> Upload v{doc.current_version + 1}
                </button>
              </form>
            )}
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Compare Document Versions</span>
              <button className="btn btn-secondary btn-sm" onClick={handleCompareVersions}>
                <GitBranch size={14} /> Run Diff
              </button>
            </div>
            <div className="grid-2" style={{ marginBottom: '0.75rem' }}>
              <select className="select" value={v1} onChange={(e) => setV1(e.target.value)}>
                <option value="">Base Version (Previous)</option>
                {versions.map((v) => (
                  <option key={v.id} value={v.version_number}>v{v.version_number}</option>
                ))}
              </select>
              <select className="select" value={v2} onChange={(e) => setV2(e.target.value)}>
                <option value="">Target Version (Latest)</option>
                {versions.map((v) => (
                  <option key={v.id} value={v.version_number}>v{v.version_number}</option>
                ))}
              </select>
            </div>
            {diffResult ? (
              <div>
                <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.6rem' }}>
                  <span className="badge badge-info">Similarity: {(diffResult.similarity_ratio * 100).toFixed(1)}%</span>
                  <span className="badge badge-success">+{diffResult.added_lines} lines</span>
                  <span className="badge badge-danger">-{diffResult.removed_lines} lines</span>
                </div>
                <div className="surface-subtle" style={{ maxHeight: 340, overflowY: 'auto' }}>
                  {diffResult.diff.length === 0 ? (
                    <div className="text-muted" style={{ padding: '0.8rem' }}>Versions have identical extracted text.</div>
                  ) : (
                    diffResult.diff.map((line, i) => (
                      <div
                        key={i}
                        className={`diff-line ${
                          line.startsWith('+') && !line.startsWith('+++')
                            ? 'diff-add'
                            : line.startsWith('-') && !line.startsWith('---')
                            ? 'diff-del'
                            : line.startsWith('@@')
                            ? 'diff-hdr'
                            : ''
                        }`}
                      >
                        {line}
                      </div>
                    ))
                  )}
                </div>
              </div>
            ) : (
              <div className="text-muted" style={{ fontSize: '0.84rem' }}>
                Select two versions and click Run Diff to inspect exact line-by-line changes.
              </div>
            )}
          </div>
        </div>
      )}

      {tab === 'knowledge' && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">Structured Knowledge Extracted from {doc.title}</span>
            {canEdit && (
              <button className="btn btn-primary btn-sm" onClick={handleExtractKnowledge}>
                <Network size={14} /> Extract Knowledge
              </button>
            )}
          </div>
          {docKnowledge.length === 0 ? (
            <div className="empty-state">No structured knowledge extracted yet. Click Extract Knowledge above.</div>
          ) : (
            <div className="grid-2">
              {docKnowledge.map((entry) => (
                <div key={entry.id} className="surface-subtle" style={{ padding: '0.75rem' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.3rem' }}>
                    <span className="badge badge-primary">{entry.entity_type}</span>
                    <small className="text-muted">Page {entry.page_number || 'N/A'}</small>
                  </div>
                  <strong>{entry.name}</strong>
                  <p className="text-secondary" style={{ fontSize: '0.82rem', marginTop: '0.25rem' }}>
                    {entry.description}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === 'comments' && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">Team Discussion &amp; Annotations</span>
          </div>
          <form onSubmit={handleAddComment} style={{ marginBottom: '1rem' }}>
            {replyParentId && (
              <div className="text-primary-accent" style={{ marginBottom: '0.4rem', fontSize: '0.8rem' }}>
                Replying to comment #{replyParentId}{' '}
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setReplyParentId(null)}>
                  Cancel
                </button>
              </div>
            )}
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <input
                className="input"
                placeholder={`Add comment on Page ${activePage}...`}
                value={commentText}
                onChange={(e) => setCommentText(e.target.value)}
              />
              <button className="btn btn-primary" type="submit">Post</button>
            </div>
          </form>

          {comments.length === 0 ? (
            <div className="empty-state">No comments yet. Start a discussion about this document.</div>
          ) : (
            comments.map((c) => (
              <div
                key={c.id}
                className="surface-subtle"
                style={{
                  padding: '0.75rem',
                  marginBottom: '0.65rem',
                  opacity: c.is_resolved ? 0.65 : 1,
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '0.25rem' }}>
                  <div>
                    <strong>{c.author_name}</strong>{' '}
                    {c.page_number && <span className="badge badge-neutral">Page {c.page_number}</span>}
                  </div>
                  <div style={{ display: 'flex', gap: '0.35rem' }}>
                    <button className="btn btn-ghost btn-sm" onClick={() => setReplyParentId(c.id)}>Reply</button>
                    <button className="btn btn-ghost btn-sm" onClick={() => handleResolveComment(c)}>
                      <CheckCircle size={13} /> {c.is_resolved ? 'Reopen' : 'Resolve'}
                    </button>
                  </div>
                </div>
                <div dir={detectTextDir(c.content)}>{c.content}</div>
                {(c.replies || []).map((rep) => (
                  <div
                    key={rep.id}
                    style={{
                      marginTop: '0.5rem',
                      marginInlineStart: '1.25rem',
                      padding: '0.5rem',
                      background: 'var(--bg-surface)',
                      border: '1px solid var(--border-subtle)',
                      borderRadius: '8px',
                      fontSize: '0.84rem',
                    }}
                  >
                    <strong>{rep.author_name}</strong>: {rep.content}
                  </div>
                ))}
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
};

export default DocumentDetailPage;
