import React, { useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { useNavigate } from 'react-router-dom';
import {
  Copy,
  Edit3,
  Eye,
  FolderPlus,
  GitCompare,
  Network,
  RefreshCw,
  Tag as TagIcon,
  Trash2,
  Upload,
} from 'lucide-react';
import { documentsApi, knowledgeApi, workspacesApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';

const STATUS_BADGE = {
  READY: 'badge-success',
  PROCESSING: 'badge-warning',
  UPLOADED: 'badge-info',
  FAILED: 'badge-danger',
};

const DocumentsPage = () => {
  const { activeWorkspace, collections, canEdit, refreshCollections, refreshWorkspaces } = useWorkspace();
  const { showToast } = useToast();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const [selectedCollection, setSelectedCollection] = useState('');
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [selectedIds, setSelectedIds] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [newColName, setNewColName] = useState('');
  const [newTagName, setNewTagName] = useState('');
  const [editingDoc, setEditingDoc] = useState(null);

  const { data: documents = [], isLoading } = useQuery(
    ['documents', activeWorkspace?.id, selectedCollection, search, statusFilter, typeFilter],
    () =>
      documentsApi
        .list({
          workspace_id: activeWorkspace?.id,
          collection_id: selectedCollection || undefined,
          search: search || undefined,
          status: statusFilter || undefined,
          file_type: typeFilter || undefined,
        })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    {
      enabled: Boolean(activeWorkspace?.id),
      refetchInterval: (data) =>
        Array.isArray(data) && data.some((d) => ['UPLOADED', 'PROCESSING'].includes(d.status))
          ? 2500
          : false,
    }
  );

  const { data: tags = [] } = useQuery(
    ['tags', activeWorkspace?.id],
    () =>
      documentsApi
        .listTags({ workspace_id: activeWorkspace?.id })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const handleUploadFiles = async (fileList) => {
    const files = Array.from(fileList || []);
    if (!files.length || !activeWorkspace) return;
    const formData = new FormData();
    files.forEach((f) => formData.append('files', f));
    formData.append('workspace_id', activeWorkspace.id);
    if (selectedCollection && selectedCollection !== 'none') {
      formData.append('collection_id', selectedCollection);
    }

    setUploading(true);
    try {
      const res = await documentsApi.upload(formData);
      showToast(`Uploaded ${res.data.count || 1} document(s).`, 'success');
      queryClient.invalidateQueries('documents');
      queryClient.invalidateQueries('dashboard');
      refreshWorkspaces();
      refreshCollections();
    } catch (err) {
      const data = err.response?.data;
      const filesErr = Array.isArray(data?.files)
        ? data.files[0]
        : data?.files && typeof data.files === 'object'
        ? Object.values(data.files).flat()[0]
        : null;
      const detail = filesErr || data?.file?.[0] || data?.error || data?.detail || 'Upload failed';
      showToast(String(detail), 'error');
    } finally {
      setUploading(false);
    }
  };

  const handleCreateCollection = async (e) => {
    e.preventDefault();
    if (!newColName.trim() || !activeWorkspace) return;
    try {
      await workspacesApi.createCollection(activeWorkspace.id, { name: newColName.trim() });
      setNewColName('');
      refreshCollections();
      refreshWorkspaces();
      showToast('Collection created.', 'success');
    } catch (err) {
      const msg =
        err.response?.data?.error ||
        err.response?.data?.name?.[0] ||
        'Could not create collection.';
      showToast(String(msg), 'error');
    }
  };

  const handleCreateTag = async (e) => {
    e.preventDefault();
    if (!newTagName.trim() || !activeWorkspace) return;
    try {
      await documentsApi.createTag({ workspace: activeWorkspace.id, name: newTagName.trim() });
      setNewTagName('');
      queryClient.invalidateQueries('tags');
    } catch {
      showToast('Could not create tag.', 'error');
    }
  };

  const handleDeleteDoc = async (doc) => {
    try {
      await documentsApi.delete(doc.id);
      showToast(`Deleted "${doc.title}"`, 'success');
      queryClient.invalidateQueries('documents');
      queryClient.invalidateQueries('dashboard');
      refreshWorkspaces();
      refreshCollections();
    } catch {
      showToast('Delete failed.', 'error');
    }
  };

  const handleReprocess = async (doc) => {
    try {
      await documentsApi.reprocess(doc.id, doc.status === 'READY');
      showToast('Reprocessing triggered.', 'info');
      queryClient.invalidateQueries('documents');
      refreshWorkspaces();
    } catch (err) {
      showToast(err.response?.data?.error || 'Reprocess failed', 'error');
    }
  };

  const handleSaveEdit = async (e) => {
    e.preventDefault();
    if (!editingDoc) return;
    try {
      await documentsApi.update(editingDoc.id, {
        title: editingDoc.title,
        description: editingDoc.description,
        category: editingDoc.category,
        collection: editingDoc.collection || null,
        tag_ids: editingDoc.tag_ids || [],
      });
      setEditingDoc(null);
      queryClient.invalidateQueries('documents');
      refreshCollections();
      refreshWorkspaces();
      showToast('Document updated.', 'success');
    } catch {
      showToast('Update failed.', 'error');
    }
  };

  const handleExtractSelected = async () => {
    if (!selectedIds.length || !activeWorkspace) return;
    try {
      const res = await knowledgeApi.extract({
        workspace_id: activeWorkspace.id,
        document_ids: selectedIds,
      });
      showToast(`Extracted ${res.data.entries_created} knowledge entries!`, 'success');
      navigate('/knowledge');
    } catch (err) {
      showToast(err.response?.data?.error || 'Extraction failed', 'error');
    }
  };

  const toggleSelect = (id) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Documents & Collections</h1>
          <p className="page-subtitle">
            Upload PDF, DOCX, PPTX, TXT, Markdown, and scanned images • Detect duplicates & manage versions
          </p>
        </div>
        {selectedIds.length > 0 && (
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            {selectedIds.length >= 2 && (
              <button
                className="btn btn-primary btn-sm"
                onClick={() => navigate(`/compare?docs=${selectedIds.join(',')}`)}
              >
                <GitCompare size={14} /> Compare ({selectedIds.length})
              </button>
            )}
            <button className="btn btn-secondary btn-sm" onClick={handleExtractSelected}>
              <Network size={14} /> Extract Knowledge ({selectedIds.length})
            </button>
            <button
              className="btn btn-secondary btn-sm"
              onClick={() => navigate(`/chat?docs=${selectedIds.join(',')}`)}
            >
              Chat with Selected
            </button>
          </div>
        )}
      </div>

      <div className="split-layout">
        {/* Left Collections & Tags Column */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          <div className="card">
            <div className="card-header">
              <span className="card-title">Collections</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.25rem' }}>
              <button
                className={`pill ${selectedCollection === '' ? 'active' : ''}`}
                style={{ justifyContent: 'space-between', borderRadius: '8px' }}
                onClick={() => setSelectedCollection('')}
              >
                All Documents
              </button>
              {collections.map((c) => (
                <button
                  key={c.id}
                  className={`pill ${String(selectedCollection) === String(c.id) ? 'active' : ''}`}
                  style={{ justifyContent: 'space-between', borderRadius: '8px' }}
                  onClick={() => setSelectedCollection(String(c.id))}
                >
                  <span>{c.name}</span>
                  <span>{c.document_count}</span>
                </button>
              ))}
            </div>
            {canEdit && (
              <form onSubmit={handleCreateCollection} style={{ display: 'flex', gap: '0.35rem', marginTop: '0.75rem' }}>
                <input
                  className="input"
                  placeholder="New collection..."
                  value={newColName}
                  onChange={(e) => setNewColName(e.target.value)}
                />
                <button className="btn btn-secondary btn-sm" type="submit" title="Add Collection">
                  <FolderPlus size={14} />
                </button>
              </form>
            )}
          </div>

          <div className="card">
            <div className="card-header">
              <span className="card-title">Tags</span>
            </div>
            <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
              {tags.length === 0 ? (
                <small className="text-muted">No tags yet</small>
              ) : (
                tags.map((t) => (
                  <span key={t.id} className="badge badge-primary">
                    <TagIcon size={11} /> {t.name}
                  </span>
                ))
              )}
            </div>
            {canEdit && (
              <form onSubmit={handleCreateTag} style={{ display: 'flex', gap: '0.35rem', marginTop: '0.75rem' }}>
                <input
                  className="input"
                  placeholder="New tag..."
                  value={newTagName}
                  onChange={(e) => setNewTagName(e.target.value)}
                />
                <button className="btn btn-secondary btn-sm" type="submit">+</button>
              </form>
            )}
          </div>
        </div>

        {/* Right Main Document Area */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', minWidth: 0 }}>
          {canEdit && (
            <div
              className="dropzone"
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                handleUploadFiles(e.dataTransfer.files);
              }}
            >
              <input
                type="file"
                id="docs-page-upload"
                multiple
                accept=".pdf,.docx,.pptx,.txt,.md,.jpg,.jpeg,.png"
                style={{ display: 'none' }}
                onChange={(e) => handleUploadFiles(e.target.files)}
              />
              <label htmlFor="docs-page-upload" style={{ cursor: 'pointer', display: 'block' }}>
                <Upload size={24} color="var(--primary)" style={{ marginBottom: '0.35rem' }} />
                <div>
                  <strong>{uploading ? 'Uploading & Indexing...' : 'Drag & Drop multiple files or click to upload'}</strong>
                </div>
                <small className="text-muted">Supports PDF, DOCX, PPTX, TXT, Markdown, JPG, PNG</small>
              </label>
            </div>
          )}

          {/* Filter Toolbar */}
          <div className="card" style={{ padding: '0.75rem 1rem' }}>
            <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap' }}>
              <input
                className="input"
                style={{ flex: 2, minWidth: 180 }}
                placeholder="Search title, description, or category..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
              <select className="select" style={{ flex: 1, minWidth: 130 }} value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
                <option value="">All Statuses</option>
                <option value="UPLOADED">Pending</option>
                <option value="PROCESSING">Processing</option>
                <option value="READY">Ready</option>
                <option value="FAILED">Failed</option>
              </select>
              <select className="select" style={{ flex: 1, minWidth: 130 }} value={typeFilter} onChange={(e) => setTypeFilter(e.target.value)}>
                <option value="">All Types</option>
                <option value="pdf">PDF</option>
                <option value="docx">DOCX</option>
                <option value="pptx">PPTX</option>
                <option value="md">Markdown</option>
                <option value="txt">TXT</option>
                <option value="png">Images</option>
              </select>
            </div>
          </div>

          {/* Documents Table */}
          <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
            {isLoading ? (
              <div style={{ padding: '1.5rem' }}>Loading documents...</div>
            ) : documents.length === 0 ? (
              <div className="empty-state">
                <h3>No documents match your filter</h3>
                <p>Upload files above to start building your knowledge base.</p>
              </div>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th style={{ width: 32 }}></th>
                      <th>Document</th>
                      <th>Type / Size</th>
                      <th>Status</th>
                      <th>Tags & Collection</th>
                      <th>Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {documents.map((doc) => (
                      <tr key={doc.id}>
                        <td>
                          <input
                            type="checkbox"
                            checked={selectedIds.includes(doc.id)}
                            onChange={() => toggleSelect(doc.id)}
                          />
                        </td>
                        <td>
                          <div
                            className="text-primary-accent"
                            style={{ fontWeight: 600, cursor: 'pointer' }}
                            onClick={() => navigate(`/documents/${doc.id}`)}
                          >
                            {doc.title}
                          </div>
                          {doc.description && (
                            <div className="text-muted" style={{ fontSize: '0.76rem' }}>{doc.description}</div>
                          )}
                          {doc.is_duplicate && (
                            <span className="badge badge-warning" style={{ marginTop: 4 }}>
                              <Copy size={11} /> Duplicate of {doc.duplicate_of_title || 'existing file'}
                            </span>
                          )}
                          {doc.doc_metadata?.injection_warning && (
                            <span className="badge badge-danger" style={{ marginTop: 4, marginInlineStart: 4 }}>
                              Prompt-injection pattern flagged
                            </span>
                          )}
                        </td>
                        <td>
                          <span className="badge badge-neutral">{doc.file_type.toUpperCase()}</span>
                          <div className="text-muted" style={{ fontSize: '0.75rem', marginTop: 3 }}>
                            {(doc.file_size / 1024).toFixed(1)} KB • {doc.num_pages}p • v{doc.current_version}
                          </div>
                        </td>
                        <td>
                          <span className={`badge ${STATUS_BADGE[doc.status] || 'badge-neutral'}`}>
                            {doc.status}
                          </span>
                          <div className="text-muted" style={{ fontSize: '0.74rem', marginTop: 3 }}>
                            {doc.num_chunks} chunks
                          </div>
                          {doc.error_message && (
                            <div className="text-danger" style={{ fontSize: '0.72rem', maxWidth: 180 }}>
                              {doc.error_message}
                            </div>
                          )}
                        </td>
                        <td>
                          {doc.collection_name && (
                            <div style={{ fontSize: '0.78rem', fontWeight: 600 }}>{doc.collection_name}</div>
                          )}
                          <div style={{ display: 'flex', gap: '0.25rem', flexWrap: 'wrap', marginTop: 3 }}>
                            {(doc.tags || []).map((t) => (
                              <span key={t.id} className="badge badge-primary">{t.name}</span>
                            ))}
                          </div>
                        </td>
                        <td>
                          <div style={{ display: 'flex', gap: '0.3rem', flexWrap: 'wrap' }}>
                            <button
                              className="icon-btn"
                              title="Open Document Viewer"
                              onClick={() => navigate(`/documents/${doc.id}`)}
                            >
                              <Eye size={14} />
                            </button>
                            {canEdit && (
                              <>
                                <button
                                  className="icon-btn"
                                  title="Edit Metadata"
                                  onClick={() =>
                                    setEditingDoc({
                                      ...doc,
                                      tag_ids: (doc.tags || []).map((t) => t.id),
                                    })
                                  }
                                >
                                  <Edit3 size={14} />
                                </button>
                                {(doc.status === 'FAILED' || doc.status === 'READY') && (
                                  <button
                                    className="icon-btn"
                                    title="Reprocess"
                                    onClick={() => handleReprocess(doc)}
                                  >
                                    <RefreshCw size={14} />
                                  </button>
                                )}
                                <button
                                  className="icon-btn"
                                  title="Delete"
                                  onClick={() => handleDeleteDoc(doc)}
                                >
                                  <Trash2 size={14} color="var(--danger)" />
                                </button>
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Edit Metadata Modal */}
      {editingDoc && (
        <div className="modal-backdrop" onClick={() => setEditingDoc(null)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <strong>Edit Document</strong>
              <button className="icon-btn" onClick={() => setEditingDoc(null)}>×</button>
            </div>
            <form onSubmit={handleSaveEdit}>
              <div className="modal-body">
                <div className="form-group">
                  <label className="form-label">Title</label>
                  <input
                    className="input"
                    required
                    value={editingDoc.title}
                    onChange={(e) => setEditingDoc({ ...editingDoc, title: e.target.value })}
                  />
                </div>
                <div className="form-group">
                  <label className="form-label">Description</label>
                  <textarea
                    className="textarea"
                    rows={2}
                    value={editingDoc.description || ''}
                    onChange={(e) => setEditingDoc({ ...editingDoc, description: e.target.value })}
                  />
                </div>
                <div className="grid-2">
                  <div className="form-group">
                    <label className="form-label">Category</label>
                    <input
                      className="input"
                      value={editingDoc.category || ''}
                      onChange={(e) => setEditingDoc({ ...editingDoc, category: e.target.value })}
                    />
                  </div>
                  <div className="form-group">
                    <label className="form-label">Collection</label>
                    <select
                      className="select"
                      value={editingDoc.collection || ''}
                      onChange={(e) =>
                        setEditingDoc({
                          ...editingDoc,
                          collection: e.target.value ? Number(e.target.value) : null,
                        })
                      }
                    >
                      <option value="">None</option>
                      {collections.map((c) => (
                        <option key={c.id} value={c.id}>{c.name}</option>
                      ))}
                    </select>
                  </div>
                </div>
                {tags.length > 0 && (
                  <div className="form-group">
                    <label className="form-label">Tags</label>
                    <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                      {tags.map((t) => {
                        const active = (editingDoc.tag_ids || []).includes(t.id);
                        return (
                          <button
                            type="button"
                            key={t.id}
                            className={`pill ${active ? 'active' : ''}`}
                            onClick={() => {
                              const curr = editingDoc.tag_ids || [];
                              setEditingDoc({
                                ...editingDoc,
                                tag_ids: active ? curr.filter((x) => x !== t.id) : [...curr, t.id],
                              });
                            }}
                          >
                            {t.name}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                )}
              </div>
              <div className="modal-footer">
                <button type="button" className="btn btn-secondary" onClick={() => setEditingDoc(null)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary">Save Changes</button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};

export default DocumentsPage;
