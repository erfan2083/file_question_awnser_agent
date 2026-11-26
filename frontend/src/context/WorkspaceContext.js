import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { workspacesApi } from '../services/api';
import { useAuth } from './AuthContext';

const WorkspaceContext = createContext(null);

export const WorkspaceProvider = ({ children }) => {
  const { isAuthenticated } = useAuth();
  const [workspaces, setWorkspaces] = useState([]);
  const [activeWorkspace, setActiveWorkspace] = useState(null);
  const [collections, setCollections] = useState([]);
  const [loading, setLoading] = useState(false);

  const loadCollections = useCallback(async (wsId) => {
    if (!wsId) {
      setCollections([]);
      return;
    }
    try {
      const res = await workspacesApi.collections(wsId);
      setCollections(Array.isArray(res.data) ? res.data : res.data.results || []);
    } catch {
      setCollections([]);
    }
  }, []);

  const refreshWorkspaces = useCallback(async () => {
    if (!isAuthenticated) {
      setWorkspaces([]);
      setActiveWorkspace(null);
      setCollections([]);
      return;
    }
    setLoading(true);
    try {
      const res = await workspacesApi.list();
      const list = Array.isArray(res.data) ? res.data : res.data.results || [];
      setWorkspaces(list);
      const savedId = Number(localStorage.getItem('kf_workspace_id'));
      const current = list.find((w) => w.id === savedId) || list[0] || null;
      setActiveWorkspace(current);
      if (current) {
        localStorage.setItem('kf_workspace_id', String(current.id));
        loadCollections(current.id);
      }
    } finally {
      setLoading(false);
    }
  }, [isAuthenticated, loadCollections]);

  useEffect(() => {
    refreshWorkspaces();
  }, [refreshWorkspaces]);

  const switchWorkspace = (ws) => {
    setActiveWorkspace(ws);
    if (ws) {
      localStorage.setItem('kf_workspace_id', String(ws.id));
      loadCollections(ws.id);
    }
  };

  const myRole = activeWorkspace?.my_role || (loading ? '...' : 'VIEWER');
  const canEdit = ['OWNER', 'ADMIN', 'EDITOR'].includes(myRole);
  const isAdmin = ['OWNER', 'ADMIN'].includes(myRole);
  const isOwner = myRole === 'OWNER';

  return (
    <WorkspaceContext.Provider
      value={{
        workspaces,
        activeWorkspace,
        collections,
        loading,
        myRole,
        canEdit,
        isAdmin,
        isOwner,
        switchWorkspace,
        refreshWorkspaces,
        refreshCollections: () => loadCollections(activeWorkspace?.id),
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
};

export const useWorkspace = () => useContext(WorkspaceContext);
