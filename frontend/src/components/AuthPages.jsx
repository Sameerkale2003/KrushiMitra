import React, { useState } from 'react';
import { Mail, Lock, User, LogIn, UserPlus, AlertCircle, Loader, Eye, EyeOff } from 'lucide-react';
import { loginUser, registerUser } from '../api';

export default function AuthPages({ mode, setMode, onAuthSuccess, LangSwitcher, lang, setLang }) {
  const isRegister = mode === 'register';

  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  const switchMode = (nextMode) => {
    setError('');
    setPassword('');
    setConfirmPassword('');
    setMode(nextMode);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');

    const cleanEmail = email.trim().toLowerCase();
    if (!cleanEmail || !password) {
      setError('Please enter your email and password.');
      return;
    }

    if (isRegister) {
      if (name.trim().length < 2) {
        setError('Name must be at least 2 characters.');
        return;
      }
      if (password.length < 6) {
        setError('Password must be at least 6 characters.');
        return;
      }
      if (password !== confirmPassword) {
        setError('Passwords do not match.');
        return;
      }
    }

    setLoading(true);
    try {
      const res = isRegister
        ? await registerUser({ name: name.trim(), email: cleanEmail, password })
        : await loginUser({ email: cleanEmail, password });
      if (res?.user) {
        onAuthSuccess(res.user);
      } else {
        setError('Authentication failed. Please try again.');
      }
    } catch (err) {
      setError(err.message || 'Authentication failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div style={{ minHeight: '100vh', position: 'relative', zIndex: 1, display: 'flex', flexDirection: 'column' }}>
      <div className="amb-tr" />
      <div className="amb-bl" />

      <nav className="glass-nav">
        <div style={{ maxWidth: 1200, margin: '0 auto', padding: '0 28px', height: 68, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
            <div style={{ width: 40, height: 40, borderRadius: 12, background: 'var(--neon-sage)', display: 'flex', alignItems: 'center', justifyContent: 'center', boxShadow: '0 0 20px rgba(74,222,128,0.35)', fontSize: 20 }}>🌾</div>
            <span className="df" style={{ fontSize: 22, fontWeight: 700, color: 'var(--text-primary)', letterSpacing: '-0.01em' }}>KrushiMitra</span>
          </div>
          {LangSwitcher && <LangSwitcher lang={lang} setLang={setLang} />}
        </div>
      </nav>

      <main style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '40px 20px' }}>
        <div className="gc a-si" style={{ width: '100%', maxWidth: 440, padding: '36px 34px' }}>
          <div style={{ textAlign: 'center', marginBottom: 26 }}>
            <div className="badge-sage" style={{ marginBottom: 14, display: 'inline-flex' }}>
              {isRegister ? '🌱 Farmer Onboarding' : '🔐 Secure Access'}
            </div>
            <h1 className="df" style={{ fontSize: 28, fontWeight: 700, color: 'var(--text-primary)', marginBottom: 6 }}>
              {isRegister ? 'Create your account' : 'Welcome back'}
            </h1>
            <p style={{ fontSize: 13.5, color: 'var(--text-secondary)' }}>
              {isRegister
                ? 'Register to access KrushiMitra AI & marketplace tools'
                : 'Sign in with your email and password to continue'}
            </p>
          </div>

          <div style={{ display: 'flex', gap: 6, background: 'rgba(10,22,14,0.8)', border: '1px solid var(--glass-border)', borderRadius: 12, padding: 4, marginBottom: 22 }}>
            <button
              type="button"
              onClick={() => switchMode('login')}
              style={{
                flex: 1, padding: '10px', borderRadius: 9, border: 'none', cursor: 'pointer',
                fontFamily: 'DM Sans, sans-serif', fontSize: 12, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase',
                background: !isRegister ? 'rgba(74,222,128,0.16)' : 'transparent',
                color: !isRegister ? 'var(--neon-sage)' : 'var(--text-secondary)',
                transition: 'all 0.2s',
              }}
            >
              Login
            </button>
            <button
              type="button"
              onClick={() => switchMode('register')}
              style={{
                flex: 1, padding: '10px', borderRadius: 9, border: 'none', cursor: 'pointer',
                fontFamily: 'DM Sans, sans-serif', fontSize: 12, fontWeight: 700, letterSpacing: '0.06em', textTransform: 'uppercase',
                background: isRegister ? 'rgba(74,222,128,0.16)' : 'transparent',
                color: isRegister ? 'var(--neon-sage)' : 'var(--text-secondary)',
                transition: 'all 0.2s',
              }}
            >
              Register
            </button>
          </div>

          <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
            {isRegister && (
              <div>
                <label className="gl" htmlFor="auth-name">Full Name</label>
                <div style={{ position: 'relative' }}>
                  <User size={15} style={{ position: 'absolute', left: 14, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
                  <input
                    id="auth-name"
                    type="text"
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Ramesh Patel"
                    className="gci"
                    style={{ paddingLeft: 40 }}
                    autoComplete="name"
                    required
                  />
                </div>
              </div>
            )}

            <div>
              <label className="gl" htmlFor="auth-email">Email ID</label>
              <div style={{ position: 'relative' }}>
                <Mail size={15} style={{ position: 'absolute', left: 14, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
                <input
                  id="auth-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="farmer@example.com"
                  className="gci"
                  style={{ paddingLeft: 40 }}
                  autoComplete="email"
                  required
                />
              </div>
            </div>

            <div>
              <label className="gl" htmlFor="auth-password">Password</label>
              <div style={{ position: 'relative' }}>
                <Lock size={15} style={{ position: 'absolute', left: 14, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
                <input
                  id="auth-password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={isRegister ? 'Minimum 6 characters' : 'Enter your password'}
                  className="gci"
                  style={{ paddingLeft: 40, paddingRight: 42 }}
                  autoComplete={isRegister ? 'new-password' : 'current-password'}
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((s) => !s)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  style={{
                    position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)',
                    background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', display: 'flex',
                  }}
                >
                  {showPassword ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
            </div>

            {isRegister && (
              <div>
                <label className="gl" htmlFor="auth-confirm-password">Confirm Password</label>
                <div style={{ position: 'relative' }}>
                  <Lock size={15} style={{ position: 'absolute', left: 14, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-muted)' }} />
                  <input
                    id="auth-confirm-password"
                    type={showPassword ? 'text' : 'password'}
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Re-enter your password"
                    className="gci"
                    style={{ paddingLeft: 40 }}
                    autoComplete="new-password"
                    required
                  />
                </div>
              </div>
            )}

            {error && (
              <div className="err-box a-fi" style={{ marginTop: 4 }}>
                <AlertCircle size={16} style={{ color: 'var(--red-alert)', flexShrink: 0, marginTop: 1 }} />
                <span style={{ fontSize: 12.5, color: '#fca5a5', lineHeight: 1.5 }}>{error}</span>
              </div>
            )}

            <button type="submit" disabled={loading} className="btn-neon" style={{ width: '100%', marginTop: 4, padding: '14px 20px' }}>
              {loading ? (
                <><Loader size={16} className="a-sp" /> {isRegister ? 'Creating Account…' : 'Signing In…'}</>
              ) : isRegister ? (
                <><UserPlus size={16} /> Register</>
              ) : (
                <><LogIn size={16} /> Login</>
              )}
            </button>
          </form>

          <p style={{ textAlign: 'center', marginTop: 22, fontSize: 13, color: 'var(--text-secondary)' }}>
            {isRegister ? 'Already have an account? ' : "Don't have an account? "}
            <button
              type="button"
              onClick={() => switchMode(isRegister ? 'login' : 'register')}
              style={{
                background: 'none', border: 'none', color: 'var(--neon-sage)', fontWeight: 700,
                cursor: 'pointer', fontFamily: 'DM Sans, sans-serif', fontSize: 13,
              }}
            >
              {isRegister ? 'Sign In' : 'Create Account'}
            </button>
          </p>
        </div>
      </main>
    </div>
  );
}
