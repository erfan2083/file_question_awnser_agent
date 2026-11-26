import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Eye, EyeOff, Globe, Sparkles } from 'lucide-react';
import BlackHoleCanvas from '../components/auth/BlackHoleCanvas';
import { useAuth } from '../context/AuthContext';
import { useLanguage } from '../context/LanguageContext';
import { useToast } from '../context/ToastContext';

const DIVE_DURATION_MS = 2250;

function smoothstep(edge0, edge1, x) {
  const r = Math.min(1, Math.max(0, (x - edge0) / (edge1 - edge0)));
  return r * r * (3 - 2 * r);
}

const AuthPage = () => {
  const { login, register, demoLogin, commitAuthSession } = useAuth();
  const { lang, isRTL, t, toggleLanguage } = useLanguage();
  const { showToast } = useToast();

  const [mode, setMode] = useState('login');
  const [form, setForm] = useState({
    username: '',
    email: '',
    password: '',
    first_name: '',
    last_name: '',
  });
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [diving, setDiving] = useState(false);
  const [diveProgress, setDiveProgress] = useState(0);

  const cardRef = useRef(null);
  const diveRafRef = useRef(0);
  const holeRef = useRef({
    openX: 34,
    openY: 54.5,
    holeX: 34,
    holeY: 54.5,
    plunge: 0,
    progress: 0,
  });

  useEffect(() => {
    return () => {
      cancelAnimationFrame(diveRafRef.current);
    };
  }, []);

  const handleHoleCoords = useCallback((coords) => {
    holeRef.current = coords;
  }, []);

  const triggerHorizonDive = useCallback(
    (authData, welcomeMsg) => {
      const reducedMotion =
        typeof window.matchMedia === 'function' &&
        window.matchMedia('(prefers-reduced-motion: reduce)').matches;

      if (reducedMotion) {
        commitAuthSession(authData);
        showToast(welcomeMsg, 'success');
        return;
      }

      const cardEl = cardRef.current;
      const rect = cardEl ? cardEl.getBoundingClientRect() : null;
      const cardCenterX = rect ? rect.left + rect.width / 2 : window.innerWidth / 2;
      const cardCenterY = rect ? rect.top + rect.height / 2 : window.innerHeight / 2;

      setDiving(true);
      const start = performance.now();

      const step = (now) => {
        const tRaw = Math.min(1, (now - start) / DIVE_DURATION_MS);
        const eased =
          tRaw < 0.5 ? 4 * tRaw * tRaw * tRaw : 1 - Math.pow(-2 * tRaw + 2, 3) / 2;

        setDiveProgress(eased);

        if (cardEl) {
          const s = smoothstep(0, 0.36, eased);
          const targetX = (holeRef.current.openX / 100) * window.innerWidth;
          const targetY = (holeRef.current.openY / 100) * window.innerHeight;
          const dx = targetX - cardCenterX;
          const dy = targetY - cardCenterY;
          const pull = Math.pow(s, 1.35);
          const tx = dx * pull;
          const ty = dy * pull;
          const angle = Math.atan2(dy, dx);
          const stretchX = 1 + 4 * Math.pow(s, 9);
          const stretchY = Math.max(0.05, 1 - 0.7 * Math.pow(s, 6));
          const shrink = Math.max(0.18, 1 - 0.72 * Math.pow(s, 2.2));

          cardEl.style.transform = `translate3d(${tx.toFixed(2)}px, ${ty.toFixed(2)}px, 0) scale(${shrink.toFixed(4)}) rotate(${angle.toFixed(4)}rad) scale(${stretchX.toFixed(4)}, ${stretchY.toFixed(4)}) rotate(${(-angle).toFixed(4)}rad)`;

          const glow = Math.min(1, s / 0.3) * (1 - s * s);
          const bx = (tx + 0.6 * ty) * 0.1 * glow;
          const by = (ty - 0.6 * tx) * 0.1 * glow;
          cardEl.style.filter = `sepia(${s.toFixed(3)}) saturate(${(1 + 2 * s).toFixed(3)}) hue-rotate(${(-30 * s).toFixed(1)}deg) brightness(${(1 - 0.55 * s).toFixed(3)}) blur(${(s * s * 1.5).toFixed(2)}px) drop-shadow(${bx.toFixed(1)}px ${by.toFixed(1)}px 4px rgba(255, 150, 70, ${(0.35 * glow).toFixed(3)})) drop-shadow(${(bx * 2).toFixed(1)}px ${(by * 2).toFixed(1)}px 8px rgba(255, 120, 50, ${(0.22 * glow).toFixed(3)}))`;
          cardEl.style.opacity = String(Math.max(0, 1 - s * s));
        }

        if (tRaw < 1) {
          diveRafRef.current = requestAnimationFrame(step);
        } else {
          commitAuthSession(authData);
          showToast(welcomeMsg, 'success');
        }
      };

      diveRafRef.current = requestAnimationFrame(step);
    },
    [commitAuthSession, showToast]
  );

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (submitting || diving) return;
    setSubmitting(true);
    try {
      const authData =
        mode === 'login'
          ? await login(
              { username: form.username, password: form.password },
              { deferCommit: true }
            )
          : await register(form, { deferCommit: true });

      triggerHorizonDive(authData, 'Welcome to KnowFlow AI!');
    } catch (err) {
      const msg =
        err.response?.data?.error ||
        err.response?.data?.username?.[0] ||
        err.response?.data?.email?.[0] ||
        err.response?.data?.password?.[0] ||
        'Authentication failed';
      setSubmitting(false);
      showToast(String(msg), 'error');
    }
  };

  const handleDemo = async () => {
    if (submitting || diving) return;
    setSubmitting(true);
    try {
      const authData = await demoLogin({ deferCommit: true });
      triggerHorizonDive(authData, 'Signed into Demo Workspace!');
    } catch {
      setSubmitting(false);
      showToast('Demo sign-in failed. Make sure backend is running.', 'error');
    }
  };

  const targetProgress = diving
    ? diveProgress
    : submitting
      ? 0.09
      : mode === 'register'
        ? 0.045
        : 0;

  return (
    <div className="auth-stage" data-diving={diving ? 'true' : undefined}>
      <BlackHoleCanvas
        targetProgress={targetProgress}
        diving={diving}
        isRTL={isRTL}
        onHoleCoords={handleHoleCoords}
        onShipClick={handleDemo}
      />

      <header className="auth-header">
        <div className="auth-brand-pill">
          <span className="auth-brand-mark" aria-hidden="true">
            K
          </span>
          <span className="auth-brand-name">{t('brand')}</span>
        </div>

        <button
          type="button"
          className="auth-lang-btn"
          onClick={toggleLanguage}
          disabled={diving}
          title="Switch UI Language (English / فارسی)"
        >
          <Globe size={14} />
          <span>{lang === 'en' ? 'فارسی' : 'EN'}</span>
        </button>
      </header>

      <main className="auth-layout">
        <div ref={cardRef} className="auth-glass-card">
          <div className="auth-card-head">
            <div className="auth-orb-badge" aria-hidden="true">
              <span className="auth-orb-core">K</span>
            </div>
            <h1 className="auth-title">KnowFlow AI</h1>
            <p className="auth-subtitle">
              AI-Powered Knowledge Management &amp; Research Platform
            </p>
          </div>

          <div className="auth-segmented" role="tablist" aria-label="Authentication mode">
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'login'}
              className={`auth-segmented-btn ${mode === 'login' ? 'active' : ''}`}
              onClick={() => setMode('login')}
              disabled={submitting || diving}
            >
              Sign In
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === 'register'}
              className={`auth-segmented-btn ${mode === 'register' ? 'active' : ''}`}
              onClick={() => setMode('register')}
              disabled={submitting || diving}
            >
              Create Account
            </button>
          </div>

          <form onSubmit={handleSubmit}>
            <div className="auth-field">
              <label className="auth-label" htmlFor="auth-username">
                {mode === 'login' ? 'Username or Email' : 'Username'}
              </label>
              <input
                id="auth-username"
                className="auth-input"
                required
                value={form.username}
                onChange={(e) => setForm({ ...form, username: e.target.value })}
                placeholder="e.g. erfan"
                autoComplete="username"
                disabled={submitting || diving}
              />
            </div>

            {mode === 'register' && (
              <>
                <div className="auth-field">
                  <label className="auth-label" htmlFor="auth-email">
                    Email
                  </label>
                  <input
                    id="auth-email"
                    className="auth-input"
                    type="email"
                    required
                    value={form.email}
                    onChange={(e) => setForm({ ...form, email: e.target.value })}
                    placeholder="you@example.com"
                    autoComplete="email"
                    disabled={submitting || diving}
                  />
                </div>
                <div className="grid-2">
                  <div className="auth-field">
                    <label className="auth-label" htmlFor="auth-first-name">
                      First Name
                    </label>
                    <input
                      id="auth-first-name"
                      className="auth-input"
                      value={form.first_name}
                      onChange={(e) => setForm({ ...form, first_name: e.target.value })}
                      autoComplete="given-name"
                      disabled={submitting || diving}
                    />
                  </div>
                  <div className="auth-field">
                    <label className="auth-label" htmlFor="auth-last-name">
                      Last Name
                    </label>
                    <input
                      id="auth-last-name"
                      className="auth-input"
                      value={form.last_name}
                      onChange={(e) => setForm({ ...form, last_name: e.target.value })}
                      autoComplete="family-name"
                      disabled={submitting || diving}
                    />
                  </div>
                </div>
              </>
            )}

            <div className="auth-field">
              <label className="auth-label" htmlFor="auth-password">
                Password
              </label>
              <div className="auth-password-wrap">
                <input
                  id="auth-password"
                  className="auth-input auth-input-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={6}
                  value={form.password}
                  onChange={(e) => setForm({ ...form, password: e.target.value })}
                  placeholder="••••••••"
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  disabled={submitting || diving}
                />
                <button
                  type="button"
                  className="auth-password-toggle"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  tabIndex={-1}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>

            <button
              type="submit"
              className="auth-btn-primary"
              disabled={submitting || diving}
            >
              {diving
                ? 'Entering Horizon...'
                : submitting
                  ? 'Please wait...'
                  : mode === 'login'
                    ? 'Sign In'
                    : 'Create Account'}
            </button>
          </form>

          <div className="auth-divider">
            <span>or</span>
          </div>

          <button
            type="button"
            className="auth-btn-secondary"
            onClick={handleDemo}
            disabled={submitting || diving}
          >
            <Sparkles size={15} />
            <span>Enter Instant Demo Workspace</span>
          </button>
        </div>
      </main>
    </div>
  );
};

export default AuthPage;
