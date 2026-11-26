import React, { useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { Link2, Pin, Plus, StickyNote, Trash2 } from 'lucide-react';
import { documentsApi, notesApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';
import { detectTextDir } from '../context/LanguageContext';

const NotesPage = () => {
  const { activeWorkspace, canEdit } = useWorkspace();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [activeNote, setActiveNote] = useState(null);
  const [draft, setDraft] = useState({
    title: '',
    content: '',
    category: '',
    note_type: 'note',
    linked_document: '',
  });
  const [linkTargetId, setLinkTargetId] = useState('');

  const { data: notes = [] } = useQuery(
    ['notes', activeWorkspace?.id, search, typeFilter],
    () =>
      notesApi
        .list({
          workspace_id: activeWorkspace?.id,
          search: search || undefined,
          note_type: typeFilter || undefined,
        })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: docs = [] } = useQuery(
    ['all-docs-for-notes', activeWorkspace?.id],
    () =>
      documentsApi
        .list({ workspace_id: activeWorkspace?.id })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const selectNote = (n) => {
    setActiveNote(n);
    setDraft({
      title: n.title,
      content: n.content,
      category: n.category || '',
      note_type: n.note_type || 'note',
      linked_document: n.linked_document || '',
    });
  };

  const handleNew = () => {
    setActiveNote(null);
    setDraft({ title: '', content: '', category: '', note_type: 'note', linked_document: '' });
  };

  const handleSave = async (e) => {
    e.preventDefault();
    if (!activeWorkspace || !draft.title.trim()) return;
    const payload = {
      workspace: activeWorkspace.id,
      title: draft.title.trim(),
      content: draft.content,
      category: draft.category,
      note_type: draft.note_type,
      linked_document: draft.linked_document ? Number(draft.linked_document) : null,
    };
    try {
      if (activeNote) {
        const res = await notesApi.update(activeNote.id, payload);
        setActiveNote(res.data);
        showToast('Note updated.', 'success');
      } else {
        const res = await notesApi.create(payload);
        selectNote(res.data);
        showToast('Note created.', 'success');
      }
      queryClient.invalidateQueries('notes');
    } catch {
      showToast('Failed to save note.', 'error');
    }
  };

  const handleDelete = async (id) => {
    await notesApi.delete(id);
    if (activeNote?.id === id) handleNew();
    queryClient.invalidateQueries('notes');
    showToast('Note deleted.', 'success');
  };

  const handleTogglePin = async (n) => {
    const res = await notesApi.update(n.id, { is_pinned: !n.is_pinned });
    if (activeNote?.id === n.id) setActiveNote(res.data);
    queryClient.invalidateQueries('notes');
  };

  const handleLinkNote = async () => {
    if (!activeNote || !linkTargetId) return;
    const res = await notesApi.linkNote(activeNote.id, Number(linkTargetId));
    setActiveNote(res.data);
    setLinkTargetId('');
    queryClient.invalidateQueries('notes');
    showToast('Notes linked!', 'success');
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Notes & Personal Knowledge Base</h1>
          <p className="page-subtitle">
            Create connected knowledge pages, organize insights, and link notes to source documents
          </p>
        </div>
        {canEdit && (
          <button className="btn btn-primary" onClick={handleNew}>
            <Plus size={15} /> New Note / Page
          </button>
        )}
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: '290px 1fr', gap: '1rem' }}>
        <div className="card">
          <input
            className="input"
            placeholder="Search notes..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            style={{ marginBottom: '0.5rem' }}
          />
          <select
            className="select"
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            style={{ marginBottom: '0.75rem' }}
          >
            <option value="">All Types</option>
            <option value="note">Notes</option>
            <option value="knowledge_page">Knowledge Pages</option>
            <option value="ai_saved">Saved AI Responses</option>
            <option value="extracted_insight">Extracted Insights</option>
          </select>

          <div style={{ maxHeight: '60vh', overflowY: 'auto' }}>
            {notes.length === 0 ? (
              <div style={{ color: '#64748b', fontSize: '0.84rem' }}>No notes in this workspace yet.</div>
            ) : (
              notes.map((n) => (
                <div
                  key={n.id}
                  onClick={() => selectNote(n)}
                  style={{
                    padding: '0.55rem',
                    borderRadius: '8px',
                    cursor: 'pointer',
                    background: activeNote?.id === n.id ? '#eef2ff' : 'transparent',
                    marginBottom: '0.35rem',
                    borderBottom: '1px solid #f1f5f9',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <strong style={{ fontSize: '0.85rem' }}>
                      {n.is_pinned ? '📌 ' : ''}
                      {n.title}
                    </strong>
                    <span className="badge badge-neutral">{n.note_type}</span>
                  </div>
                  <div style={{ fontSize: '0.74rem', color: '#64748b' }}>
                    {n.category || 'Uncategorized'}
                    {n.linked_document_title ? ` • ${n.linked_document_title}` : ''}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>

        <form className="card" onSubmit={handleSave}>
          <div className="card-header">
            <span className="card-title">
              <StickyNote size={16} style={{ verticalAlign: 'middle', marginInlineEnd: 5 }} />
              {activeNote ? 'Edit Note' : 'Create Note'}
            </span>
            {activeNote && canEdit && (
              <div style={{ display: 'flex', gap: '0.4rem' }}>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => handleTogglePin(activeNote)}>
                  <Pin size={13} /> {activeNote.is_pinned ? 'Unpin' : 'Pin'}
                </button>
                <button type="button" className="btn btn-danger btn-sm" onClick={() => handleDelete(activeNote.id)}>
                  <Trash2 size={13} /> Delete
                </button>
              </div>
            )}
          </div>

          <div className="grid-3">
            <div className="form-group">
              <label className="form-label">Title</label>
              <input
                className="input"
                required
                value={draft.title}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
                placeholder="Note or page title..."
              />
            </div>
            <div className="form-group">
              <label className="form-label">Category</label>
              <input
                className="input"
                value={draft.category}
                onChange={(e) => setDraft({ ...draft, category: e.target.value })}
                placeholder="e.g. Architecture, Literature"
              />
            </div>
            <div className="form-group">
              <label className="form-label">Type</label>
              <select
                className="select"
                value={draft.note_type}
                onChange={(e) => setDraft({ ...draft, note_type: e.target.value })}
              >
                <option value="note">Note</option>
                <option value="knowledge_page">Knowledge Page</option>
                <option value="ai_saved">Saved AI Response</option>
                <option value="extracted_insight">Extracted Insight</option>
              </select>
            </div>
          </div>

          <div className="form-group">
            <label className="form-label">Linked Source Document</label>
            <select
              className="select"
              value={draft.linked_document}
              onChange={(e) => setDraft({ ...draft, linked_document: e.target.value })}
            >
              <option value="">None</option>
              {docs.map((d) => (
                <option key={d.id} value={d.id}>{d.title}</option>
              ))}
            </select>
          </div>

          <div className="form-group">
            <label className="form-label">Content (Markdown / Bilingual)</label>
            <textarea
              className="textarea"
              rows={10}
              dir={detectTextDir(draft.content)}
              value={draft.content}
              onChange={(e) => setDraft({ ...draft, content: e.target.value })}
              placeholder="Write your notes, key definitions, or research synthesis..."
            />
          </div>

          {activeNote && (
            <div style={{ marginBottom: '1rem', padding: '0.75rem', background: '#f8fafc', borderRadius: '8px' }}>
              <div className="form-label" style={{ marginBottom: '0.4rem' }}>
                <Link2 size={13} style={{ verticalAlign: 'middle', marginInlineEnd: 4 }} />
                Connected Notes
              </div>
              <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap', marginBottom: '0.5rem' }}>
                {(activeNote.linked_notes_summary || []).map((ln) => (
                  <button
                    type="button"
                    key={ln.id}
                    className="pill"
                    onClick={() => {
                      const target = notes.find((x) => x.id === ln.id);
                      if (target) selectNote(target);
                    }}
                  >
                    {ln.title}
                  </button>
                ))}
              </div>
              {canEdit && (
                <div style={{ display: 'flex', gap: '0.4rem' }}>
                  <select className="select" value={linkTargetId} onChange={(e) => setLinkTargetId(e.target.value)}>
                    <option value="">Link another note...</option>
                    {notes
                      .filter((x) => x.id !== activeNote.id)
                      .map((x) => (
                        <option key={x.id} value={x.id}>{x.title}</option>
                      ))}
                  </select>
                  <button type="button" className="btn btn-secondary btn-sm" onClick={handleLinkNote}>
                    Link
                  </button>
                </div>
              )}
            </div>
          )}

          {canEdit && (
            <button type="submit" className="btn btn-primary">
              {activeNote ? 'Save Changes' : 'Create Note'}
            </button>
          )}
        </form>
      </div>
    </div>
  );
};

export default NotesPage;
