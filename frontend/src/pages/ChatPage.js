import React, { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  BookmarkPlus,
  FileText,
  Plus,
  Send,
  Share2,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
} from 'lucide-react';
import { aiModelsApi, chatApi, documentsApi } from '../services/api';
import BrandLogo from '../components/common/BrandLogo';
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
  const [streamState, setStreamState] = useState(null);
  const endRef = useRef(null);
  const streamTargetRef = useRef('');
  const streamDisplayedRef = useRef('');
  const streamDoneRef = useRef(null);
  const streamRafRef = useRef(0);
  const abortRef = useRef(null);
  const skipFetchSessionRef = useRef(null);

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

  const resetStream = () => {
    if (abortRef.current) {
      abortRef.current.abort();
      abortRef.current = null;
    }
    if (streamRafRef.current) {
      cancelAnimationFrame(streamRafRef.current);
      streamRafRef.current = 0;
    }
    streamTargetRef.current = '';
    streamDisplayedRef.current = '';
    streamDoneRef.current = null;
    setStreamState(null);
  };

  useEffect(() => {
    return () => {
      if (abortRef.current) abortRef.current.abort();
      if (streamRafRef.current) cancelAnimationFrame(streamRafRef.current);
    };
  }, []);

  useEffect(() => {
    if (!activeSessionId) {
      setLocalMessages([]);
      return;
    }
    if (skipFetchSessionRef.current === activeSessionId) {
      return;
    }
    chatApi
      .getMessages(activeSessionId)
      .then((res) => setLocalMessages(Array.isArray(res.data) ? res.data : []))
      .catch(() => {});
  }, [activeSessionId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: streamState ? 'auto' : 'smooth', block: 'end' });
  }, [localMessages, streamState]);

  const handleNewSession = async () => {
    if (!activeWorkspace) return;
    resetStream();
    setSending(false);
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

  const finalizeStream = (sid, donePayload) => {
    if (streamRafRef.current) {
      cancelAnimationFrame(streamRafRef.current);
      streamRafRef.current = 0;
    }
    streamTargetRef.current = '';
    streamDisplayedRef.current = '';
    streamDoneRef.current = null;
    abortRef.current = null;
    skipFetchSessionRef.current = null;
    setStreamState(null);
    setSending(false);

    if (donePayload) {
      setLocalMessages((prev) => [
        ...prev,
        {
          id: donePayload.message_id,
          session: sid,
          role: 'assistant',
          content: donePayload.answer,
          metadata: { ...(donePayload.metadata || {}), citations: donePayload.citations || [] },
          created_at: new Date().toISOString(),
        },
      ]);
      if (donePayload.metadata?.has_sufficient_evidence === false) {
        showToast('Insufficient evidence in selected sources for part of this question.', 'warning');
      }
      chatApi
        .getMessages(sid)
        .then((msgRes) => {
          if (Array.isArray(msgRes.data)) setLocalMessages(msgRes.data);
        })
        .catch(() => {});
      refetchSessions();
    }
  };

  const startSmoothingLoop = (sid) => {
    const reducedMotion =
      typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const tick = () => {
      const target = streamTargetRef.current;
      const displayed = streamDisplayedRef.current;

      if (displayed.length < target.length) {
        let nextLen;
        if (reducedMotion) {
          nextLen = target.length;
        } else {
          const remaining = target.length - displayed.length;
          const step = Math.max(1, Math.min(remaining, Math.ceil(remaining * 0.14) + 1));
          nextLen = displayed.length + step;
          if (nextLen < target.length) {
            const code = target.charCodeAt(nextLen - 1);
            if (code >= 0xd800 && code <= 0xdbff) nextLen += 1;
          }
        }
        const nextText = target.slice(0, nextLen);
        streamDisplayedRef.current = nextText;
        setStreamState((prev) =>
          prev
            ? {
                ...prev,
                stage: 'streaming',
                label: 'Writing response...',
                displayedText: nextText,
              }
            : null
        );
      } else if (streamDoneRef.current) {
        finalizeStream(sid, streamDoneRef.current);
        return;
      }

      streamRafRef.current = requestAnimationFrame(tick);
    };

    if (!streamRafRef.current) {
      streamRafRef.current = requestAnimationFrame(tick);
    }
  };

  const handleStopStreaming = () => {
    const partial = streamDisplayedRef.current || streamTargetRef.current;
    const sid = activeSessionId;
    resetStream();
    setSending(false);
    skipFetchSessionRef.current = null;
    if (partial.trim()) {
      setLocalMessages((prev) => [
        ...prev,
        {
          id: `tmp-stopped-${Date.now()}`,
          role: 'assistant',
          content: `${partial}\n\n_(Generation stopped)_`,
          metadata: {},
          created_at: new Date().toISOString(),
        },
      ]);
    }
    if (sid) {
      chatApi
        .getMessages(sid)
        .then((msgRes) => {
          if (Array.isArray(msgRes.data) && msgRes.data.length > 0) {
            setLocalMessages(msgRes.data);
          }
        })
        .catch(() => {});
    }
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
      skipFetchSessionRef.current = sid;
      setActiveSessionId(sid);
    }
    if (!sid) return;

    const userText = input.trim();
    const requestPayload = {
      content: userText,
      assistant_mode: assistantMode,
      search_mode: searchMode,
      workspace_id: activeWorkspace?.id,
      collection_id: scopeCollection ? Number(scopeCollection) : null,
      connection_id: selectedConnectionId ? Number(selectedConnectionId) : null,
      document_ids: scopeDocIds,
    };

    setInput('');
    setLocalMessages((prev) => [
      ...prev,
      { id: `tmp-${Date.now()}`, role: 'user', content: userText, created_at: new Date().toISOString() },
    ]);
    setSending(true);
    streamTargetRef.current = '';
    streamDisplayedRef.current = '';
    streamDoneRef.current = null;
    setStreamState({
      stage: 'routing',
      label: 'Analyzing question & workspace scope...',
      sourcesPreview: [],
      numSources: 0,
      displayedText: '',
    });

    const controller = new AbortController();
    abortRef.current = controller;
    startSmoothingLoop(sid);

    try {
      const donePayload = await chatApi.streamMessage(sid, requestPayload, {
        signal: controller.signal,
        onEvent: (ev) => {
          if (ev.type === 'status') {
            setStreamState((prev) =>
              prev
                ? {
                    ...prev,
                    stage: ev.stage || prev.stage,
                    label: ev.label || prev.label,
                    numSources: ev.num_sources ?? prev.numSources,
                    sourcesPreview: ev.sources_preview ?? prev.sourcesPreview,
                  }
                : prev
            );
          } else if (ev.type === 'token' && ev.delta) {
            const cleanDelta = ev.delta.replace(/\[INSUFFICIENT_EVIDENCE\]/gi, '');
            streamTargetRef.current += cleanDelta;
          } else if (ev.type === 'done') {
            streamTargetRef.current = ev.answer || streamTargetRef.current;
            streamDoneRef.current = ev;
          }
        },
      });

      if (donePayload && !streamDoneRef.current) {
        streamTargetRef.current = donePayload.answer || streamTargetRef.current;
        streamDoneRef.current = donePayload;
      } else if (!donePayload) {
        finalizeStream(sid, null);
      }
    } catch (err) {
      if (err?.name === 'AbortError') return;
      resetStream();
      try {
        const res = await chatApi.sendMessage(sid, requestPayload);
        const msgRes = await chatApi.getMessages(sid);
        setLocalMessages(Array.isArray(msgRes.data) ? msgRes.data : []);
        if (res.data.metadata?.has_sufficient_evidence === false) {
          showToast('Insufficient evidence in selected sources for part of this question.', 'warning');
        }
        refetchSessions();
      } catch (fallbackErr) {
        showToast(fallbackErr.response?.data?.error || 'Failed to get AI response.', 'error');
      } finally {
        skipFetchSessionRef.current = null;
        setSending(false);
      }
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
                resetStream();
                setSending(false);
                skipFetchSessionRef.current = null;
                setActiveSessionId(s.id);
                navigate(`/chat/${s.id}`);
              }}
              className={`selectable-item ${activeSessionId === s.id ? 'active' : ''}`}
              style={{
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
                <div className="text-muted" style={{ fontSize: '0.72rem' }}>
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
        <div className="chat-toolbar">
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
              {readyDocs.length === 0 ? (
                <option value="" disabled>
                  No Ready documents indexed yet
                </option>
              ) : (
                readyDocs.map((d) => (
                  <option key={d.id} value={d.id}>{d.title}</option>
                ))
              )}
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
          {localMessages.length === 0 && !streamState ? (
            <div className="empty-state">
              <h3>AI Knowledge Assistant</h3>
              <p>
                Ask multi-step questions, summarize, extract definitions, compare methods, or generate study notes.
                All answers are grounded in your authorized sources with clickable citations.
              </p>
            </div>
          ) : (
            <>
              {localMessages.map((msg, idx) => {
                const isUser = msg.role === 'user';
                const citations = msg.metadata?.citations || [];
                return (
                  <div key={msg.id || idx} className={`msg-bubble msg-enter ${isUser ? 'msg-user' : 'msg-assistant'}`}>
                    <div dir={detectTextDir(msg.content)} style={{ whiteSpace: 'pre-wrap' }}>
                      {msg.content}
                    </div>

                    {!isUser && citations.length > 0 && (
                      <div className="divider-top" style={{ marginTop: '0.75rem', paddingTop: '0.6rem' }}>
                        <div className="text-muted" style={{ fontSize: '0.74rem', fontWeight: 700, marginBottom: '0.35rem' }}>
                          VERIFIED SOURCES
                        </div>
                        <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                          {citations.map((cit, cidx) => (
                            <button
                              key={cidx}
                              type="button"
                              className="citation-chip citation-chip-enter"
                              style={{ animationDelay: `${Math.min(cidx, 6) * 45}ms` }}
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
              })}

              {streamState && (
                <div className="msg-bubble msg-assistant msg-enter msg-streaming" aria-live="polite">
                  <div className="ai-thinking-header">
                    <BrandLogo size={24} glow animated />
                    <span className="ai-thinking-dots" aria-hidden="true">
                      <span />
                      <span />
                      <span />
                    </span>
                    <span className="ai-stage-label">{streamState.label}</span>
                    {streamState.numSources > 0 && (
                      <span className="badge badge-primary" style={{ marginInlineStart: 'auto' }}>
                        <Sparkles size={11} /> {streamState.numSources} sources
                      </span>
                    )}
                  </div>

                  {streamState.sourcesPreview?.length > 0 && !streamState.displayedText && (
                    <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap', marginBottom: '0.65rem' }}>
                      {streamState.sourcesPreview.map((title, i) => (
                        <span key={i} className="badge badge-neutral">
                          <FileText size={11} /> {title}
                        </span>
                      ))}
                    </div>
                  )}

                  {streamState.displayedText ? (
                    <div
                      dir={detectTextDir(streamState.displayedText)}
                      style={{ whiteSpace: 'pre-wrap' }}
                    >
                      {streamState.displayedText}
                      <span className="streaming-caret" aria-hidden="true" />
                    </div>
                  ) : (
                    <div className="ai-skeleton-stack" aria-hidden="true">
                      <div className="ai-skeleton-line" style={{ width: '92%' }} />
                      <div className="ai-skeleton-line" style={{ width: '78%' }} />
                      <div className="ai-skeleton-line" style={{ width: '56%' }} />
                    </div>
                  )}
                </div>
              )}
            </>
          )}
          <div ref={endRef} />
        </div>

        {/* Input */}
        <form onSubmit={handleSend} className="chat-composer">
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
          {sending ? (
            <button type="button" className="btn btn-danger" onClick={handleStopStreaming}>
              <Square size={14} /> Stop
            </button>
          ) : (
            <button className="btn btn-primary" type="submit" disabled={!input.trim()}>
              <Send size={15} />
              Send
            </button>
          )}
        </form>
      </div>
    </div>
  );
};

export default ChatPage;
