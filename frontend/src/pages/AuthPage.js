import React, { useState } from 'react';
import { Sparkles } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useToast } from '../context/ToastContext';

const AuthPage = () => {
  const { login, register, demoLogin } = useAuth();
  const { showToast } = useToast();
  const [mode, setMode] = useState('login');
  const [form, setForm] = useState({
    username: '',
    email: '',
    password: '',
    first_name: '',
    last_name: '',
  });
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    try {
      if (mode === 'login') {
        await login({ username: form.username, password: form.password });
      } else {
        await register(form);
      }
      showToast('Welcome to KnowFlow AI!', 'success');
    } catch (err) {
      const msg =
        err.response?.data?.error ||
        err.response?.data?.username?.[0] ||
        err.response?.data?.email?.[0] ||
        'Authentication failed';
      showToast(String(msg), 'error');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDemo = async () => {
    setSubmitting(true);
    try {
      await demoLogin();
      showToast('Signed into Demo Workspace!', 'success');
    } catch {
      showToast('Demo sign-in failed. Make sure backend is running.', 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      style={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'linear-gradient(135deg, #0f172a 0%, #312e81 100%)',
        padding: '1.5rem',
      }}
    >
      <div className="card" style={{ maxWidth: 430, width: '100%', padding: '1.8rem' }}>
        <div style={{ textAlign: 'center', marginBottom: '1.4rem' }}>
          <div className="brand-logo" style={{ margin: '0 auto 0.65rem', width: 44, height: 44, fontSize: '1.2rem' }}>
            K
          </div>
          <h1 style={{ fontSize: '1.35rem', fontWeight: 700 }}>KnowFlow AI</h1>
          <p style={{ color: '#64748b', fontSize: '0.86rem' }}>
            AI-Powered Knowledge Management & Research Platform
          </p>
        </div>

        <div className="tab-bar" style={{ justifyContent: 'center' }}>
          <button
            className={`tab-btn ${mode === 'login' ? 'active' : ''}`}
            onClick={() => setMode('login')}
            type="button"
          >
            Sign In
          </button>
          <button
            className={`tab-btn ${mode === 'register' ? 'active' : ''}`}
            onClick={() => setMode('register')}
            type="button"
          >
            Create Account
          </button>
        </div>

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label className="form-label">
              {mode === 'login' ? 'Username or Email' : 'Username'}
            </label>
            <input
              className="input"
              required
              value={form.username}
              onChange={(e) => setForm({ ...form, username: e.target.value })}
              placeholder="e.g. erfan"
            />
          </div>

          {mode === 'register' && (
            <>
              <div className="form-group">
                <label className="form-label">Email</label>
                <input
                  className="input"
                  type="email"
                  required
                  value={form.email}
                  onChange={(e) => setForm({ ...form, email: e.target.value })}
                  placeholder="you@example.com"
                />
              </div>
              <div className="grid-2">
                <div className="form-group">
                  <label className="form-label">First Name</label>
                  <input
                    className="input"
                    value={form.first_name}
                    onChange={(e) => setForm({ ...form, first_name: e.target.value })}
                  />
                </div>
                <div className="form-group">
                  <label className="form-label">Last Name</label>
                  <input
                    className="input"
                    value={form.last_name}
                    onChange={(e) => setForm({ ...form, last_name: e.target.value })}
                  />
                </div>
              </div>
            </>
          )}

          <div className="form-group">
            <label className="form-label">Password</label>
            <input
              className="input"
              type="password"
              required
              minLength={6}
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
              placeholder="••••••••"
            />
          </div>

          <button
            className="btn btn-primary"
            style={{ width: '100%', marginTop: '0.4rem' }}
            disabled={submitting}
          >
            {submitting ? 'Please wait...' : mode === 'login' ? 'Sign In' : 'Create Account'}
          </button>
        </form>

        <div style={{ margin: '1rem 0', textAlign: 'center', color: '#94a3b8', fontSize: '0.8rem' }}>
          or
        </div>

        <button
          type="button"
          className="btn btn-secondary"
          style={{ width: '100%' }}
          onClick={handleDemo}
          disabled={submitting}
        >
          <Sparkles size={16} color="#4f46e5" />
          Enter Instant Demo Workspace
        </button>
      </div>
    </div>
  );
};

export default AuthPage;
