import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { useQueryClient } from 'react-query';
import { authApi } from '../services/api';

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
  const queryClient = useQueryClient();
  const [user, setUser] = useState(null);
  const [pendingInvitations, setPendingInvitations] = useState([]);
  const [loading, setLoading] = useState(true);

  const loadProfile = useCallback(async () => {
    const token = localStorage.getItem('kf_access_token');
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const res = await authApi.me();
      setUser(res.data.user);
      setPendingInvitations(res.data.pending_invitations || []);
    } catch (err) {
      localStorage.removeItem('kf_access_token');
      localStorage.removeItem('kf_refresh_token');
      queryClient.cancelQueries();
      queryClient.clear();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, [queryClient]);

  useEffect(() => {
    loadProfile();
  }, [loadProfile]);

  const persistTokens = (data) => {
    localStorage.setItem('kf_access_token', data.access);
    localStorage.setItem('kf_refresh_token', data.refresh);
  };

  const commitAuthSession = useCallback(
    (data) => {
      if (!data) return;
      persistTokens(data);
      setUser(data.user);
      loadProfile();
    },
    [loadProfile]
  );

  const login = async (credentials, options = {}) => {
    const res = await authApi.login(credentials);
    persistTokens(res.data);
    if (!options.deferCommit) {
      commitAuthSession(res.data);
    }
    return res.data;
  };

  const register = async (payload, options = {}) => {
    const res = await authApi.register(payload);
    persistTokens(res.data);
    if (!options.deferCommit) {
      commitAuthSession(res.data);
    }
    return res.data;
  };

  const demoLogin = async (options = {}) => {
    const res = await authApi.demoLogin();
    persistTokens(res.data);
    if (!options.deferCommit) {
      commitAuthSession(res.data);
    }
    return res.data;
  };

  const logout = () => {
    localStorage.removeItem('kf_access_token');
    localStorage.removeItem('kf_refresh_token');
    localStorage.removeItem('kf_workspace_id');
    queryClient.cancelQueries();
    queryClient.clear();
    setUser(null);
    setPendingInvitations([]);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        pendingInvitations,
        loading,
        isAuthenticated: Boolean(user),
        login,
        register,
        demoLogin,
        commitAuthSession,
        logout,
        refreshProfile: loadProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
