import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { authApi } from '../services/api';

const AuthContext = createContext(null);

export const AuthProvider = ({ children }) => {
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
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadProfile();
  }, [loadProfile]);

  const handleAuthSuccess = (data) => {
    localStorage.setItem('kf_access_token', data.access);
    localStorage.setItem('kf_refresh_token', data.refresh);
    setUser(data.user);
    loadProfile();
  };

  const login = async (credentials) => {
    const res = await authApi.login(credentials);
    handleAuthSuccess(res.data);
    return res.data;
  };

  const register = async (payload) => {
    const res = await authApi.register(payload);
    handleAuthSuccess(res.data);
    return res.data;
  };

  const demoLogin = async () => {
    const res = await authApi.demoLogin();
    handleAuthSuccess(res.data);
    return res.data;
  };

  const logout = () => {
    localStorage.removeItem('kf_access_token');
    localStorage.removeItem('kf_refresh_token');
    localStorage.removeItem('kf_workspace_id');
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
        logout,
        refreshProfile: loadProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = () => useContext(AuthContext);
