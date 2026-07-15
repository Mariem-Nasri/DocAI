import { useState, useEffect } from 'react'
import toast                   from 'react-hot-toast'
import PageHeader               from '../components/common/PageHeader'
import { useTranslation }       from '../hooks/useTranslation'
import { usePageTitle }         from '../hooks/usePageTitle'
import useAuthStore             from '../store/useAuthStore'
import useThemeStore            from '../store/useThemeStore'
import useLanguageStore         from '../store/useLanguageStore'
import { updateProfile }        from '../services/auth'
import api                      from '../services/api'

// ── Pipeline config (sent with every upload as pipeline_config) ──────────────
// NOTE: no secrets here — the Groq API key lives server-side in backend/.env
const PIPELINE_DEFAULTS = {
  backend:      'ollama',
  ollama_model: 'qwen2.5:7b-instruct-q4_K_M',
}
const LS_KEY = 'docai_pipeline_config'

function loadPipelineConfig() {
  try {
    const saved = localStorage.getItem(LS_KEY)
    const cfg = saved ? { ...PIPELINE_DEFAULTS, ...JSON.parse(saved) } : { ...PIPELINE_DEFAULTS }
    // Purge any API key persisted by older versions of this page
    if ('groq_api_key' in cfg) {
      delete cfg.groq_api_key
      localStorage.setItem(LS_KEY, JSON.stringify(cfg))
    }
    return cfg
  } catch { return { ...PIPELINE_DEFAULTS } }
}

// ── Shared primitives ─────────────────────────────────────────────────────────
function Section({ title, icon, description, children }) {
  return (
    <div style={{
      background: 'var(--bg-card)', border: '1px solid var(--border-color)',
      borderRadius: 'var(--card-radius)', marginBottom: 20, overflow: 'hidden',
    }}>
      <div style={{
        padding: '15px 22px', borderBottom: '1px solid var(--border-color)',
        display: 'flex', alignItems: 'center', gap: 10,
      }}>
        <div style={{
          width: 32, height: 32, borderRadius: 8, background: 'var(--primary-light)',
          display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0,
        }}>
          <i className={`ti ${icon}`} style={{ color: 'var(--primary)', fontSize: 16 }} />
        </div>
        <div>
          <div style={{ fontWeight: 600, fontSize: 14, color: 'var(--text-primary)' }}>{title}</div>
          {description && <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 1 }}>{description}</div>}
        </div>
      </div>
      <div style={{ padding: '20px 22px' }}>{children}</div>
    </div>
  )
}

function FieldRow({ label, hint, children }) {
  return (
    <div style={{ marginBottom: 20 }}>
      <label style={{ display: 'block', fontWeight: 600, fontSize: 13, color: 'var(--text-primary)', marginBottom: hint ? 2 : 7 }}>
        {label}
      </label>
      {hint && <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 7 }}>{hint}</div>}
      {children}
    </div>
  )
}

function TextInput({ value, onChange, placeholder, type = 'text', mono = false }) {
  const [focused, setFocused] = useState(false)
  return (
    <input
      type={type} value={value} placeholder={placeholder}
      onChange={e => onChange(e.target.value)}
      onFocus={() => setFocused(true)}
      onBlur={() => setFocused(false)}
      style={{
        width: '100%', background: 'var(--bg-deep)',
        border: `1px solid ${focused ? 'var(--primary)' : 'var(--border-color)'}`,
        borderRadius: 8, color: 'var(--text-primary)', padding: '10px 14px',
        fontFamily: mono ? 'ui-monospace, monospace' : 'inherit',
        fontSize: 13, outline: 'none', transition: 'border-color 0.2s', boxSizing: 'border-box',
      }}
    />
  )
}

