import React, { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  BookmarkPlus,
  FileText,
  Plus,
  Send,
  Share2,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from 'lucide-react';
import { aiModelsApi, chatApi, documentsApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';
import { detectTextDir } from '../context/LanguageContext';

const MODES = [
  { id: 'general', label: 'Q&A' },
  { id: 'summarize', label: 'Summarize' },
  { id: 'explain', label: 'Explain Concept' },
  { id: 'extract', label: 'Extract Data' },
  { id: 'compare', label: 'Compare' },
  { id: 'definitions', label: 'Definitions' },
  { id: 'methods', label: 'Methods & Results' },
  { id: 'notes', label: 'Generate Notes' },
];

const ChatPage = ({ onInspectCitation }) => {
  const { sessionId: routeSessionId } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { activeWorkspace, collections } = useWorkspace();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const initialDocs = (searchParams.get('docs') || '')
    .split(',')
    .map((x) => Number(x))
    .filter(Boolean);

  const [activeSessionId, setActiveSessionId] = useState(routeSessionId ? Number(routeSessionId) : null);
  const [assistantMode, setAssistantMode] = useState('general');
  const [searchMode, setSearchMode] = useState('hybrid');
  const [selectedConnectionId, setSelectedConnectionId] = useState('');
  const [scopeCollection, setScopeCollection] = useState('');
  const [scopeDocIds, setScopeDocIds] = useState(initialDocs);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [localMessages, setLocalMessages] = useState([]);
  const endRef = useRef(null);

  const { data: sessions = [], refetch: refetchSessions } = useQuery(
    ['chat-sessions', activeWorkspace?.id],
    () =>
      chatApi
        .listSessions({ workspace_id: activeWorkspace?.id })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: readyDocs = [] } = useQuery(
    ['ready-docs', activeWorkspace?.id],
    () =>
      documentsApi
        .list({ workspace_id: activeWorkspace?.id, status: 'READY' })
        .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || [])),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: userModels = [] } = useQuery('ai-models', () =>
    aiModelsApi
      .list()
      .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || []))
  );
  const chatModels = userModels.filter((m) => m.is_active && m.chat_model);

  useEffect(() => {
    if (routeSessionId) {
      setActiveSessionId(Number(routeSessionId));
    } else if (!activeSessionId && sessions.length > 0) {
      setActiveSessionId(sessions[0].id);
    }
  }, [routeSessionId, sessions, activeSessionId]);

  useEffect(() => {
    if (!activeSessionId) {
      setLocalMessages([]);
      return;
    }
    chatApi
      .getMessages(activeSessionId)
      .then((res) => setLocalMessages(Array.isArray(res.data) ? res.data : []))
      .catch(() => {});
  }, [activeSessionId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [localMessages]);

  const handleNewSession = async () => {
    if (!activeWorkspace) return;
    const res = await chatApi.createSession({
      title: 'New Conversation',
      workspace: activeWorkspace.id,
      assistant_mode: assistantMode,
      selected_documents: scopeDocIds,
    });
    await refetchSessions();
    setActiveSessionId(res.data.id);
    navigate(`/chat/${res.data.id}`);
  };

  const handleSend = async (e) => {
    e.preventDefault();
    if (!input.trim() || sending) return;

    let sid = activeSessionId;
    if (!sid && activeWorkspace) {
      const created = await chatApi.createSession({
        title: input.trim().slice(0, 60),
        workspace: activeWorkspace.id,
        assistant_mode: assistantMode,
      });
      sid = created.data.id;
      setActiveSessionId(sid);
    }
    if (!sid) return;

    const userText = input.trim();
    setInput('');
    setLocalMessages((prev) => [
      ...prev,
      { id: `tmp-${Date.now()}`, role: 'user', content: userText, created_at: new Date().toISOString() },
    ]);
    setSending(true);
    try {
      const res = await chatApi.sendMessage(sid, {
        content: userText,
        assistant_mode: assistantMode,
        search_mode: searchMode,
        workspace_id: activeWorkspace?.id,
        collection_id: scopeCollection ? Number(scopeCollection) : null,
        connection_id: selectedConnectionId ? Number(selectedConnectionId) : null,
        document_ids: scopeDocIds.length > 0 ? scopeDocIds : null,
      });
      const msgRes = await chatApi.getMessages(sid);
      setLocalMessages(Array.isArray(msgRes.data) ? msgRes.data : []);
      if (res.data.metadata?.has_sufficient_evidence === false) {
        showToast('Insufficient evidence in selected sources for part of this question.', 'warning');
      }
      refetchSessions();
    } catch {
      showToast('Failed to get AI response.', 'error');
    } finally {
      setSending(false);
    }
  };

  const handleShare = async () => {
    if (!activeSessionId) return;
    const res = await chatApi.shareSession(activeSessionId, true);
    showToast(
      res.data.is_shared ? 'Conversation shared with workspace members!' : 'Sharing disabled.',
      'success'
    );
    refetchSessions();
  };

  const handleSaveAsNote = async (messageId) => {
    if (!messageId || String(messageId).startsWith('tmp-')) return;
    try {
      await chatApi.saveMessageAsNote(messageId, {});
      showToast('Saved AI response to Notes & Knowledge Base!', 'success');
      queryClient.invalidateQueries('notes');
    } catch {
      showToast('Could not save note.', 'error');
    }
  };

  const handleFeedback = async (messageId, isHelpful) => {
    if (!messageId || String(messageId).startsWith('tmp-')) return;
    try {
      await chatApi.sendFeedback(messageId, {
        is_helpful: isHelpful,
        rating: isHelpful ? 5 : 2,
      });
      showToast('Feedback recorded.', 'success');
    } catch {
      showToast('Could not record feedback.', 'error');
    }
  };

  const handleDeleteSession = async (id, e) => {
    e.stopPropagation();
    await chatApi.deleteSession(id);
    if (activeSessionId === id) {
      setActiveSessionId(null);
      setLocalMessages([]);
    }
    refetchSessions();
  };

  return (
    <div className="chat-layout">
      {/* Left Sessions Panel */}
      <div className="card" style={{ display: 'flex', flexDirection: 'column', minHeight: 0, padding: '0.85rem' }}>
        <button className="btn btn-primary" style={{ width: '100%', marginBottom: '0.75rem' }} onClick={handleNewSession}>
          <Plus size={15} /> New Chat
        </button>

        <div style={{ flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
          {sessions.map((s) => (
            <div
              key={s.id}
              onClick={() => {
                setActiveSessionId(s.id);
                navigate(`/chat/${s.id}`);
              }}
              style={{
                padding: '0.55rem 0.65rem',
                borderRadius: '8px',
                cursor: 'pointer',
                background: activeSessionId === s.id ? '#eef2ff' : 'transparent',
                border: activeSessionId === s.id ? '1px solid #c7d2fe' : '1px solid transparent',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: '0.4rem',
              }}
            >
              <div style={{ minWidth: 0 }}>
                <div style={{ fontWeight: 600, fontSize: '0.84rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {s.title || `Session ${s.id}`}
                </div>
                <div style={{ fontSize: '0.72rem', color: '#64748b' }}>
                  {s.message_count} msgs {s.is_shared ? '• Shared' : ''}
                </div>
              </div>
              <button
                className="btn btn-ghost btn-sm"
                style={{ padding: 4 }}
                onClick={(e) => handleDeleteSession(s.id, e)}
                title="Delete session"
              >
                <Trash2 size={13} />
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* Main Chat Panel */}
      <div className="chat-main">
        {/* Scope & Mode Bar */}
        <div style={{ padding: '0.75rem 1rem', borderBottom: '1px solid #e2e8f0', background: '#ffffff' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.55rem' }}>
            <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap' }}>
              {MODES.map((m) => (
                <button
                  key={m.id}
                  type="button"
                  className={`pill ${assistantMode === m.id ? 'active' : ''}`}
                  onClick={() => setAssistantMode(m.id)}
                >
                  {m.label}
                </button>
              ))}
            </div>
            <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center', flexWrap: 'wrap' }}>
              <select
                className="select"
                style={{ width: 'auto', padding: '0.28rem 0.5rem', fontSize: '0.78rem' }}
                value={selectedConnectionId}
                onChange={(e) => setSelectedConnectionId(e.target.value)}
                title="Choose your connected AI model"
              >
                <option value="">
                  {chatModels.length > 0 ? 'Default Connected Model' : 'System Default Model'}
                </option>
                {chatModels.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name} ({m.chat_model})
                  </option>
                ))}
              </select>
              {chatModels.length === 0 && (
                <button
                  type="button"
                  className="btn btn-secondary btn-sm"
                  onClick={() => navigate('/ai-models')}
                >
                  + Connect Model
                </button>
              )}
              <select
                className="select"
                style={{ width: 'auto', padding: '0.28rem 0.5rem', fontSize: '0.78rem' }}
                value={searchMode}
                onChange={(e) => setSearchMode(e.target.value)}
              >
                <option value="hybrid">Hybrid Retrieval</option>
                <option value="semantic">Semantic Only</option>
                <option value="keyword">Keyword BM25</option>
              </select>
              {activeSessionId && (
                <button className="btn btn-secondary btn-sm" onClick={handleShare} title="Share session in workspace">
                  <Share2 size={13} /> Share
                </button>
              )}
            </div>
          </div>

          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap', alignItems: 'center' }}>
            <select
              className="select"
              style={{ width: 'auto', minWidth: 160, padding: '0.3rem 0.55rem', fontSize: '0.78rem' }}
              value={scopeCollection}
              onChange={(e) => setScopeCollection(e.target.value)}
            >
              <option value="">All Workspace Collections</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>Collection: {c.name}</option>
              ))}
            </select>

            <select
              className="select"
              style={{ width: 'auto', minWidth: 200, padding: '0.3rem 0.55rem', fontSize: '0.78rem' }}
              value=""
              onChange={(e) => {
                const val = Number(e.target.value);
                if (val && !scopeDocIds.includes(val)) {
                  setScopeDocIds([...scopeDocIds, val]);
                }
              }}
            >
              <option value="">+ Restrict to specific document...</option>
              {readyDocs.map((d) => (
                <option key={d.id} value={d.id}>{d.title}</option>
              ))}
            </select>

            {scopeDocIds.map((did) => {
              const docObj = readyDocs.find((d) => d.id === did);
              return (
                <span key={did} className="badge badge-primary" style={{ cursor: 'pointer' }} onClick={() => setScopeDocIds(scopeDocIds.filter((x) => x !== did))}>
                  {docObj?.title || `Doc #${did}`} ×
                </span>
              );
            })}
          </div>
        </div>

        {/* Messages */}
        <div className="chat-messages">
          {localMessages.length === 0 ? (
            <div className="empty-state">
              <h3>AI Knowledge Assistant</h3>
              <p>
                Ask multi-step questions, summarize, extract definitions, compare methods, or generate study notes.
                All answers are grounded in your authorized sources with clickable citations.
              </p>
            </div>
          ) : (
            localMessages.map((msg, idx) => {
              const isUser = msg.role === 'user';
              const citations = msg.metadata?.citations || [];
              return (
                <div key={msg.id || idx} className={`msg-bubble ${isUser ? 'msg-user' : 'msg-assistant'}`}>
                  <div dir={detectTextDir(msg.content)} style={{ whiteSpace: 'pre-wrap' }}>
                    {msg.content}
                  </div>

                  {!isUser && citations.length > 0 && (
                    <div style={{ marginTop: '0.75rem', paddingTop: '0.6rem', borderTop: '1px solid #e2e8f0' }}>
                      <div style={{ fontSize: '0.74rem', fontWeight: 700, color: '#64748b', marginBottom: '0.35rem' }}>
                        VERIFIED SOURCES
                      </div>
                      <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                        {citations.map((cit, cidx) => (
                          <button
                            key={cidx}
                            type="button"
                            className="citation-chip"
                            onClick={() => onInspectCitation && onInspectCitation(cit)}
                            title={cit.snippet}
                          >
                            <FileText size={12} />
                            [{cit.source_index || cidx + 1}] {cit.document_title}
                            {cit.page ? ` • p.${cit.page}` : ''}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {!isUser && msg.id && !String(msg.id).startsWith('tmp-') && (
                    <div style={{ display: 'flex', gap: '0.35rem', marginTop: '0.55rem', alignItems: 'center' }}>
                      <button
                        className="btn btn-ghost btn-sm"
                        onClick={() => handleSaveAsNote(msg.id)}
                        title="Save response to Notes"
                      >
                        <BookmarkPlus size={13} /> Save Note
                      </button>
                      <button className="btn btn-ghost btn-sm" onClick={() => handleFeedback(msg.id, true)} title="Helpful">
                        <ThumbsUp size={13} />
                      </button>
                      <button className="btn btn-ghost btn-sm" onClick={() => handleFeedback(msg.id, false)} title="Not helpful">
                        <ThumbsDown size={13} />
                      </button>
                      {msg.metadata?.model_name && (
                        <span className="badge badge-neutral" style={{ marginInlineStart: 'auto' }}>
                          {msg.metadata.model_provider}: {msg.metadata.model_name}
                        </span>
                      )}
                    </div>
                  )}
                </div>
              );
            })
          )}
          <div ref={endRef} />
        </div>

        {/* Input */}
        <form
          onSubmit={handleSend}
          style={{
            padding: '0.75rem 1rem',
            borderTop: '1px solid #e2e8f0',
            display: 'flex',
            gap: '0.6rem',
            background: '#ffffff',
          }}
        >
          <textarea
            className="textarea"
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                handleSend(e);
              }
            }}
            placeholder="Ask a question in English or فارسی... (Enter to send, Shift+Enter for new line)"
            disabled={sending}
          />
          <button className="btn btn-primary" type="submit" disabled={sending || !input.trim()}>
            <Send size={15} />
            {sending ? '...' : 'Send'}
          </button>
        </form>
      </div>
    </div>
  );
};

export default ChatPage;
