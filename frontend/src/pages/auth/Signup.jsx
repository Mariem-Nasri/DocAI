/**
 * Signup.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Registration page — same dark-mode split layout as Login.
 */

import { useState } from 'react'
import { useNavigate, Link } from 'react-router-dom'
import toast from 'react-hot-toast'
import { register } from '../../services/auth'

const ROLES = [
  { value: 'banking',    label: 'Banking',    icon: 'ti-building-bank',  color: '#2e86ab' },
  { value: 'insurance',  label: 'Insurance',  icon: 'ti-shield-check',   color: '#00a76f' },
]

export default function Signup() {
  const navigate    = useNavigate()
  const [pending,   setPending]  = useState(false)

  const [form,     setForm]     = useState({ name: '', email: '', password: '', confirmPassword: '', role: 'banking' })
  const [loading,  setLoading]  = useState(false)
  const [showPass, setShowPass] = useState(false)
  const [focused,  setFocused]  = useState(null)

  function handleChange(e) {
    setForm({ ...form, [e.target.name]: e.target.value })
  }

  async function handleSubmit(e) {
    e.preventDefault()
    if (!form.name || !form.email || !form.password) {
      toast.error('Please fill in all fields')
      return
    }
    if (form.password !== form.confirmPassword) {
      toast.error('Passwords do not match')
      return
    }
    if (form.password.length < 6) {
      toast.error('Password must be at least 6 characters')
      return
    }
    setLoading(true)
    try {
      await register(form.name, form.email, form.password, form.role)
      setForm({ name: '', email: '', password: '', confirmPassword: '', role: 'banking' })
      setPending(true)
    } catch (err) {
      const msg = err?.response?.data?.detail || 'Registration failed'
      toast.error(msg)
    } finally {
      setLoading(false)
    }
  }

  const inputStyle = (field) => ({
    paddingLeft: 44,
    transition: 'all 0.3s',
    boxShadow: focused === field ? '0 0 20px rgba(0,167,111,0.2)' : 'none',
  })

  const iconStyle = (field) => ({
    position: 'absolute', left: 14, top: '50%',
    transform: 'translateY(-50%)',
    color: focused === field ? 'var(--primary)' : 'rgba(148,163,184,0.5)',
    fontSize: 17, transition: 'color 0.2s',
  })

  if (pending) {
    return (
      <div className="login-page" style={{ display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
        <div style={{
          background: '#1e293b', borderRadius: 16, padding: '48px 40px', maxWidth: 440, textAlign: 'center',
          border: '1px solid rgba(255,255,255,0.08)',
        }}>
          <div style={{
            width: 64, height: 64, borderRadius: '50%',
            background: 'linear-gradient(135deg, #f5a623, #e67e22)',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            margin: '0 auto 20px',
          }}>
            <i className="ti ti-clock" style={{ fontSize: 30, color: '#fff' }} />
          </div>
          <h3 style={{ color: '#e2e8f0', marginBottom: 12 }}>Account Pending Approval</h3>
          <p style={{ color: '#94a3b8', fontSize: 14, lineHeight: 1.7, marginBottom: 28 }}>
            Your account has been created and is awaiting admin approval.
            You will be able to log in once an administrator reviews your request.
          </p>
          <Link to="/login" style={{
            display: 'inline-block', padding: '10px 28px', borderRadius: 8,
            background: 'linear-gradient(135deg, #00a76f, #00875a)',
            color: '#fff', fontWeight: 600, fontSize: 14, textDecoration: 'none',
          }}>
            Back to Login
          </Link>
        </div>
      </div>
    )
  }

  return (
    <div className="login-page">
      <div className="login-orb login-orb-1" />
      <div className="login-orb login-orb-2" />
      <div className="login-orb login-orb-mid" />

      {/* ── Left branding panel ── */}
      <div className="login-left">
        <div className="login-brand">
          <div className="login-brand-icon"><i className="ti ti-brain" /></div>
          <span className="login-brand-name">DocAI</span>
        </div>

        <div className="login-hero-title">
          Join<span> DocAI</span>
        </div>
        <p className="login-hero-subtitle">
          Create your account and start extracting structured data from financial and legal documents in seconds.
        </p>

        <div style={{ display: 'flex', flexDirection: 'column', gap: 14, marginTop: 32 }}>
          {ROLES.map(r => (
            <div key={r.value} style={{
              display: 'flex', alignItems: 'center', gap: 14,
              padding: '12px 16px',
              background: form.role === r.value ? `${r.color}20` : 'rgba(255,255,255,0.03)',
              border: `1px solid ${form.role === r.value ? r.color + '88' : 'rgba(255,255,255,0.06)'}`,
              borderRadius: 10,
              transition: 'all 0.2s',
              boxShadow: form.role === r.value ? '0 8px 24px rgba(2,6,23,0.04)' : 'none',
            }}>
              <div style={{
                width: 40, height: 40, borderRadius: 10, flexShrink: 0,
                background: form.role === r.value ? (r.color + '44') : (r.color + '22'),
                border: `1px solid ${form.role === r.value ? r.color + '66' : r.color + '44'}`,
                display: 'flex', alignItems: 'center', justifyContent: 'center',
              }}>
                <i className={`ti ${r.icon}`} style={{ color: form.role === r.value ? '#fff' : r.color, fontSize: 18 }} />
              </div>
              <div>
                <div style={{ fontSize: 14, fontWeight: 700, color: form.role === r.value ? r.color : 'rgba(255,255,255,0.85)' }}>{r.label}</div>
                <div style={{ fontSize: 12, color: form.role === r.value ? 'rgba(15,23,42,0.75)' : 'rgba(148,163,184,0.6)', marginTop: 4 }}>
                  {r.value === 'banking'    && 'Loan agreements, ISDA contracts'}
                  {r.value === 'insurance'  && 'Insurance policies, invoices'}
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* ── Right form panel ── */}
      <div className="login-right" style={{ maxWidth: 560 }}>
        <div className="login-card">

          <div className="login-logo-area">
            <div className="login-logo-icon"><i className="ti ti-brain" /></div>
            <h1 className="login-title">Create account</h1>
            <p className="login-subtitle">Fill in your details to get started</p>
          </div>

          <form className="login-form" onSubmit={handleSubmit} autoComplete="off">

            {/* Full name + Email */}
            <div className="mb-3" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label className="form-label">
                  <i className="ti ti-user me-1" style={{ fontSize: 12, opacity: 0.7 }} />
                  Full name
                </label>
                <div style={{ position: 'relative' }}>
                  <input
                    type="text" name="name" className="form-control"
                    placeholder="Mariem Nasri"
                    value={form.name} onChange={handleChange}
                    onFocus={() => setFocused('name')} onBlur={() => setFocused(null)}
                    autoComplete="off"
                    style={inputStyle('name')}
                  />
                  <i className="ti ti-user" style={iconStyle('name')} />
                </div>
              </div>

              <div>
                <label className="form-label">
                  <i className="ti ti-mail me-1" style={{ fontSize: 12, opacity: 0.7 }} />
                  Email address
                </label>
                <div style={{ position: 'relative' }}>
                  <input
                    type="email" name="email" className="form-control"
                    placeholder="you@vermeg.com"
                    value={form.email} onChange={handleChange}
                    onFocus={() => setFocused('email')} onBlur={() => setFocused(null)}
                    autoComplete="off"
                    style={inputStyle('email')}
                  />
                  <i className="ti ti-mail" style={iconStyle('email')} />
                </div>
              </div>
            </div>

            {/* Role selector */}
            <div className="mb-3">
              <label className="form-label">
                <i className="ti ti-id-badge me-1" style={{ fontSize: 12, opacity: 0.7 }} />
                Role
              </label>
              <div style={{ display: 'flex', gap: 8 }}>
                {ROLES.map(r => (
                  <button
                    key={r.value} type="button"
                    onClick={() => setForm({ ...form, role: r.value })}
                    style={{
                      flex: 1, padding: '10px 6px', borderRadius: 10, fontSize: 13,
                      border: `2px solid ${form.role === r.value ? r.color + 'cc' : 'rgba(255,255,255,0.08)'}`,
                      background: form.role === r.value ? `${r.color}22` : 'transparent',
                      color: form.role === r.value ? r.color : 'rgba(148,163,184,0.8)',
                      fontWeight: form.role === r.value ? 700 : 500,
                      cursor: 'pointer', transition: 'all 0.15s',
                      display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 6,
                      boxShadow: form.role === r.value ? '0 8px 18px rgba(2,6,23,0.04)' : 'none',
                    }}
                  >
                    <i className={`ti ${r.icon}`} style={{ fontSize: 16, color: form.role === r.value ? r.color : undefined }} />
                    {r.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Password + Confirm password */}
            <div className="mb-4" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12 }}>
              <div>
                <label className="form-label">
                  <i className="ti ti-lock me-1" style={{ fontSize: 12, opacity: 0.7 }} />
                  Password
                </label>
                <div style={{ position: 'relative' }}>
                  <input
                    type={showPass ? 'text' : 'password'} name="password" className="form-control"
                    placeholder="Min. 6 characters"
                    value={form.password} onChange={handleChange}
                    onFocus={() => setFocused('pass')} onBlur={() => setFocused(null)}
                    autoComplete="new-password"
                    style={{ ...inputStyle('pass'), paddingRight: 46 }}
                  />
                  <i className="ti ti-lock" style={iconStyle('pass')} />
                  <button
                    type="button" onClick={() => setShowPass(!showPass)}
                    style={{
                      position: 'absolute', right: 12, top: '50%', transform: 'translateY(-50%)',
                      background: 'none', border: 'none', cursor: 'pointer',
                      color: 'rgba(148,163,184,0.5)', fontSize: 17, padding: 0,
                    }}
                  >
                    <i className={`ti ${showPass ? 'ti-eye-off' : 'ti-eye'}`} />
                  </button>
                </div>
              </div>

              <div>
                <label className="form-label">
                  <i className="ti ti-lock-check me-1" style={{ fontSize: 12, opacity: 0.7 }} />
                  Confirm password
                </label>
                <div style={{ position: 'relative' }}>
                  <input
                    type={showPass ? 'text' : 'password'} name="confirmPassword" className="form-control"
                    placeholder="Repeat password"
                    value={form.confirmPassword} onChange={handleChange}
                    onFocus={() => setFocused('confirm')} onBlur={() => setFocused(null)}
                    autoComplete="new-password"
                    style={inputStyle('confirm')}
                  />
                  <i className="ti ti-lock-check" style={iconStyle('confirm')} />
                  {form.confirmPassword && (
                    <i
                      className={`ti ${form.password === form.confirmPassword ? 'ti-check' : 'ti-x'}`}
                      style={{
                        position: 'absolute', right: 14, top: '50%', transform: 'translateY(-50%)',
                        color: form.password === form.confirmPassword ? 'var(--primary)' : '#ef4444',
                        fontSize: 16,
                      }}
                    />
                  )}
                </div>
              </div>
            </div>

            <button type="submit" className="login-submit" disabled={loading}>
              {loading ? (
                <span style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
                  <span className="spinner-border spinner-border-sm" style={{ width: 16, height: 16 }} />
                  Creating account…
                </span>
              ) : (
                <span style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8 }}>
                  <i className="ti ti-user-plus" />
                  Create account
                </span>
              )}
            </button>
          </form>

          {/* Link to login */}
          <div style={{ marginTop: 20, textAlign: 'center', fontSize: 13, color: 'rgba(148,163,184,0.6)' }}>
            Already have an account?{' '}
            <Link to="/login" style={{ color: 'var(--primary)', fontWeight: 600, textDecoration: 'none' }}>
              Sign in
            </Link>
          </div>

          <div style={{
            marginTop: 20, textAlign: 'center',
            fontSize: 11, color: 'rgba(148,163,184,0.4)',
          }}>
            VERMEG — Final Year Project 2025–2026
          </div>
        </div>
      </div>
    </div>
  )
}