function SaveRow({ onSave, onCancel, saving, saved }) {
  return (
    <div style={{ display: 'flex', gap: 10, marginTop: 4 }}>
      <button onClick={onSave} disabled={saving} style={{
        background: saved ? 'rgba(74,154,116,0.12)' : 'var(--primary)',
        border: `1px solid ${saved ? 'rgba(74,154,116,0.35)' : 'var(--primary)'}`,
        color: saved ? '#4a9a74' : '#fff',
        borderRadius: 8, padding: '9px 20px', fontWeight: 600, fontSize: 13,
        cursor: saving ? 'wait' : 'pointer', display: 'flex', alignItems: 'center', gap: 6,
        transition: 'all 0.2s',
      }}>
        <i className={`ti ${saved ? 'ti-check' : saving ? 'ti-loader-2' : 'ti-device-floppy'}`} />
        {saved ? 'Saved' : saving ? 'Saving…' : 'Save changes'}
      </button>
      {onCancel && (
        <button onClick={onCancel} style={{
          background: 'transparent', border: '1px solid var(--border-color)',
          color: 'var(--text-secondary)', borderRadius: 8, padding: '9px 16px', fontSize: 13, cursor: 'pointer',
        }}>
          Cancel
        </button>
      )}
    </div>
  )
}

// ── Groq server-side key status ───────────────────────────────────────────────
// The key itself lives ONLY in backend/.env (GROQ_API_KEY) — it is never
// entered, stored, or transmitted through the browser.
function GroqServerStatus() {
  const [status,  setStatus]  = useState(null)   // null=loading | {configured, ok?, latency_ms?}
  const [testing, setTesting] = useState(false)

  useEffect(() => {
    let cancelled = false
    api.get('/pipeline/groq-status')
      .then(res => { if (!cancelled) setStatus(res.data) })
      .catch(() => { if (!cancelled) setStatus({ configured: false }) })
    return () => { cancelled = true }
  }, [])

  async function handleTest() {
    setTesting(true)
    try {
      const res = await api.get('/pipeline/groq-status', { params: { test: true } })
      setStatus(res.data)
      if (res.data.ok) toast.success(`Groq connected · ${res.data.latency_ms}ms`)
      else toast.error('Groq connection failed — check the key in backend/.env')
    } catch {
      toast.error('Could not reach backend')
    } finally {
      setTesting(false)
    }
  }

  const configured = status?.configured
  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
        <label style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-primary)', margin: 0 }}>
          Groq API Key
        </label>
        <span style={{
          fontSize: 11, fontWeight: 700, padding: '2px 8px', borderRadius: 20,
          background: configured ? 'rgba(74,154,116,0.12)' : 'rgba(192,85,85,0.12)',
          color: configured ? '#4a9a74' : '#c05555',
          border: `1px solid ${configured ? 'rgba(74,154,116,0.3)' : 'rgba(192,85,85,0.3)'}`,
        }}>
          {status === null ? '… checking' : configured ? '● Configured on server' : '○ Not configured'}
        </span>
      </div>

      <div style={{
        display: 'flex', alignItems: 'center', gap: 10, padding: '12px 14px',
        background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-color)', borderRadius: 8,
      }}>
        <i className="ti ti-shield-lock" style={{ fontSize: 18, color: configured ? '#4a9a74' : 'var(--text-secondary)', flexShrink: 0 }} />
        <div style={{ flex: 1, fontSize: 12.5, color: 'var(--text-secondary)' }}>
          {configured
            ? 'The key is stored securely on the server and never exposed to the browser.'
            : <>No key configured. Add <code style={{ fontSize: 12 }}>GROQ_API_KEY=gsk_…</code> to <code style={{ fontSize: 12 }}>backend/.env</code> and restart the backend.</>}
        </div>
        <button type="button" onClick={handleTest} disabled={!configured || testing} style={{
          background: status?.ok ? 'rgba(74,154,116,0.12)' : status?.ok === false && configured ? 'rgba(192,85,85,0.12)' : 'var(--primary-light)',
          border: `1px solid ${status?.ok ? 'rgba(74,154,116,0.3)' : 'rgba(74,114,168,0.3)'}`,
          color: status?.ok ? '#4a9a74' : 'var(--primary)',
          borderRadius: 8, padding: '8px 14px', fontSize: 13, fontWeight: 600,
          cursor: configured && !testing ? 'pointer' : 'not-allowed', whiteSpace: 'nowrap',
          display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0,
        }}>
          <i className={`ti ${testing ? 'ti-loader-2' : status?.ok ? 'ti-wifi' : 'ti-plug-connected'}`} />
          {testing ? 'Testing…' : status?.ok ? `OK · ${status.latency_ms}ms` : 'Test'}
        </button>
      </div>
    </div>
  )
}

