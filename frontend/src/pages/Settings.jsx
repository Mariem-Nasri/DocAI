import { useState, useEffect } from 'react'
import toast                   from 'react-hot-toast'
import PageHeader               from '../components/common/PageHeader'
import { useTranslation }       from '../hooks/useTranslation'
import { usePageTitle }         from '../hooks/usePageTitle'
import useAuthStore             from '../store/useAuthStore'
import useThemeStore            from '../store/useThemeStore'
import useLanguageStore         from '../store/useLanguageStore'
import { updateProfile }        from '../services/auth'

// ── Pipeline config (localStorage only) ──────────────────────────────────────
const PIPELINE_DEFAULTS = {
  backend:                        'ollama',
  groq_api_key:                   '',
  ollama_model:                   'phi3.5:latest',
  embedding_confidence_threshold:  0.82,
  router_llm_fallback_threshold:   0.45,
  score_threshold_high:            0.80,
  score_threshold_medium:          0.60,
  llm_validation_threshold:        0.85,
  max_retries:                     3,
  timeout_seconds:                 60,
}
const LS_KEY = 'docai_pipeline_config'

function loadPipelineConfig() {
  try {
    const saved = localStorage.getItem(LS_KEY)
    return saved ? { ...PIPELINE_DEFAULTS, ...JSON.parse(saved) } : { ...PIPELINE_DEFAULTS }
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

function InfoBox({ children }) {
  return (
    <div style={{
      background: 'rgba(74,114,168,0.07)', border: '1px solid rgba(74,114,168,0.2)',
      borderRadius: 8, padding: '10px 14px', marginBottom: 20,
      fontSize: 12.5, color: 'var(--text-secondary)', display: 'flex', gap: 8,
    }}>
      <i className="ti ti-info-circle" style={{ color: 'var(--primary)', flexShrink: 0, marginTop: 1 }} />
      <span>{children}</span>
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

// ── Threshold slider ──────────────────────────────────────────────────────────
function ThresholdSlider({ label, description, name, value, min = 0, max = 1, step = 0.01, onChange }) {
  const pct = Math.round(value * 100)
  const color = pct >= 80 ? '#4a9a74' : pct >= 50 ? '#c88c3c' : '#c05555'
  return (
    <div style={{ marginBottom: 22 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 8 }}>
        <div>
          <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-primary)' }}>{label}</div>
          <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 2 }}>{description}</div>
        </div>
        <span style={{
          fontWeight: 700, fontSize: 13, color,
          background: color + '18', border: `1px solid ${color}33`,
          borderRadius: 6, padding: '2px 10px', fontFamily: 'ui-monospace, monospace', whiteSpace: 'nowrap',
        }}>
          {value.toFixed(2)}
        </span>
      </div>
      <input type="range" name={name} min={min} max={max} step={step} value={value}
        onChange={e => onChange(name, parseFloat(e.target.value))}
        style={{ width: '100%', accentColor: 'var(--primary)', cursor: 'pointer' }}
      />
      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--text-secondary)', marginTop: 3 }}>
        <span>{min}</span><span>{max}</span>
      </div>
    </div>
  )
}

