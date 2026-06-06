/**
 * Login.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Spectacular dark-mode login page.
 * Split layout: animated branding panel (left) + glassmorphism form (right).
 * All animations are pure CSS — no extra dependencies.
 */

import { useState, useEffect } from 'react'
import { Link } from 'react-router-dom'
import toast                   from 'react-hot-toast'
import { redirectToKeycloak } from '../../services/keycloak'
import { useTranslation }      from '../../hooks/useTranslation'
import useLanguageStore        from '../../store/useLanguageStore'
import PDFExtractVisual        from '../../components/visuals/PDFExtractVisual'


// ── Animated counter hook ─────────────────────────────────────────────────────
function useCounter(target, duration = 1200) {
  const [count, setCount] = useState(0)
  useEffect(() => {
    let start = 0
    const step = target / (duration / 16)
    const timer = setInterval(() => {
      start += step
      if (start >= target) { setCount(target); clearInterval(timer) }
      else setCount(Math.floor(start))
    }, 16)
    return () => clearInterval(timer)
  }, [target, duration])
  return count
}

// ── Stat box (left panel) ──────────────────────────────────────────────────────
function StatBox({ value, label, suffix = '' }) {
  const count = useCounter(value)
  return (
    <div style={{
      textAlign: 'center',
      padding: '16px 20px',
      background: 'rgba(255,255,255,0.04)',
      border: '1px solid rgba(255,255,255,0.07)',
      borderRadius: 14,
      flex: 1,
    }}>
      <div style={{
        fontSize: 28, fontWeight: 800, color: '#00a76f',
        fontVariantNumeric: 'tabular-nums',
      }}>
        {count}{suffix}
      </div>
      <div style={{ fontSize: 11, color: 'rgba(148,163,184,0.7)', marginTop: 4, fontWeight: 500 }}>
        {label}
      </div>
    </div>
  )
}

