import { useEffect, useRef, useState } from 'react'
import { useNavigate }                  from 'react-router-dom'
import toast                            from 'react-hot-toast'
import useAuthStore                     from '../../store/useAuthStore'
import { exchangeCodeForTokens }        from '../../services/keycloak'

export default function KeycloakCallback() {
  const navigate    = useNavigate()
  const { setAuth } = useAuthStore()
  const ran         = useRef(false)
  const [error, setError] = useState(null)
  const [status, setStatus] = useState('Exchanging authorization code…')

  useEffect(() => {
    if (ran.current) return
    ran.current = true

    const params = new URLSearchParams(window.location.search)
    const code   = params.get('code')
    const state  = params.get('state')
    const errParam = params.get('error')

    console.log('[KeycloakCallback] params:', { code: code?.slice(0, 20) + '…', state, error: errParam })

    if (errParam) {
      const msg = params.get('error_description') || errParam
      console.error('[KeycloakCallback] Keycloak returned error:', msg)
      setError(msg)
      return
    }

    if (!code) {
      const msg = 'No authorization code returned by Keycloak'
      console.error('[KeycloakCallback]', msg)
      setError(msg)
      return
    }

    setStatus('Fetching tokens from Keycloak…')

    exchangeCodeForTokens(code, state)
      .then(({ accessToken, user }) => {
        console.log('[KeycloakCallback] success, user:', user)
        setAuth(accessToken, user)
        toast.success('Signed in via Keycloak')
        navigate('/dashboard')
      })
      .catch(err => {
        const msg = err.message || 'Keycloak authentication failed'
        console.error('[KeycloakCallback] token exchange error:', err)
        setError(msg)
      })
  }, [navigate, setAuth])

  /* ── Error state ─────────────────────────────────────────────── */
  if (error) {
    return (
      <div style={{
        minHeight: '100vh', display: 'flex', alignItems: 'center',
        justifyContent: 'center', background: '#0f172a', padding: 24,
      }}>
        <div style={{
          maxWidth: 480, width: '100%', textAlign: 'center',
          background: '#1e293b', borderRadius: 16, padding: 32,
          border: '1px solid rgba(239,68,68,0.3)',
        }}>
          <div style={{ fontSize: 40, marginBottom: 16 }}>⚠️</div>
          <div style={{ fontSize: 18, fontWeight: 700, color: '#f87171', marginBottom: 12 }}>
            Keycloak login failed
          </div>
          <div style={{
            fontSize: 13, color: '#e2e8f0', background: 'rgba(239,68,68,0.1)',
            border: '1px solid rgba(239,68,68,0.2)', borderRadius: 8,
            padding: '12px 16px', marginBottom: 24, wordBreak: 'break-all',
            textAlign: 'left', fontFamily: 'monospace',
          }}>
            {error}
          </div>
          <div style={{ fontSize: 12, color: '#64748b', marginBottom: 20, textAlign: 'left' }}>
            Open browser console (F12 → Console) to see the full error details.
          </div>
          <button
            onClick={() => navigate('/login')}
            style={{
              padding: '10px 24px', background: '#00a76f', color: '#fff',
              border: 'none', borderRadius: 8, cursor: 'pointer',
              fontSize: 14, fontWeight: 600,
            }}
          >
            ← Back to Login
          </button>
        </div>
      </div>
    )
  }

  /* ── Loading state ───────────────────────────────────────────── */
  return (
    <div style={{
      minHeight: '100vh', display: 'flex', alignItems: 'center',
      justifyContent: 'center', background: '#0f172a',
    }}>
      <div style={{ textAlign: 'center', color: '#e2e8f0' }}>
        <div style={{ fontSize: 40, marginBottom: 16 }}>🔐</div>
        <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 8 }}>
          Signing in with Keycloak…
        </div>
        <div style={{ color: '#64748b', fontSize: 14 }}>{status}</div>
      </div>
    </div>
  )
}
