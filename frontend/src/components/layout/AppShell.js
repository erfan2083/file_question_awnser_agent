import React, { useEffect, useState } from 'react';
import {
  BarChart3,
  Bell,
  BookOpen,
  Compass,
  Cpu,
  FileText,
  GitCompare,
  GraduationCap,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Moon,
  Network,
  Plus,
  Search,
  Settings,
  StickyNote,
  Sun,
} from 'lucide-react';
import { NavLink, useLocation, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from 'react-query';
import { useAuth } from '../../context/AuthContext';
import { useWorkspace } from '../../context/WorkspaceContext';
import { useLanguage } from '../../context/LanguageContext';
import { useTheme } from '../../context/ThemeContext';
import { useToast } from '../../context/ToastContext';
import { notificationsApi, workspacesApi } from '../../services/api';
import QuickUploadModal from '../common/QuickUploadModal';
import CitationInspectorModal from '../common/CitationInspectorModal';
import BrandLogo from '../common/BrandLogo';

const AppShell = ({ children, activeCitation, onCloseCitation }) => {
  const { user, pendingInvitations, logout, refreshProfile } = useAuth();
  const {
    workspaces,
    activeWorkspace,
    myRole,
    canEdit,
    switchWorkspace,
    refreshWorkspaces,
  } = useWorkspace();
  const { lang, t, toggleLanguage } = useLanguage();
  const { isDark, toggleTheme } = useTheme();
  const { showToast } = useToast();
  const navigate = useNavigate();
  const location = useLocation();
  const queryClient = useQueryClient();

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [quickSearch, setQuickSearch] = useState('');

  useEffect(() => {
    setNotifOpen(false);
    setSidebarOpen(false);
  }, [location.pathname]);

  const { data: notifData, refetch: refetchNotifs } = useQuery(
    ['notifications'],
    () => notificationsApi.list().then((res) => res.data),
    { enabled: Boolean(user), refetchInterval: 20000 }
  );

  const notifications = notifData?.results || [];
  const unreadCount = notifData?.unread_count || 0;

  const handleGlobalSearch = (e) => {
    e.preventDefault();
    if (!quickSearch.trim()) return;
    navigate(`/search?q=${encodeURIComponent(quickSearch.trim())}`);
  };

  const handleMarkAllRead = async () => {
    await notificationsApi.markAllRead();
    refetchNotifs();
  };

  const handleRespondInvite = async (token, decision) => {
    try {
      await workspacesApi.respondInvitation(token, decision);
      showToast(`Invitation ${decision}ed.`, 'success');
      refreshProfile();
      refreshWorkspaces();
      queryClient.invalidateQueries('notifications');
    } catch {
      showToast('Failed to respond to invitation.', 'error');
    }
  };

  const navItems = [
    { to: '/dashboard', label: t('dashboard'), icon: LayoutDashboard },
    { to: '/documents', label: t('documents'), icon: FileText },
    { to: '/chat', label: t('chat'), icon: MessageSquare },
    { to: '/search', label: t('search'), icon: Search },
    { to: '/compare', label: t('compare'), icon: GitCompare },
    { to: '/knowledge', label: t('knowledge'), icon: Network },
    { to: '/research', label: t('research'), icon: Compass },
    { to: '/learning', label: t('learning'), icon: GraduationCap },
    { to: '/notes', label: t('notes'), icon: StickyNote },
    { to: '/analytics', label: t('analytics'), icon: BarChart3 },
    { to: '/ai-models', label: t('aiModels'), icon: Cpu },
    { to: '/workspace', label: t('workspace'), icon: Settings },
  ];

  return (
    <div className="app-shell">
      {sidebarOpen && (
        <div
          className="sidebar-scrim"
          onClick={() => setSidebarOpen(false)}
          aria-hidden="true"
        />
      )}
      <aside className={`app-sidebar ${sidebarOpen ? 'open' : ''}`}>
        <div className="sidebar-brand">
          <BrandLogo size={36} glow />
          <div className="brand-text">
            <strong>{t('brand')}</strong>
            <small>{t('tagline')}</small>
          </div>
        </div>

        <div className="ws-switcher-box">
          <select
            className="ws-select"
            value={activeWorkspace?.id || ''}
            onChange={(e) => {
              const found = workspaces.find((w) => w.id === Number(e.target.value));
              if (found) switchWorkspace(found);
            }}
            aria-label="Active Workspace"
          >
            {workspaces.map((ws) => (
              <option key={ws.id} value={ws.id}>
                {ws.name} {ws.is_personal ? '(Personal)' : ''}
              </option>
            ))}
          </select>
          <div className="ws-meta-row">
            <span>Role: {myRole}</span>
            <span>{activeWorkspace?.document_count || 0} docs</span>
          </div>
        </div>

        <nav className="sidebar-nav">
          {navItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}
                onClick={() => setSidebarOpen(false)}
              >
                <Icon size={17} />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="sidebar-footer">
          {canEdit && (
            <button
              className="btn btn-primary"
              style={{ width: '100%' }}
              onClick={() => setUploadOpen(true)}
            >
              <Plus size={16} />
              {t('quickUpload')}
            </button>
          )}
          <div className="sidebar-user-row">
            <span style={{ overflow: 'hidden', textOverflow: 'ellipsis' }}>
              <BookOpen size={13} style={{ verticalAlign: 'middle', marginInlineEnd: 4 }} />
              {user?.username}
            </span>
            <button
              className="btn btn-ghost btn-sm"
              style={{ padding: '0.25rem 0.5rem' }}
              onClick={logout}
              title={t('logout')}
            >
              <LogOut size={14} />
            </button>
          </div>
        </div>
      </aside>

      <div className="app-main">
        <header className="app-topbar">
          <button
            className="icon-btn mobile-menu-btn"
            onClick={() => setSidebarOpen((v) => !v)}
            aria-label="Toggle Menu"
          >
            <Menu size={18} />
          </button>

          <form className="topbar-search" onSubmit={handleGlobalSearch}>
            <Search size={15} />
            <input
              value={quickSearch}
              onChange={(e) => setQuickSearch(e.target.value)}
              placeholder={t('searchPlaceholder')}
            />
          </form>

          <div className="topbar-actions">
            <button
              className="icon-btn"
              onClick={toggleTheme}
              title={isDark ? 'Switch to Apple Daylight mode' : 'Switch to Cosmic Dark mode'}
              aria-label={isDark ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
            >
              {isDark ? <Sun size={16} /> : <Moon size={16} />}
            </button>

            <button
              className="btn btn-secondary btn-sm"
              onClick={toggleLanguage}
              title="Switch UI Language (English / فارسی)"
            >
              {lang === 'en' ? 'فارسی' : 'EN'}
            </button>

            <div style={{ position: 'relative' }}>
              <button
                className="icon-btn"
                onClick={() => setNotifOpen((v) => !v)}
                aria-label="Notifications"
              >
                <Bell size={17} />
                {(unreadCount + pendingInvitations.length) > 0 && (
                  <span className="notif-dot">{unreadCount + pendingInvitations.length}</span>
                )}
              </button>

              {notifOpen && (
                <div className="dropdown-panel">
                  <div
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      marginBottom: '0.6rem',
                    }}
                  >
                    <strong>Notifications</strong>
                    {unreadCount > 0 && (
                      <button className="btn btn-ghost btn-sm" onClick={handleMarkAllRead}>
                        Mark all read
                      </button>
                    )}
                  </div>

                  {pendingInvitations.map((inv) => (
                    <div
                      key={inv.id}
                      className="highlight-banner"
                      style={{
                        padding: '0.65rem',
                        marginBottom: '0.5rem',
                        fontSize: '0.8rem',
                      }}
                    >
                      <div>
                        <strong>{inv.workspace_name}</strong> invite ({inv.role})
                      </div>
                      <div style={{ display: 'flex', gap: '0.4rem', marginTop: '0.4rem' }}>
                        <button
                          className="btn btn-primary btn-sm"
                          onClick={() => handleRespondInvite(inv.token, 'accept')}
                        >
                          Accept
                        </button>
                        <button
                          className="btn btn-secondary btn-sm"
                          onClick={() => handleRespondInvite(inv.token, 'decline')}
                        >
                          Decline
                        </button>
                      </div>
                    </div>
                  ))}

                  {notifications.length === 0 && pendingInvitations.length === 0 ? (
                    <div className="text-muted" style={{ fontSize: '0.82rem', padding: '0.75rem 0' }}>
                      You are all caught up.
                    </div>
                  ) : (
                    notifications.slice(0, 12).map((n) => (
                      <div
                        key={n.id}
                        className="divider-row"
                        style={{
                          padding: '0.55rem',
                          borderRadius: '8px',
                          background: n.is_read ? 'transparent' : 'var(--bg-subtle)',
                          fontSize: '0.8rem',
                          cursor: 'pointer',
                        }}
                        onClick={async () => {
                          if (!n.is_read) {
                            await notificationsApi.markRead(n.id);
                            refetchNotifs();
                          }
                          if (n.target_type === 'document' && n.target_id) {
                            setNotifOpen(false);
                            navigate(`/documents/${n.target_id}`);
                          }
                        }}
                      >
                        <div style={{ fontWeight: n.is_read ? 500 : 700 }}>{n.title}</div>
                        {n.message && <div className="text-muted">{n.message}</div>}
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="app-content">{children}</main>
      </div>

      <QuickUploadModal open={uploadOpen} onClose={() => setUploadOpen(false)} />
      <CitationInspectorModal citation={activeCitation} onClose={onCloseCitation} />
    </div>
  );
};

export default AppShell;
