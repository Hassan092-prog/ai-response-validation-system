/**
 * Decides what to show: asks the backend who is signed in (/api/auth/session), then renders
 * LoginPage or the App. Also catches 401s from any fetch and sends the user back to the login page.
 */
import { useEffect, useState } from 'react'
import { ShieldCheck } from 'lucide-react'
import App from './App.jsx'
import LoginPage from './LoginPage.jsx'
import { API_BASE } from './config'

function applySavedTheme() {
  const saved = localStorage.getItem('theme')
  const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches
  document.body.setAttribute('data-theme', saved || (prefersDark ? 'dark' : 'light'))
}

// Shows the sign-in page until the server says this browser has a session.
export default function AuthGate() {
  const [phase, setPhase] = useState('loading') // 'loading' | 'login' | 'app'
  const [session, setSession] = useState({ user: null, google_enabled: false, auth_required: true })
  const [notice, setNotice] = useState('')

  useEffect(() => {
    applySavedTheme()
    let cancelled = false
    fetch(`${API_BASE}/api/auth/session`, { credentials: 'include' })
      .then((res) => res.json())
      .then((data) => {
        if (cancelled) return
        setSession(data)
        setPhase(data.authenticated ? 'app' : 'login')
      })
      .catch(() => {
        if (cancelled) return
        setNotice("Can't reach the server right now.")
        setPhase('login')
      })
    return () => { cancelled = true }
  }, [])

  // If any API call comes back 401 (session expired or revoked), go back to the sign-in page.
  useEffect(() => {
    const originalFetch = window.fetch
    window.fetch = async (...args) => {
      const res = await originalFetch(...args)
      const url = typeof args[0] === 'string' ? args[0] : args[0]?.url || ''
      if (res.status === 401 && url.includes('/api/') && !url.includes('/api/auth/')) {
        setNotice('Your session has ended. Please sign in again.')
        setPhase((p) => (p === 'app' ? 'login' : p))
      }
      return res
    }
    return () => { window.fetch = originalFetch }
  }, [])

  const handleSignedIn = (user) => {
    setNotice('')
    setSession((s) => ({ ...s, user }))
    setPhase('app')
  }

  const handleSignOut = async () => {
    try {
      await fetch(`${API_BASE}/api/auth/logout`, { method: 'POST', credentials: 'include' })
    } finally {
      setNotice('You have signed out.')
      setSession((s) => ({ ...s, user: null }))
      setPhase('login')
    }
  }

  if (phase === 'loading') {
    return (
      <div className="auth-loading" aria-busy="true">
        <ShieldCheck size={36} className="spin-animation" />
      </div>
    )
  }
  if (phase === 'login') {
    return <LoginPage googleEnabled={session.google_enabled} notice={notice} onSignedIn={handleSignedIn} />
  }
  return <App user={session.user} onSignOut={session.auth_required ? handleSignOut : null} />
}
