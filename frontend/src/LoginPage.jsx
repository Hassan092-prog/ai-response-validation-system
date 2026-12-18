/**
 * Invite-only sign-in page: email and password, plus a Google button when the backend reports
 * that Google sign-in is configured. There is no sign-up form; accounts are added with backend/manage_users.py.
 */
import { useState } from 'react'
import { ShieldCheck, Moon, Sun, Mail, Lock, Eye, EyeOff, ArrowRight, Target, Crosshair, ListChecks, Ghost, AlertCircle, Info } from 'lucide-react'
import './App.css'
import './LoginPage.css'
import { API_BASE } from './config'

const AUTH_ERRORS = {
  not_invited: "That Google account isn't on the invite list. Ask the administrator for access.",
  google_failed: "Google sign-in didn't complete. Please try again.",
  google_cancelled: 'Google sign-in was cancelled.',
  google_unavailable: 'Google sign-in is not available right now.',
}

const JUDGES = [
  { icon: Target, label: 'Accuracy', score: '5/5' },
  { icon: Crosshair, label: 'Relevance', score: '5/5' },
  { icon: ListChecks, label: 'Completeness', score: '4/5' },
  { icon: Ghost, label: 'Hallucination', score: 'LOW' },
]

function GoogleMark() {
  return (
    <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
      <path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z" />
      <path fill="#FF3D00" d="M6.3 14.7l6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.9 1.2 8 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z" />
      <path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z" />
      <path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z" />
    </svg>
  )
}

function readAuthError() {
  const params = new URLSearchParams(window.location.search)
  const code = params.get('auth_error')
  if (!code) return ''
  params.delete('auth_error')
  const rest = params.toString()
  window.history.replaceState(null, '', window.location.pathname + (rest ? `?${rest}` : ''))
  return AUTH_ERRORS[code] || 'Sign-in failed. Please try again.'
}

export default function LoginPage({ googleEnabled, notice, onSignedIn }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState(readAuthError)
  const [busy, setBusy] = useState(false)
  const [theme, setTheme] = useState(() => document.body.getAttribute('data-theme') || 'light')

  const toggleTheme = () => {
    const next = theme === 'light' ? 'dark' : 'light'
    setTheme(next)
    document.body.setAttribute('data-theme', next)
    localStorage.setItem('theme', next)
  }

  const handleSubmit = async (e) => {
    e.preventDefault()
    if (busy) return
    setError('')
    setBusy(true)
    try {
      const res = await fetch(`${API_BASE}/api/auth/login`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'include',
        body: JSON.stringify({ email, password }),
      })
      const data = await res.json().catch(() => ({}))
      if (!res.ok) {
        setError(typeof data.detail === 'string' ? data.detail : 'Sign-in failed. Please try again.')
        setPassword('')
        return
      }
      onSignedIn(data.user)
    } catch {
      setError("Can't reach the server. Check your connection and try again.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="login-page">
      <button onClick={toggleTheme} className="theme-toggle-btn login-theme-toggle" aria-label="Toggle Theme">
        {theme === 'light' ? <Moon size={20} /> : <Sun size={20} />}
      </button>

      <section className="login-showcase" aria-hidden="true">
        <div className="login-brand">
          <ShieldCheck size={30} color="var(--btn-bg)" /> Validation AI
        </div>

        <div className="login-pitch">
          <span className="login-eyebrow">AI Response Validation System</span>
          <h1>Every AI answer,<br />checked by a <span className="login-accent">panel of judges</span>.</h1>
          <p>Four specialist agents score each response for accuracy, relevance, completeness and hallucination, then explain their verdict.</p>
        </div>

        <div className="login-verdict-card">
          <div className="login-verdict-head">
            <span className="telemetry-pulse-dot healthy" />
            <span>Verdict</span>
            <span className="login-verdict-badge">PASS</span>
          </div>
          <div className="login-verdict-score">92<span>/100</span></div>
          <ul className="login-judges">
            {JUDGES.map(({ icon: Icon, label, score }) => (
              <li key={label}>
                <Icon size={15} />
                <span>{label}</span>
                <b>{score}</b>
              </li>
            ))}
          </ul>
        </div>
      </section>

      <main className="login-panel">
        <div className="login-card">
          <div className="login-card-brand">
            <ShieldCheck size={26} color="var(--btn-bg)" /> Validation AI
          </div>
          <h2>Sign in</h2>
          <p className="login-sub">Invite-only access. Use the email address you were invited with.</p>

          {notice && !error && (
            <div className="login-alert info" role="status"><Info size={16} /> {notice}</div>
          )}
          {error && (
            <div className="login-alert error" role="alert"><AlertCircle size={16} /> {error}</div>
          )}

          {googleEnabled && (
            <>
              <a className="google-btn" href={`${API_BASE}/api/auth/google/start`}>
                <GoogleMark /> Continue with Google
              </a>
              <div className="login-divider"><span>or sign in with email</span></div>
            </>
          )}

          <form onSubmit={handleSubmit} className="login-form" noValidate>
            <label className="login-label" htmlFor="login-email">Email</label>
            <div className="login-input-wrap">
              <Mail size={17} className="login-input-icon" />
              <input
                id="login-email" type="email" className="form-input login-input"
                autoComplete="username" placeholder="you@example.com" required autoFocus
                value={email} onChange={(e) => setEmail(e.target.value)}
              />
            </div>

            <label className="login-label" htmlFor="login-password">Password</label>
            <div className="login-input-wrap">
              <Lock size={17} className="login-input-icon" />
              <input
                id="login-password" type={showPassword ? 'text' : 'password'} className="form-input login-input"
                autoComplete="current-password" placeholder="Your password" required
                value={password} onChange={(e) => setPassword(e.target.value)}
              />
              <button
                type="button" className="login-reveal" onClick={() => setShowPassword((v) => !v)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                {showPassword ? <EyeOff size={17} /> : <Eye size={17} />}
              </button>
            </div>

            <button type="submit" className="submit-btn login-submit" disabled={busy || !email || !password}>
              {busy ? 'Signing in…' : <>Sign in <ArrowRight size={18} /></>}
            </button>
          </form>

          <p className="login-foot">Need access or forgot your password? Ask the administrator.</p>
        </div>
      </main>
    </div>
  )
}
