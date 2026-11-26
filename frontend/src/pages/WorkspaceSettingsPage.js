import React, { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from 'react-query';
import { Plus, Shield, Trash2, UserPlus } from 'lucide-react';
import { workspacesApi } from '../services/api';
import { useWorkspace } from '../context/WorkspaceContext';
import { useToast } from '../context/ToastContext';

const WorkspaceSettingsPage = () => {
  const {
    activeWorkspace,
    collections,
    canEdit,
    isAdmin,
    isOwner,
    refreshWorkspaces,
    refreshCollections,
    switchWorkspace,
  } = useWorkspace();
  const { showToast } = useToast();
  const queryClient = useQueryClient();

  const [newWsName, setNewWsName] = useState('');
  const [newWsDesc, setNewWsDesc] = useState('');
  const [newColName, setNewColName] = useState('');
  const [editName, setEditName] = useState(activeWorkspace?.name || '');
  const [editDesc, setEditDesc] = useState(activeWorkspace?.description || '');
  const [inviteForm, setInviteForm] = useState({ username: '', email: '', role: 'EDITOR' });

  useEffect(() => {
    setEditName(activeWorkspace?.name || '');
    setEditDesc(activeWorkspace?.description || '');
  }, [activeWorkspace]);

  const { data: members = [] } = useQuery(
    ['ws-members', activeWorkspace?.id],
    () => workspacesApi.members(activeWorkspace.id).then((res) => res.data),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: invitations = [] } = useQuery(
    ['ws-invites', activeWorkspace?.id],
    () => workspacesApi.invitations(activeWorkspace.id).then((res) => res.data),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const { data: activities = [] } = useQuery(
    ['ws-activities', activeWorkspace?.id],
    () => workspacesApi.activities(activeWorkspace.id, 30).then((res) => res.data),
    { enabled: Boolean(activeWorkspace?.id) }
  );

  const handleCreateWorkspace = async (e) => {
    e.preventDefault();
    if (!newWsName.trim()) return;
    try {
      const res = await workspacesApi.create({ name: newWsName.trim(), description: newWsDesc });
      setNewWsName('');
      setNewWsDesc('');
      await refreshWorkspaces();
      switchWorkspace(res.data);
      showToast(`Created workspace "${res.data.name}"`, 'success');
    } catch {
      showToast('Could not create workspace.', 'error');
    }
  };

  const handleUpdateWorkspace = async (e) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    try {
      await workspacesApi.update(activeWorkspace.id, {
        name: editName || activeWorkspace.name,
        description: editDesc,
      });
      await refreshWorkspaces();
      showToast('Workspace updated.', 'success');
    } catch (err) {
      showToast(err.response?.data?.error || 'Update failed', 'error');
    }
  };

  const handleDeleteWorkspace = async () => {
    if (!activeWorkspace || activeWorkspace.is_personal) return;
    try {
      await workspacesApi.delete(activeWorkspace.id);
      await refreshWorkspaces();
      showToast('Workspace deleted.', 'success');
    } catch (err) {
      showToast(err.response?.data?.error || 'Delete failed', 'error');
    }
  };

  const handleInvite = async (e) => {
    e.preventDefault();
    if (!activeWorkspace) return;
    const username = inviteForm.username.trim();
    const email = inviteForm.email.trim();
    if (!username && !email) {
      showToast('Enter a username or email address to invite.', 'warning');
      return;
    }
    if (email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      showToast('Enter a valid email address.', 'warning');
      return;
    }
    try {
      await workspacesApi.invite(activeWorkspace.id, {
        username: username || undefined,
        email: email || undefined,
        role: inviteForm.role,
      });
      setInviteForm({ username: '', email: '', role: 'EDITOR' });
      queryClient.invalidateQueries(['ws-invites', activeWorkspace.id]);
      queryClient.invalidateQueries(['ws-activities', activeWorkspace.id]);
      showToast('Invitation sent!', 'success');
    } catch (err) {
      const data = err.response?.data;
      const msg =
        data?.email?.[0] ||
        data?.username?.[0] ||
        data?.non_field_errors?.[0] ||
        data?.error ||
        'Invitation failed';
      showToast(String(msg), 'error');
    }
  };

  const handleCreateCollection = async (e) => {
    e.preventDefault();
    if (!activeWorkspace || !newColName.trim()) return;
    try {
      await workspacesApi.createCollection(activeWorkspace.id, { name: newColName.trim() });
      setNewColName('');
      refreshCollections();
      refreshWorkspaces();
      queryClient.invalidateQueries(['ws-activities', activeWorkspace.id]);
      showToast('Collection created.', 'success');
    } catch (err) {
      const msg = err.response?.data?.error || err.response?.data?.name?.[0] || 'Could not create collection.';
      showToast(String(msg), 'error');
    }
  };

  const handleDeleteCollection = async (col) => {
    if (!activeWorkspace) return;
    try {
      await workspacesApi.deleteCollection(activeWorkspace.id, col.id);
      refreshCollections();
      refreshWorkspaces();
      showToast(`Deleted collection "${col.name}".`, 'success');
    } catch {
      showToast('Could not delete collection.', 'error');
    }
  };

  const handleRoleChange = async (memberId, role) => {
    try {
      await workspacesApi.updateMemberRole(activeWorkspace.id, memberId, role);
      queryClient.invalidateQueries(['ws-members', activeWorkspace.id]);
      showToast('Member role updated.', 'success');
    } catch (err) {
      showToast(err.response?.data?.error || 'Role update failed', 'error');
    }
  };

  const handleRemoveMember = async (memberId) => {
    try {
      await workspacesApi.removeMember(activeWorkspace.id, memberId);
      queryClient.invalidateQueries(['ws-members', activeWorkspace.id]);
      showToast('Member removed.', 'success');
    } catch (err) {
      showToast(err.response?.data?.error || 'Remove failed', 'error');
    }
  };

  return (
    <div>
      <div className="page-header">
        <div>
          <h1 className="page-title">Workspaces & Team Collaboration</h1>
          <p className="page-subtitle">
            Manage isolated workspaces, member roles (Owner, Admin, Editor, Viewer), invitations, and audit logs
          </p>
        </div>
      </div>

      <div className="grid-2" style={{ marginBottom: '1rem' }}>
        <form className="card" onSubmit={handleCreateWorkspace}>
          <div className="card-title" style={{ marginBottom: '0.6rem' }}>
            <Plus size={15} style={{ verticalAlign: 'middle', marginInlineEnd: 5 }} />
            Create New Team Workspace
          </div>
          <div className="form-group">
            <label className="form-label">Workspace Name</label>
            <input
              className="input"
              required
              placeholder="e.g. AI Research Lab"
              value={newWsName}
              onChange={(e) => setNewWsName(e.target.value)}
            />
          </div>
          <div className="form-group">
            <label className="form-label">Description</label>
            <input
              className="input"
              placeholder="Isolated knowledge space for..."
              value={newWsDesc}
              onChange={(e) => setNewWsDesc(e.target.value)}
            />
          </div>
          <button className="btn btn-primary" type="submit">Create Workspace</button>
        </form>

        {activeWorkspace && (
          <form className="card" onSubmit={handleUpdateWorkspace}>
            <div className="card-header">
              <span className="card-title">Active Workspace Settings</span>
              <span className="badge badge-primary">{activeWorkspace.my_role}</span>
            </div>
            <div className="form-group">
              <label className="form-label">Name</label>
              <input
                className="input"
                disabled={!isAdmin}
                value={editName}
                onChange={(e) => setEditName(e.target.value)}
                placeholder={activeWorkspace.name}
              />
            </div>
            <div className="form-group">
              <label className="form-label">Description</label>
              <input
                className="input"
                disabled={!isAdmin}
                value={editDesc}
                onChange={(e) => setEditDesc(e.target.value)}
                placeholder={activeWorkspace.description}
              />
            </div>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              {isAdmin && <button className="btn btn-secondary" type="submit">Save Settings</button>}
              {isOwner && !activeWorkspace.is_personal && (
                <button type="button" className="btn btn-danger" onClick={handleDeleteWorkspace}>
                  <Trash2 size={14} /> Delete Workspace
                </button>
              )}
            </div>
          </form>
        )}
      </div>

      <div className="grid-2">
        <div className="card">
          <div className="card-header">
            <span className="card-title">
              <Shield size={15} style={{ verticalAlign: 'middle', marginInlineEnd: 5 }} />
              Members & Access Control ({members.length})
            </span>
          </div>

          {isAdmin && (
            <form onSubmit={handleInvite} className="surface-subtle" style={{ padding: '0.75rem', marginBottom: '0.85rem' }}>
              <div className="form-label" style={{ marginBottom: '0.35rem' }}>
                <UserPlus size={13} style={{ verticalAlign: 'middle', marginInlineEnd: 4 }} />
                Invite Member
              </div>
              <div style={{ display: 'flex', gap: '0.4rem', flexWrap: 'wrap' }}>
                <input
                  className="input"
                  style={{ flex: 1, minWidth: 120 }}
                  placeholder="Username"
                  value={inviteForm.username}
                  onChange={(e) => setInviteForm({ ...inviteForm, username: e.target.value })}
                />
                <input
                  className="input"
                  style={{ flex: 1, minWidth: 140 }}
                  placeholder="or Email"
                  value={inviteForm.email}
                  onChange={(e) => setInviteForm({ ...inviteForm, email: e.target.value })}
                />
                <select
                  className="select"
                  style={{ width: 'auto' }}
                  value={inviteForm.role}
                  onChange={(e) => setInviteForm({ ...inviteForm, role: e.target.value })}
                >
                  <option value="ADMIN">Admin</option>
                  <option value="EDITOR">Editor</option>
                  <option value="VIEWER">Viewer</option>
                </select>
                <button className="btn btn-primary btn-sm" type="submit">Invite</button>
              </div>
            </form>
          )}

          {members.map((m) => (
            <div
              key={m.id}
              className="divider-row"
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                padding: '0.5rem 0',
              }}
            >
              <div>
                <strong>{m.user?.username}</strong>
                <div className="text-muted" style={{ fontSize: '0.75rem' }}>{m.user?.email}</div>
              </div>
              <div style={{ display: 'flex', gap: '0.4rem', alignItems: 'center' }}>
                {isAdmin && m.role !== 'OWNER' ? (
                  <>
                    <select
                      className="select"
                      style={{ width: 'auto', padding: '0.22rem 0.45rem', fontSize: '0.78rem' }}
                      value={m.role}
                      onChange={(e) => handleRoleChange(m.id, e.target.value)}
                    >
                      <option value="ADMIN">Admin</option>
                      <option value="EDITOR">Editor</option>
                      <option value="VIEWER">Viewer</option>
                    </select>
                    <button className="btn btn-ghost btn-sm" onClick={() => handleRemoveMember(m.id)}>
                      <Trash2 size={13} color="var(--danger)" />
                    </button>
                  </>
                ) : (
                  <span className="badge badge-primary">{m.role}</span>
                )}
              </div>
            </div>
          ))}

          {invitations.length > 0 && (
            <div style={{ marginTop: '0.9rem' }}>
              <div className="form-label">Invitations</div>
              {invitations.map((inv) => (
                <div key={inv.id} style={{ fontSize: '0.8rem', padding: '0.35rem 0', display: 'flex', justifyContent: 'space-between' }}>
                  <span>{inv.email} ({inv.role})</span>
                  <span className="badge badge-neutral">{inv.status}</span>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="card">
          <div className="card-title" style={{ marginBottom: '0.6rem' }}>Workspace Activity Audit Log</div>
          {activities.length === 0 ? (
            <div className="text-muted" style={{ fontSize: '0.84rem' }}>No activity recorded yet.</div>
          ) : (
            <div style={{ maxHeight: 400, overflowY: 'auto' }}>
              {activities.map((a) => (
                <div key={a.id} className="divider-row" style={{ padding: '0.45rem 0', fontSize: '0.8rem' }}>
                  <div>
                    <strong>{a.actor_name}</strong> • {a.action_type.replace(/_/g, ' ')}
                  </div>
                  <div className="text-muted">
                    {a.target_title} • {new Date(a.created_at).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {activeWorkspace && (
        <div className="card" style={{ marginTop: '1rem' }}>
          <div className="card-header">
            <span className="card-title">Collections ({collections.length})</span>
          </div>
          {canEdit && (
            <form onSubmit={handleCreateCollection} style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.85rem' }}>
              <input
                className="input"
                placeholder="New collection name..."
                value={newColName}
                onChange={(e) => setNewColName(e.target.value)}
              />
              <button className="btn btn-primary btn-sm" type="submit">
                <Plus size={14} /> Add Collection
              </button>
            </form>
          )}
          {collections.length === 0 ? (
            <div className="text-muted" style={{ fontSize: '0.84rem' }}>No collections in this workspace yet.</div>
          ) : (
            <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
              {collections.map((c) => (
                <div
                  key={c.id}
                  className="surface-subtle"
                  style={{
                    padding: '0.45rem 0.75rem',
                    display: 'inline-flex',
                    alignItems: 'center',
                    gap: '0.5rem',
                    fontSize: '0.83rem',
                  }}
                >
                  <strong>{c.name}</strong>
                  <span className="badge badge-neutral">{c.document_count} docs</span>
                  {canEdit && (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ padding: 2 }}
                      onClick={() => handleDeleteCollection(c)}
                      title="Delete collection"
                    >
                      <Trash2 size={13} color="var(--danger)" />
                    </button>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export default WorkspaceSettingsPage;
