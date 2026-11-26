import React, { useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import {
  CheckCircle2,
  Cpu,
  Edit3,
  KeyRound,
  PlugZap,
  Plus,
  Star,
  Trash2,
  XCircle,
} from 'lucide-react';
import { aiModelsApi } from '../services/api';
import { useToast } from '../context/ToastContext';

const emptyForm = {
  name: '',
  provider: 'gemini',
  api_key: '',
  base_url: 'https://generativelanguage.googleapis.com/v1beta',
  chat_model: 'gemini-3.5-flash-lite',
  embedding_model: 'models/gemini-embedding-001',
  vision_model: 'gemini-3.5-flash-lite',
  temperature: 0.2,
  is_default_chat: true,
  is_default_embedding: true,
};

const AIModelsPage = () => {
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [editingId, setEditingId] = useState(null);
  const [form, setForm] = useState(emptyForm);
  const [saving, setSaving] = useState(false);
  const [testingId, setTestingId] = useState(null);

  const { data: catalogData } = useQuery('ai-models-catalog', () =>
    aiModelsApi.catalog().then((res) => res.data)
  );

  const { data: connections = [], isLoading } = useQuery('ai-models', () =>
    aiModelsApi
      .list()
      .then((res) => (Array.isArray(res.data) ? res.data : res.data.results || []))
  );

  const providers = catalogData?.providers || [];
  const activeMeta = providers.find((p) => p.id === form.provider) || providers[0];

  const handleSelectProvider = (providerObj) => {
    setEditingId(null);
    setForm({
      name: `${providerObj.label} Connection`,
      provider: providerObj.id,
      api_key: '',
      base_url: providerObj.default_base_url || '',
      chat_model: providerObj.chat_models?.[0] || '',
      embedding_model: providerObj.embedding_models?.[0] || '',
      vision_model: providerObj.vision_models?.[0] || '',
      temperature: 0.2,
      is_default_chat: connections.length === 0,
      is_default_embedding:
        connections.length === 0 && Boolean(providerObj.supports_embedding),
    });
  };

  const handleEdit = (conn) => {
    setEditingId(conn.id);
    setForm({
      name: conn.name,
      provider: conn.provider,
      api_key: '',
      base_url: conn.base_url || '',
      chat_model: conn.chat_model || '',
      embedding_model: conn.embedding_model || '',
      vision_model: conn.vision_model || '',
      temperature: conn.temperature ?? 0.2,
      is_default_chat: Boolean(conn.is_default_chat),
      is_default_embedding: Boolean(conn.is_default_embedding),
    });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const payload = {
        name: form.name.trim() || `${activeMeta?.label || form.provider} Model`,
        provider: form.provider,
        base_url: form.base_url.trim(),
        chat_model: form.chat_model.trim(),
        embedding_model: form.embedding_model.trim(),
        vision_model: form.vision_model.trim(),
        temperature: Number(form.temperature),
        is_default_chat: form.is_default_chat,
        is_default_embedding: form.is_default_embedding,
      };
      if (form.api_key.trim()) {
        payload.api_key = form.api_key.trim();
      }

      if (editingId) {
        await aiModelsApi.update(editingId, payload);
        showToast('AI model connection updated.', 'success');
      } else {
        await aiModelsApi.create(payload);
        showToast('AI model connected to your account!', 'success');
      }
      setEditingId(null);
      setForm(emptyForm);
      queryClient.invalidateQueries('ai-models');
    } catch (err) {
      const errObj = err.response?.data;
      const msg =
        errObj?.api_key?.[0] ||
        errObj?.base_url?.[0] ||
        errObj?.non_field_errors?.[0] ||
        errObj?.error ||
        'Could not save connection.';
      showToast(String(msg), 'error');
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async (id) => {
    setTestingId(id);
    try {
      const res = await aiModelsApi.test(id);
      const t = res.data.test;
      showToast(`Connected (${t.latency_ms} ms): ${t.response_preview}`, 'success');
      queryClient.invalidateQueries('ai-models');
    } catch (err) {
      const errMsg = err.response?.data?.test?.error || 'Connection test failed';
      showToast(errMsg, 'error');
      queryClient.invalidateQueries('ai-models');
    } finally {
      setTestingId(null);
    }
  };

  const handleSetDefault = async (id, payload) => {
    try {
      await aiModelsApi.setDefault(id, payload);
      queryClient.invalidateQueries('ai-models');
      showToast('Default model updated.', 'success');
    } catch (err) {
      showToast(err.response?.data?.error || 'Failed to set default', 'error');
    }
  };

  const handleDelete = async (id) => {
    await aiModelsApi.delete(id);
    if (editingId === id) {
      setEditingId(null);
      setForm(emptyForm);
    }
    queryClient.invalidateQueries('ai-models');
    showToast('Model connection removed.', 'success');
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">My AI Model Connections</h1>
          <p className="page-subtitle">
            Connect your own API keys or local models across supported providers — encrypted per user
          </p>
        </div>
        {catalogData?.allow_system_fallback && (
          <span className="badge badge-info">System default fallback enabled</span>
        )}
      </div>

      {/* Supported Providers Grid */}
      <div className="card" style={{ marginBottom: '1rem' }}>
        <div className="card-header">
          <span className="card-title">1. Choose a Supported Provider</span>
        </div>
        <div className="grid-4">
          {providers.map((p) => {
            const active = form.provider === p.id && !editingId;
            return (
              <div
                key={p.id}
                onClick={() => handleSelectProvider(p)}
                style={{
                  padding: '0.75rem',
                  borderRadius: '14px',
                  border: active ? '2px solid var(--primary)' : '1px solid var(--border)',
                  background: active ? 'var(--primary-soft)' : 'var(--bg-subtle)',
                  cursor: 'pointer',
                  transition: 'border-color 0.2s var(--ease-apple), background 0.2s var(--ease-apple)',
                }}
              >
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                  <strong style={{ fontSize: '0.88rem' }}>{p.label}</strong>
                  <Cpu size={15} color="var(--primary)" />
                </div>
                <div className="text-muted" style={{ fontSize: '0.75rem', marginTop: '0.25rem' }}>
                  {p.description}
                </div>
                <div style={{ display: 'flex', gap: '0.25rem', flexWrap: 'wrap', marginTop: '0.45rem' }}>
                  {p.supports_chat && <span className="badge badge-primary">Chat</span>}
                  {p.supports_embedding && <span className="badge badge-success">Embed</span>}
                  {p.supports_vision && <span className="badge badge-info">OCR</span>}
                </div>
              </div>
            );
          })}
        </div>
      </div>

      <div className="grid-2">
        {/* Connect / Edit Form */}
        <form className="card" onSubmit={handleSubmit}>
          <div className="card-header">
            <span className="card-title">
              <KeyRound size={15} style={{ verticalAlign: 'middle', marginInlineEnd: 6 }} />
              {editingId ? 'Edit Model Connection' : '2. Connect Model Credentials'}
            </span>
            {editingId && (
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => {
                  setEditingId(null);
                  setForm(emptyForm);
                }}
              >
                Cancel Edit
              </button>
            )}
          </div>

          <div className="grid-2">
            <div className="form-group">
              <label className="form-label">Connection Label</label>
              <input
                className="input"
                required
                value={form.name}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                placeholder="e.g. My OpenAI GPT-4o"
              />
            </div>
            <div className="form-group">
              <label className="form-label">Provider</label>
              <select
                className="select"
                value={form.provider}
                onChange={(e) => {
                  const p = providers.find((x) => x.id === e.target.value);
                  if (p) handleSelectProvider(p);
                }}
              >
                {providers.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="form-group">
            <label className="form-label">
              API Key {activeMeta?.requires_api_key ? '(Required)' : '(Optional for local/custom)'}
            </label>
            <input
              className="input"
              type="password"
              value={form.api_key}
              onChange={(e) => setForm({ ...form, api_key: e.target.value })}
              placeholder={
                editingId
                  ? 'Leave blank to keep existing encrypted key'
                  : 'Paste your provider API key...'
              }
            />
          </div>

          <div className="form-group">
            <label className="form-label">Base URL</label>
            <input
              className="input"
              value={form.base_url}
              onChange={(e) => setForm({ ...form, base_url: e.target.value })}
              placeholder={activeMeta?.default_base_url || 'https://api.example.com/v1'}
            />
          </div>

          <div className="grid-2">
            <div className="form-group">
              <label className="form-label">Chat / Reasoning Model</label>
              <input
                className="input"
                list="chat-model-suggestions"
                value={form.chat_model}
                onChange={(e) => setForm({ ...form, chat_model: e.target.value })}
                placeholder="Model name"
              />
              <datalist id="chat-model-suggestions">
                {(activeMeta?.chat_models || []).map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </div>

            <div className="form-group">
              <label className="form-label">
                Embedding Model {activeMeta?.supports_embedding === false ? '(Unsupported)' : ''}
              </label>
              <input
                className="input"
                list="emb-model-suggestions"
                disabled={activeMeta?.supports_embedding === false}
                value={form.embedding_model}
                onChange={(e) => setForm({ ...form, embedding_model: e.target.value })}
                placeholder="Optional embedding model"
              />
              <datalist id="emb-model-suggestions">
                {(activeMeta?.embedding_models || []).map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </div>
          </div>

          <div className="grid-2">
            <div className="form-group">
              <label className="form-label">Vision / OCR Model (Optional)</label>
              <input
                className="input"
                list="vision-model-suggestions"
                value={form.vision_model}
                onChange={(e) => setForm({ ...form, vision_model: e.target.value })}
                placeholder="Optional vision model"
              />
              <datalist id="vision-model-suggestions">
                {(activeMeta?.vision_models || []).map((m) => (
                  <option key={m} value={m} />
                ))}
              </datalist>
            </div>

            <div className="form-group">
              <label className="form-label">Temperature ({form.temperature})</label>
              <input
                className="input"
                type="number"
                min="0"
                max="1.5"
                step="0.1"
                value={form.temperature}
                onChange={(e) => setForm({ ...form, temperature: e.target.value })}
              />
            </div>
          </div>

          <div style={{ display: 'flex', gap: '1rem', marginBottom: '0.9rem', flexWrap: 'wrap' }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={form.is_default_chat}
                onChange={(e) => setForm({ ...form, is_default_chat: e.target.checked })}
              />
              <span>Set as my Default Chat Model</span>
            </label>
            <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={form.is_default_embedding}
                onChange={(e) => setForm({ ...form, is_default_embedding: e.target.checked })}
              />
              <span>Set as my Default Embedding Model</span>
            </label>
          </div>

          <button className="btn btn-primary" type="submit" disabled={saving}>
            <Plus size={15} />
            {saving ? 'Saving...' : editingId ? 'Save Changes' : 'Connect Model'}
          </button>
        </form>

        {/* Connected Models List */}
        <div className="card">
          <div className="card-header">
            <span className="card-title">Your Connected Models ({connections.length})</span>
          </div>

          {isLoading ? (
            <div>Loading your connected models...</div>
          ) : connections.length === 0 ? (
            <div className="empty-state">
              <h3>No personal models connected yet</h3>
              <p>
                Pick any supported provider on the left and connect your own API key or local Ollama
                model.
              </p>
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              {connections.map((conn) => (
                <div
                  key={conn.id}
                  className="surface-subtle"
                  style={{
                    padding: '0.85rem',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '0.5rem' }}>
                    <div>
                      <strong>{conn.name}</strong>
                      <div className="text-muted" style={{ fontSize: '0.78rem' }}>
                        {conn.provider_label} • Key: {conn.api_key_masked || 'None'}
                      </div>
                    </div>
                    <div style={{ display: 'flex', gap: '0.25rem', flexWrap: 'wrap' }}>
                      {conn.is_default_chat && <span className="badge badge-primary">Default Chat</span>}
                      {conn.is_default_embedding && <span className="badge badge-success">Default Embed</span>}
                    </div>
                  </div>

                  <div className="text-secondary" style={{ fontSize: '0.8rem', marginTop: '0.45rem' }}>
                    {conn.chat_model && <div>Chat: <code>{conn.chat_model}</code></div>}
                    {conn.embedding_model && <div>Embedding: <code>{conn.embedding_model}</code></div>}
                    {conn.vision_model && <div>Vision: <code>{conn.vision_model}</code></div>}
                  </div>

                  {conn.last_test_status && (
                    <div style={{ marginTop: '0.4rem', fontSize: '0.76rem', display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                      {conn.last_test_status === 'ok' ? (
                        <span className="badge badge-success">
                          <CheckCircle2 size={11} /> Connected
                        </span>
                      ) : (
                        <span
                          className="badge badge-danger"
                          style={{ whiteSpace: 'normal', wordBreak: 'break-word', lineHeight: 1.35 }}
                          title={conn.last_test_error}
                        >
                          <XCircle size={11} style={{ flexShrink: 0 }} /> Error:{' '}
                          {conn.last_test_error?.slice(0, 220)}
                        </span>
                      )}
                    </div>
                  )}

                  <div style={{ display: 'flex', gap: '0.35rem', flexWrap: 'wrap', marginTop: '0.65rem' }}>
                    <button
                      className="btn btn-secondary btn-sm"
                      onClick={() => handleTest(conn.id)}
                      disabled={testingId === conn.id}
                    >
                      <PlugZap size={13} />
                      {testingId === conn.id ? 'Testing...' : 'Test'}
                    </button>
                    {conn.chat_model && !conn.is_default_chat && (
                      <button
                        className="btn btn-secondary btn-sm"
                        onClick={() => handleSetDefault(conn.id, { is_default_chat: true })}
                      >
                        <Star size={13} /> Default Chat
                      </button>
                    )}
                    {conn.embedding_model && !conn.is_default_embedding && (
                      <button
                        className="btn btn-secondary btn-sm"
                        onClick={() => handleSetDefault(conn.id, { is_default_embedding: true })}
                      >
                        Default Embed
                      </button>
                    )}
                    <button className="btn btn-ghost btn-sm" onClick={() => handleEdit(conn)}>
                      <Edit3 size={13} /> Edit
                    </button>
                    <button className="btn btn-ghost btn-sm" onClick={() => handleDelete(conn.id)}>
                      <Trash2 size={13} color="var(--danger)" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default AIModelsPage;