// ── API key field ─────────────────────────────────────────────────────────────
function ApiKeyField({ value, onChange }) {
  const [show, setShow]     = useState(false)
  const [copied, setCopied] = useState(false)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState(null) // null | 'ok' | 'fail'
  const isSet = value.length > 0

  function handleCopy() {
    if (!value) return
    navigator.clipboard.writeText(value).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    })
  }

  async function handleTest() {
    if (!value) return
    setTesting(true)
    setTestResult(null)
    try {
      const t0 = Date.now()
      const res = await fetch('https://api.groq.com/openai/v1/models', {
        headers: { Authorization: `Bearer ${value}` },
      })
      const latency = Date.now() - t0
      if (res.ok) {
        setTestResult({ ok: true, latency })
        toast.success(`Groq connected · ${latency}ms`)
      } else {
        setTestResult({ ok: false })
        toast.error('Invalid API key')
      }
    } catch {
      setTestResult({ ok: false })
      toast.error('Connection failed')
    } finally {
      setTesting(false)
    }
  }

  return (
    <div>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
        <label style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-primary)', margin: 0 }}>
          Groq API Key
        </label>
        <span style={{
          fontSize: 11, fontWeight: 700, padding: '2px 8px', borderRadius: 20,
          background: isSet ? 'rgba(74,154,116,0.12)' : 'rgba(192,85,85,0.12)',
          color: isSet ? '#4a9a74' : '#c05555',
          border: `1px solid ${isSet ? 'rgba(74,154,116,0.3)' : 'rgba(192,85,85,0.3)'}`,
        }}>
          {isSet ? '● Configured' : '○ Not set'}
        </span>
      </div>

      <div style={{ position: 'relative', display: 'flex', gap: 8 }}>
        <div style={{ position: 'relative', flex: 1 }}>
          <i className="ti ti-key" style={{ position: 'absolute', left: 12, top: '50%', transform: 'translateY(-50%)', color: 'var(--text-secondary)', fontSize: 15, pointerEvents: 'none' }} />
          <input
            type={show ? 'text' : 'password'}
            placeholder="gsk_••••••••••••••••••••••••••••••"
            value={value}
            onChange={e => onChange('groq_api_key', e.target.value)}
            style={{
              width: '100%', background: 'var(--bg-deep)', border: '1px solid var(--border-color)',
              borderRadius: 8, color: 'var(--text-primary)', padding: '10px 80px 10px 36px',
              fontFamily: 'ui-monospace, monospace', fontSize: 13, outline: 'none', boxSizing: 'border-box',
              transition: 'border-color 0.2s',
            }}
            onFocus={e => e.target.style.borderColor = 'var(--primary)'}
            onBlur={e => e.target.style.borderColor = 'var(--border-color)'}
          />
          <div style={{ position: 'absolute', right: 8, top: '50%', transform: 'translateY(-50%)', display: 'flex', gap: 4 }}>
            <button type="button" onClick={handleCopy} disabled={!isSet} title="Copy" style={{
              background: copied ? 'rgba(74,154,116,0.12)' : 'rgba(255,255,255,0.05)',
              border: '1px solid var(--border-color)', borderRadius: 6,
              color: copied ? '#4a9a74' : 'var(--text-secondary)',
              padding: '4px 8px', cursor: isSet ? 'pointer' : 'not-allowed', fontSize: 13,
            }}>
              <i className={`ti ${copied ? 'ti-check' : 'ti-copy'}`} />
            </button>
            <button type="button" onClick={() => setShow(s => !s)} title={show ? 'Hide' : 'Reveal'} style={{
              background: show ? 'var(--primary-light)' : 'rgba(255,255,255,0.05)',
              border: '1px solid var(--border-color)', borderRadius: 6,
              color: show ? 'var(--primary)' : 'var(--text-secondary)',
              padding: '4px 8px', cursor: 'pointer', fontSize: 13,
            }}>
              <i className={`ti ${show ? 'ti-eye-off' : 'ti-eye'}`} />
            </button>
          </div>
        </div>
        <button type="button" onClick={handleTest} disabled={!isSet || testing} style={{
          background: testResult?.ok ? 'rgba(74,154,116,0.12)' : testResult?.ok === false ? 'rgba(192,85,85,0.12)' : 'var(--primary-light)',
          border: `1px solid ${testResult?.ok ? 'rgba(74,154,116,0.3)' : testResult?.ok === false ? 'rgba(192,85,85,0.3)' : 'rgba(74,114,168,0.3)'}`,
          color: testResult?.ok ? '#4a9a74' : testResult?.ok === false ? '#c05555' : 'var(--primary)',
          borderRadius: 8, padding: '10px 14px', fontSize: 13, fontWeight: 600,
          cursor: isSet && !testing ? 'pointer' : 'not-allowed', whiteSpace: 'nowrap',
          display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0,
        }}>
          <i className={`ti ${testing ? 'ti-loader-2' : testResult?.ok ? 'ti-wifi' : testResult?.ok === false ? 'ti-wifi-off' : 'ti-plug-connected'}`} />
          {testing ? 'Testing…' : testResult?.ok ? `OK · ${testResult.latency}ms` : testResult?.ok === false ? 'Failed' : 'Test'}
        </button>
      </div>

      <div style={{ marginTop: 8, fontSize: 12, color: 'var(--text-secondary)', display: 'flex', gap: 5 }}>
        <i className="ti ti-lock" style={{ fontSize: 12 }} />
        Stored in your browser only — never sent to our servers.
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
  const [advancedOpen, setAdvancedOpen]   = useState(false)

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

  function exportConfig() {
    const blob = new Blob([JSON.stringify(cfg, null, 2)], { type: 'application/json' })
    const url  = URL.createObjectURL(blob)
    const a    = document.createElement('a')
    a.href     = url
    a.download = 'docai-pipeline-config.json'
    a.click()
    URL.revokeObjectURL(url)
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
            { value: 'groq',   label: 'Groq API', icon: 'ti-cloud',  desc: 'Llama 4 Scout · 70B · 8B' },
            { value: 'ollama', label: 'Ollama',   icon: 'ti-server', desc: 'Phi-3.5 (local WSL)' },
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
          <ApiKeyField value={cfg.groq_api_key} onChange={setCfgField} />
        )}

        {cfg.backend === 'ollama' && (
          <FieldRow label={t('ollamaModel')} hint={t('ollamaInfo')}>
            <select value={cfg.ollama_model} onChange={e => setCfgField('ollama_model', e.target.value)}
              style={{
                width: '100%', background: 'var(--bg-deep)', border: '1px solid var(--border-color)',
                borderRadius: 8, color: 'var(--text-primary)', padding: '10px 14px', fontSize: 13,
              }}>
              <option value="phi3.5:latest">phi3.5:latest (recommended — 4 GB)</option>
              <option value="llama3.2:3b">llama3.2:3b</option>
              <option value="mistral:7b">mistral:7b</option>
            </select>
          </FieldRow>
        )}

        <div style={{ marginTop: 22, borderTop: '1px solid var(--border-color)', paddingTop: 18 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 24 }}>
            {[
              { key: 'max_retries',     label: t('maxRetries'),  code: 'MAX_RETRIES',     min: 1, max: 10, step: 1, suffix: '' },
              { key: 'timeout_seconds', label: t('apiTimeout'), code: 'TIMEOUT_SECONDS', min: 10, max: 120, step: 5, suffix: 's' },
            ].map(({ key, label, code, min, max, step, suffix }) => (
              <div key={key}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 13, color: 'var(--text-primary)' }}>{label}</div>
                    <div style={{ fontSize: 11, color: 'var(--text-secondary)', fontFamily: 'ui-monospace, monospace', marginTop: 2 }}>{code}</div>
                  </div>
                  <span style={{
                    fontWeight: 700, fontSize: 14, fontFamily: 'ui-monospace, monospace', color: 'var(--primary)',
                    background: 'var(--primary-light)', border: '1px solid rgba(74,114,168,0.25)', borderRadius: 6, padding: '2px 10px',
                  }}>
                    {cfg[key]}{suffix}
                  </span>
                </div>
                <input type="range" min={min} max={max} step={step} value={cfg[key]}
                  onChange={e => setCfgField(key, parseInt(e.target.value))}
                  style={{ width: '100%', accentColor: 'var(--primary)', cursor: 'pointer' }}
                />
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: 'var(--text-secondary)', marginTop: 3 }}>
                  <span>{min}{suffix}</span><span>{max}{suffix}</span>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Advanced thresholds — collapsed by default */}
        <div style={{ marginTop: 20, borderTop: '1px solid var(--border-color)', paddingTop: 16 }}>
          <button onClick={() => setAdvancedOpen(o => !o)} style={{
            background: 'none', border: 'none', cursor: 'pointer', padding: 0,
            display: 'flex', alignItems: 'center', gap: 8,
            color: 'var(--text-secondary)', fontSize: 13, fontWeight: 600,
          }}>
            <i className={`ti ${advancedOpen ? 'ti-chevron-down' : 'ti-chevron-right'}`} />
            Advanced thresholds
            <span style={{ fontSize: 11, color: 'var(--text-secondary)', fontWeight: 400 }}>— Agent tuning parameters</span>
          </button>

          {advancedOpen && (
            <div style={{ marginTop: 18 }}>
              <InfoBox>{t('agent1Desc')}</InfoBox>
              <ThresholdSlider label={t('embeddingThreshold')} description={t('embeddingThresholdDesc')} name="embedding_confidence_threshold" value={cfg.embedding_confidence_threshold} onChange={setCfgField} />
              <ThresholdSlider label={t('routerFallbackThreshold')} description={t('routerFallbackDesc')} name="router_llm_fallback_threshold" value={cfg.router_llm_fallback_threshold} onChange={setCfgField} />

              <div style={{ borderTop: '1px solid var(--border-color)', paddingTop: 18, marginTop: 6 }}>
                <InfoBox>{t('agent3Desc')}</InfoBox>
                <ThresholdSlider label={t('scoreThresholdHigh')} description={t('scoreThresholdHighDesc')} name="score_threshold_high" value={cfg.score_threshold_high} onChange={setCfgField} />
                <ThresholdSlider label={t('scoreThresholdMedium')} description={t('scoreThresholdMediumDesc')} name="score_threshold_medium" value={cfg.score_threshold_medium} onChange={setCfgField} />
                <ThresholdSlider label={t('llmValidationThreshold')} description={t('llmValidationDesc')} name="llm_validation_threshold" value={cfg.llm_validation_threshold} onChange={setCfgField} />
              </div>
            </div>
          )}
        </div>

        <div style={{ display: 'flex', gap: 10, marginTop: 22, borderTop: '1px solid var(--border-color)', paddingTop: 18 }}>
          <SaveRow onSave={savePipeline} saving={false} saved={pipelineSaved} />
          <button onClick={exportConfig} style={{
            background: 'transparent', border: '1px solid var(--border-color)',
            color: 'var(--text-secondary)', borderRadius: 8, padding: '9px 16px', fontSize: 13,
            cursor: 'pointer', display: 'flex', alignItems: 'center', gap: 6,
          }}
            onMouseEnter={e => e.currentTarget.style.borderColor = 'var(--primary)'}
            onMouseLeave={e => e.currentTarget.style.borderColor = 'var(--border-color)'}
          >
            <i className="ti ti-download" /> Export config
          </button>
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