// ── Main Login component ───────────────────────────────────────────────────────
export default function Login() {
  const { t }             = useTranslation()
  const { language, toggleLanguage } = useLanguageStore()

  // Features with translations
  const FEATURES = [
    { icon: 'ti-robot',        label: t('automaticExtraction'),  desc: t('automaticExtractionDesc') },
    { icon: 'ti-shield-check', label: t('intelligentValidation'), desc: t('intelligentValidationDesc') },
    { icon: 'ti-chart-bar',    label: t('structuredResults'),    desc: t('structuredResultsDesc') },
  ]

  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(false)

  function handleKeycloakLogin() {
    setLoading(true)
    redirectToKeycloak().catch((err) => {
      console.error('Keycloak redirect failed:', err)
      setError(err.message || 'Unable to redirect to Keycloak.')
      setLoading(false)
      toast.error('Could not start Keycloak login.')
    })
  }

  return (
    <div className="login-page">
      {/* ── Ambient orbs ── */}
      <div className="login-orb login-orb-1" />
      <div className="login-orb login-orb-2" />
      <div className="login-orb login-orb-mid" />

      {/* ═══════════════════════════════════════════════════════════════
          LEFT — Branding Panel
          ═══════════════════════════════════════════════════════════════ */}
      <div className="login-left">
        {/* Brand */}
        <div className="login-brand">
          <div className="login-brand-icon">
            <i className="ti ti-brain" />
          </div>
          <span className="login-brand-name">DocAI</span>
        </div>

        {/* Hero text */}
        <div className="login-hero-title">
          {t('intelligentDocumentation').split(' ')[0]}
          <span>{t('intelligentDocumentation').split(' ')[1]}</span>
          {t('intelligentDocumentation').split(' ')[2]}
        </div>

        <p className="login-hero-subtitle">
          {t('platformDesc')}
        </p>

        {/* PDF Extract Visual */}
        <PDFExtractVisual />

        {/* Stats row */}
        <div style={{ display: 'flex', gap: 12, marginTop: 36 }}>
          <StatBox value={4}   suffix=""  label={t('aiAgents')} />
          <StatBox value={98}  suffix="%" label={t('accuracy')} />
          <StatBox value={120} suffix="+"  label={t('docsPerHour')} />
        </div>

        {/* Feature highlights */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 10, marginTop: 24 }}>
          {FEATURES.map(f => (
            <div key={f.label} style={{
              display: 'flex', alignItems: 'center', gap: 14,
              padding: '10px 14px',
              background: 'rgba(255,255,255,0.03)',
              border: '1px solid rgba(255,255,255,0.06)',
              borderRadius: 10,
            }}>
              <div style={{
                width: 34, height: 34, borderRadius: 9, flexShrink: 0,
                background: 'rgba(0,167,111,0.15)',
                border: '1px solid rgba(0,167,111,0.22)',
                display: 'flex', alignItems: 'center', justifyContent: 'center',
              }}>
                <i className={`ti ${f.icon}`} style={{ color: '#00a76f', fontSize: 17 }} />
              </div>
              <div>
                <div style={{ fontSize: 13, fontWeight: 600, color: 'rgba(255,255,255,0.85)' }}>{f.label}</div>
                <div style={{ fontSize: 11, color: 'rgba(148,163,184,0.55)', marginTop: 2 }}>{f.desc}</div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* ═══════════════════════════════════════════════════════════════
          RIGHT — Login Form
          ═══════════════════════════════════════════════════════════════ */}
      <div className="login-right">
        <div className="login-card">

          {/* Logo */}
          <div className="login-logo-area">
            <div className="login-logo-icon">
              <i className="ti ti-brain" />
            </div>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', width: '100%' }}>
              <h1 className="login-title">{t('loginTitle')}</h1>
              <button 
                onClick={toggleLanguage} 
                title={language === 'fr' ? 'Switch to English' : 'Passer au français'}
                style={{
                  background: 'none', border: 'none', cursor: 'pointer', 
                  color: 'var(--primary)', fontSize: 14, fontWeight: 600,
                }}
              >
                {language.toUpperCase()}
              </button>
            </div>
            <p className="login-subtitle">
              {t('loginSubtitle')}
            </p>
          </div>

          {/* Auth actions */}
          <div className="login-form">
            <div style={{ textAlign: 'center', padding: '28px 0' }}>
              {error && (
                <div style={{
                  color: '#f87171', marginBottom: 20, fontSize: 14,
                  background: 'rgba(248,113,113,0.12)', border: '1px solid rgba(248,113,113,0.2)',
                  borderRadius: 12, padding: '14px 16px', textAlign: 'left',
                }}>
                  {error}
                </div>
              )}

              <button
                type="button"
                onClick={handleKeycloakLogin}
                className="btn btn-outline-primary btn-fullwidth"
                disabled={loading}
              >
                <i className="ti ti-key" style={{ fontSize: 16 }} />
                {loading ? (t('redirectingToKeycloak') || 'Redirecting…') : (t('signInWithKeycloak') || 'Sign in with Keycloak')}
              </button>

              <div style={{ margin: '20px 0', display: 'flex', alignItems: 'center', gap: 12 }}>
                <div style={{ flex: 1, height: 1, background: 'rgba(255,255,255,0.08)' }} />
                <span style={{ fontSize: 12, color: 'rgba(148,163,184,0.5)' }}>{t('or') || 'or'}</span>
                <div style={{ flex: 1, height: 1, background: 'rgba(255,255,255,0.08)' }} />
              </div>

              <Link
                to="/signup"
                className="btn btn-fullwidth"
                style={{
                  display: 'inline-flex', alignItems: 'center', justifyContent: 'center', gap: 8,
                  padding: '10px 20px', borderRadius: 10, fontWeight: 600, fontSize: 14,
                  background: 'rgba(255,255,255,0.05)',
                  border: '1px solid rgba(255,255,255,0.1)',
                  color: 'rgba(226,232,240,0.85)',
                  textDecoration: 'none', transition: 'all 0.2s',
                }}
                onMouseEnter={e => { e.currentTarget.style.background = 'rgba(255,255,255,0.09)'; e.currentTarget.style.borderColor = 'rgba(255,255,255,0.18)' }}
                onMouseLeave={e => { e.currentTarget.style.background = 'rgba(255,255,255,0.05)'; e.currentTarget.style.borderColor = 'rgba(255,255,255,0.1)' }}
              >
                <i className="ti ti-user-plus" style={{ fontSize: 16 }} />
                {t('createAccount') || 'Create an account'}
              </Link>
            </div>

            <div style={{ marginTop: 28, textAlign: 'center', fontSize: 11, color: 'rgba(148,163,184,0.4)', lineHeight: 1.8 }}>
              <div style={{ marginBottom: 4 }}>
                <span style={{
                  display: 'inline-block', width: 6, height: 6, borderRadius: '50%',
                  background: '#00c49f', marginRight: 6, verticalAlign: 'middle',
                  boxShadow: '0 0 8px rgba(0,196,159,0.8)',
                  animation: 'pulse-ring 2s infinite',
                }} />
                {t('systemOperational')}
              </div>
              {t('vermegProject')} · Powered by Keycloak
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