// ── Toggle switch ─────────────────────────────────────────────────────────────
function Toggle({ checked, onChange }) {
  return (
    <div
      onClick={() => onChange(!checked)}
      style={{
        width: 42, height: 24, borderRadius: 12, cursor: 'pointer',
        background: checked ? 'var(--primary)' : 'rgba(255,255,255,0.12)',
        position: 'relative', transition: 'background 0.2s', flexShrink: 0,
      }}
    >
      <div style={{
        position: 'absolute', top: 3, left: checked ? 21 : 3,
        width: 18, height: 18, borderRadius: '50%', background: '#fff',
        transition: 'left 0.2s', boxShadow: '0 1px 3px rgba(0,0,0,0.3)',
      }} />
    </div>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────
export default function Settings() {
  const { t }                    = useTranslation()
  usePageTitle(t('settings'))
  const { user, updateUser }     = useAuthStore()
  const { theme, toggleTheme }   = useThemeStore()
  const { language, setLanguage } = useLanguageStore()

  // ── Pipeline config state ────────────────────────────────────────────────────
  const [cfg, setCfg]             = useState(loadPipelineConfig)
  const [pipelineSaved, setPipelineSaved] = useState(false)
  const [ollamaStatus, setOllamaStatus]   = useState({ loading: true, running: false, models: [] })

  // Fetch the models actually installed in Ollama so the dropdown is real
  useEffect(() => {
    let cancelled = false
    api.get('/pipeline/ollama-models')
      .then(res => {
        if (cancelled) return
        const { running, models, default: def } = res.data
        setOllamaStatus({ loading: false, running, models })
        // If the saved model isn't installed anymore, snap to an installed one
        // AND persist immediately — otherwise a stale saved model (e.g. the old
        // phi3.5 default) keeps being sent with uploads until the user re-saves.
        if (running && models.length > 0) {
          setCfg(prev => {
            if (models.some(m => m.name === prev.ollama_model)) return prev
            const next = {
              ...prev,
              ollama_model: models.some(m => m.name === def) ? def : models[0].name,
            }
            localStorage.setItem(LS_KEY, JSON.stringify(next))
            return next
          })
        }
      })
      .catch(() => { if (!cancelled) setOllamaStatus({ loading: false, running: false, models: [] }) })
    return () => { cancelled = true }
  }, [])

  // ── Profile state ────────────────────────────────────────────────────────────
  const [name, setName]           = useState(user?.name || '')
  const [currentPwd, setCurrentPwd] = useState('')
  const [newPwd, setNewPwd]       = useState('')
  const [confirmPwd, setConfirmPwd] = useState('')
  const [profileSaving, setProfileSaving] = useState(false)
  const [profileSaved, setProfileSaved]   = useState(false)

  // ── Notification prefs state ─────────────────────────────────────────────────
  const [notifyComplete, setNotifyComplete] = useState(user?.notify_doc_complete ?? true)
  const [notifyError, setNotifyError]       = useState(user?.notify_doc_error ?? true)
  const [notifSaving, setNotifSaving]       = useState(false)
  const [notifSaved, setNotifSaved]         = useState(false)

  useEffect(() => {
    setName(user?.name || '')
    setNotifyComplete(user?.notify_doc_complete ?? true)
    setNotifyError(user?.notify_doc_error ?? true)
  }, [user])

  // ── Handlers ─────────────────────────────────────────────────────────────────
  function setCfgField(key, value) { setCfg(prev => ({ ...prev, [key]: value })) }

  function savePipeline() {
    localStorage.setItem(LS_KEY, JSON.stringify(cfg))
    setPipelineSaved(true)
    toast.success('Pipeline config saved')
    setTimeout(() => setPipelineSaved(false), 2000)
  }

  function resetPipeline() {
    setCfg({ ...PIPELINE_DEFAULTS })
    localStorage.removeItem(LS_KEY)
    toast('Reset to defaults')
  }

  async function saveProfile() {
    if (newPwd && newPwd !== confirmPwd) {
      toast.error('New passwords do not match')
      return
    }
    if (newPwd && newPwd.length < 6) {
      toast.error('Password must be at least 6 characters')
      return
    }
    setProfileSaving(true)
    try {
      const payload = {}
      if (name.trim() !== user?.name) payload.name = name.trim()
      if (newPwd) { payload.current_password = currentPwd; payload.new_password = newPwd }
      if (Object.keys(payload).length === 0) { toast('Nothing to update'); return }
      const updated = await updateProfile(payload)
      updateUser(updated)
      setCurrentPwd(''); setNewPwd(''); setConfirmPwd('')
      setProfileSaved(true)
      toast.success('Profile updated')
      setTimeout(() => setProfileSaved(false), 2000)
    } catch (e) {
      toast.error(e?.response?.data?.detail || 'Update failed')
    } finally {
      setProfileSaving(false)
    }
  }

  async function saveNotifications() {
    setNotifSaving(true)
    try {
      const updated = await updateProfile({ notify_doc_complete: notifyComplete, notify_doc_error: notifyError })
      updateUser(updated)
      setNotifSaved(true)
      toast.success('Notification preferences saved')
      setTimeout(() => setNotifSaved(false), 2000)
    } catch {
      toast.error('Failed to save')
    } finally {
      setNotifSaving(false)
    }
  }

  return (
    <div style={{ maxWidth: 760 }}>
      <PageHeader title={t('pipelineSettings')} subtitle={t('pipelineSettingsDesc')} />

      {/* ══ 1. Profile ══════════════════════════════════════════════════════════ */}
      <Section title="Profile" icon="ti-user-circle" description="Your account details">
        <FieldRow label="Display name">
          <TextInput value={name} onChange={setName} placeholder="Your name" />
        </FieldRow>

        <div style={{ borderTop: '1px solid var(--border-color)', paddingTop: 18, marginTop: 4, marginBottom: 18 }}>
          <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-primary)', marginBottom: 14 }}>Change password</div>
          <FieldRow label="Current password">
            <TextInput type="password" value={currentPwd} onChange={setCurrentPwd} placeholder="••••••••" />
          </FieldRow>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 14 }}>
            <FieldRow label="New password">
              <TextInput type="password" value={newPwd} onChange={setNewPwd} placeholder="Min. 6 characters" />
            </FieldRow>
            <FieldRow label="Confirm new password">
              <TextInput
                type="password" value={confirmPwd} onChange={setConfirmPwd} placeholder="Repeat new password"
              />
            </FieldRow>
          </div>
          {newPwd && confirmPwd && newPwd !== confirmPwd && (
            <div style={{ fontSize: 12, color: '#c05555', marginTop: -8, marginBottom: 12 }}>
              <i className="ti ti-alert-circle me-1" />Passwords do not match
            </div>
          )}
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '12px 14px', background: 'rgba(255,255,255,0.03)', borderRadius: 8, marginBottom: 18, fontSize: 13 }}>
          <i className="ti ti-mail" style={{ color: 'var(--text-secondary)', fontSize: 16 }} />
          <div>
            <div style={{ fontWeight: 500, color: 'var(--text-primary)' }}>{user?.email}</div>
            <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Email cannot be changed</div>
          </div>
        </div>

        <SaveRow onSave={saveProfile} saving={profileSaving} saved={profileSaved} />
      </Section>

      {/* ══ 2. Notifications ════════════════════════════════════════════════════ */}
      <Section title="Notifications" icon="ti-bell" description="Choose when to receive email alerts">
        {[
          {
            key: 'complete', checked: notifyComplete, setter: setNotifyComplete,
            icon: 'ti-circle-check', color: '#4a9a74',
            label: 'Document completed', desc: 'Get an email when a document finishes processing successfully',
          },
          {
            key: 'error', checked: notifyError, setter: setNotifyError,
            icon: 'ti-alert-circle', color: '#c05555',
            label: 'Document failed', desc: 'Get an email when a document fails during OCR or agent extraction',
          },
        ].map(row => (
          <div key={row.key} style={{
            display: 'flex', alignItems: 'center', justifyContent: 'space-between',
            padding: '14px 16px', borderRadius: 10,
            border: '1px solid var(--border-color)', marginBottom: 12,
            background: row.checked ? 'rgba(74,114,168,0.04)' : 'transparent',
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <div style={{ width: 34, height: 34, borderRadius: 8, background: row.color + '18', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <i className={`ti ${row.icon}`} style={{ color: row.color, fontSize: 17 }} />
              </div>
              <div>
                <div style={{ fontWeight: 600, fontSize: 13.5, color: 'var(--text-primary)' }}>{row.label}</div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>{row.desc}</div>
              </div>
            </div>
            <Toggle checked={row.checked} onChange={row.setter} />
          </div>
        ))}
        <SaveRow onSave={saveNotifications} saving={notifSaving} saved={notifSaved} />
      </Section>

      {/* ══ 3. Preferences ══════════════════════════════════════════════════════ */}
      <Section title="Preferences" icon="ti-adjustments-horizontal" description="Interface language and appearance">
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>

          {/* Theme */}
          <div>
            <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-primary)', marginBottom: 10 }}>Theme</div>
            <div style={{ display: 'flex', gap: 10 }}>
              {[
                { value: 'dark',  icon: 'ti-moon',  label: 'Dark'  },
                { value: 'light', icon: 'ti-sun',   label: 'Light' },
              ].map(opt => {
                const active = theme === opt.value
                return (
                  <div key={opt.value} onClick={active ? undefined : toggleTheme} style={{
                    flex: 1, padding: '12px 14px', borderRadius: 10, cursor: active ? 'default' : 'pointer',
                    border: `2px solid ${active ? 'var(--primary)' : 'var(--border-color)'}`,
                    background: active ? 'var(--primary-light)' : 'transparent',
                    display: 'flex', alignItems: 'center', gap: 8, transition: 'all 0.18s',
                  }}>
                    <i className={`ti ${opt.icon}`} style={{ fontSize: 17, color: active ? 'var(--primary)' : 'var(--text-secondary)' }} />
                    <span style={{ fontSize: 13, fontWeight: active ? 700 : 500, color: active ? 'var(--primary)' : 'var(--text-secondary)' }}>
                      {opt.label}
                    </span>
                    {active && <i className="ti ti-check" style={{ marginLeft: 'auto', color: 'var(--primary)', fontSize: 14 }} />}
                  </div>
                )
              })}
            </div>
          </div>

          {/* Language */}
          <div>
            <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-primary)', marginBottom: 10 }}>Language</div>
            <div style={{ display: 'flex', gap: 10 }}>
              {[
                { value: 'fr', label: 'Français', flag: '🇫🇷' },
                { value: 'en', label: 'English',  flag: '🇬🇧' },
              ].map(opt => {
                const active = language === opt.value
                return (
                  <div key={opt.value} onClick={() => setLanguage(opt.value)} style={{
                    flex: 1, padding: '12px 14px', borderRadius: 10, cursor: 'pointer',
                    border: `2px solid ${active ? 'var(--primary)' : 'var(--border-color)'}`,
                    background: active ? 'var(--primary-light)' : 'transparent',
                    display: 'flex', alignItems: 'center', gap: 8, transition: 'all 0.18s',
                  }}>
                    <span style={{ fontSize: 17 }}>{opt.flag}</span>
                    <span style={{ fontSize: 13, fontWeight: active ? 700 : 500, color: active ? 'var(--primary)' : 'var(--text-secondary)' }}>
                      {opt.label}
                    </span>
                    {active && <i className="ti ti-check" style={{ marginLeft: 'auto', color: 'var(--primary)', fontSize: 14 }} />}
                  </div>
                )
              })}
            </div>
          </div>
        </div>
        <div style={{ marginTop: 12, fontSize: 12, color: 'var(--text-secondary)' }}>
          <i className="ti ti-info-circle me-1" />These preferences are saved in your browser and apply immediately.
        </div>
      </Section>

      {/* ══ 4. Backend LLM ══════════════════════════════════════════════════════ */}
      <Section title="Backend LLM" icon="ti-cpu" description="Inference engine for extraction agents">

        <div style={{ display: 'flex', gap: 12, marginBottom: 22 }}>
          {[
            { value: 'groq',   label: 'Groq API', icon: 'ti-cloud',  desc: 'Cloud — Llama 3.1/3.3 · Gemma 2' },
            { value: 'ollama', label: 'Ollama',   icon: 'ti-server', desc: 'Local (WSL) — data never leaves your machine' },
          ].map(opt => {
            const active = cfg.backend === opt.value
            return (
              <div key={opt.value} onClick={() => setCfgField('backend', opt.value)} style={{
                flex: 1, padding: '14px 18px', borderRadius: 10, cursor: 'pointer',
                border: `2px solid ${active ? 'var(--primary)' : 'var(--border-color)'}`,
                background: active ? 'var(--primary-light)' : 'rgba(255,255,255,0.02)',
                transition: 'all 0.18s',
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                  <i className={`ti ${opt.icon}`} style={{ fontSize: 18, color: active ? 'var(--primary)' : 'var(--text-secondary)' }} />
                  <span style={{ fontWeight: 700, fontSize: 13.5, color: active ? 'var(--primary)' : 'var(--text-primary)' }}>{opt.label}</span>
                  {active && <i className="ti ti-check" style={{ marginLeft: 'auto', color: 'var(--primary)', fontSize: 14 }} />}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{opt.desc}</div>
              </div>
            )
          })}
        </div>

        {cfg.backend === 'groq' && (
          <GroqServerStatus />
        )}

        {cfg.backend === 'ollama' && (
          <FieldRow label={t('ollamaModel')} hint={t('ollamaInfo')}>
            {ollamaStatus.loading ? (
              <div style={{ fontSize: 13, color: 'var(--text-secondary)', padding: '10px 14px' }}>
                <span className="spinner-border spinner-border-sm me-2" style={{ width: 13, height: 13 }} />
                Checking Ollama…
              </div>
            ) : !ollamaStatus.running ? (
              <div style={{
                fontSize: 12.5, color: '#c88c3c', padding: '10px 14px',
                background: 'rgba(200,140,60,0.08)', border: '1px solid rgba(200,140,60,0.3)', borderRadius: 8,
              }}>
                <i className="ti ti-alert-triangle me-1" />
                Ollama is not running — start it with <code>ollama serve</code>, then reload this page.
              </div>
            ) : (
              <select value={cfg.ollama_model} onChange={e => setCfgField('ollama_model', e.target.value)}
                style={{
                  width: '100%', background: 'var(--bg-deep)', border: '1px solid var(--border-color)',
                  borderRadius: 8, color: 'var(--text-primary)', padding: '10px 14px', fontSize: 13,
                }}>
                {ollamaStatus.models.map(m => (
                  <option key={m.name} value={m.name}>
                    {m.name} ({m.size_gb} GB)
                  </option>
                ))}
              </select>
            )}
          </FieldRow>
        )}

        <div style={{ display: 'flex', gap: 10, marginTop: 22, borderTop: '1px solid var(--border-color)', paddingTop: 18 }}>
          <SaveRow onSave={savePipeline} saving={false} saved={pipelineSaved} />
          <button onClick={resetPipeline} style={{
            background: 'transparent', border: '1px solid var(--border-color)',
            color: 'var(--text-secondary)', borderRadius: 8, padding: '9px 16px', fontSize: 13,
            cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 6,
          }}
            onMouseEnter={e => e.currentTarget.style.borderColor = 'rgba(192,85,85,0.5)'}
            onMouseLeave={e => e.currentTarget.style.borderColor = 'var(--border-color)'}
          >
            <i className="ti ti-refresh" /> Reset defaults
          </button>
        </div>
      </Section>
    </div>
  )
}
