/**
 * AdminDashboard.jsx — Full admin control panel
 * Tabs: Overview (charts + KPIs) | Approvals | Users | Documents | Activity | System
 */

import { useEffect, useState, useCallback } from 'react'
import { Link } from 'react-router-dom'
import ReactApexChart from 'react-apexcharts'
import StatusBadge from '../components/common/StatusBadge'
import { formatDate } from '../utils/formatters'
import { useTranslation } from '../hooks/useTranslation'
import { usePageTitle }   from '../hooks/usePageTitle'
import {
  getAdminStats, getAdminUsers, getPendingUsers,
  createUser, updateUserRole, deleteUser,
  approveUser, rejectUser,
  getAdminDocuments, adminDeleteDocument,
  getActivityLog, getEmailSettings, saveEmailSettings, testEmail,
} from '../services/admin'

const ROLES = ['banking', 'insurance', 'compliance', 'admin']
const ROLE_COLORS = {
  admin: '#f5a623', banking: '#58a6ff', insurance: '#00a76f', compliance: '#a78bfa',
}
const PAGE_SIZE = 10

// ── Small helpers ─────────────────────────────────────────────────────────────
function KPICard({ icon, label, value, variant = 'primary', badge }) {
  return (
    <div className={`kpi-card ${variant}`} style={{ position: 'relative' }}>
      {badge > 0 && (
        <span style={{
          position: 'absolute', top: 10, right: 10,
          background: '#ef4444', color: '#fff', borderRadius: 20,
          fontSize: 11, fontWeight: 700, padding: '1px 7px',
        }}>{badge}</span>
      )}
      <div className={`kpi-icon ${variant}`}><i className={`ti ${icon}`} /></div>
      <div className="kpi-value">{value ?? '—'}</div>
      <div className="kpi-label">{label}</div>
    </div>
  )
}

function RoleBadge({ role }) {
  const color = ROLE_COLORS[role] || '#94a3b8'
  return (
    <span style={{
      display: 'inline-block', padding: '2px 10px', borderRadius: 20,
      fontSize: 12, fontWeight: 600,
      background: color + '22', color, border: `1px solid ${color}44`,
    }}>{role}</span>
  )
}


function ConfirmModal({ message, onConfirm, onCancel, t }) {
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 9999, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ background: '#1e293b', borderRadius: 12, padding: 32, maxWidth: 400, width: '90%', border: '1px solid rgba(255,255,255,0.08)' }}>
        <div style={{ fontSize: 15, color: '#e2e8f0', marginBottom: 24 }}>{message}</div>
        <div style={{ display: 'flex', gap: 12, justifyContent: 'flex-end' }}>
          <button className="btn btn-secondary btn-sm" onClick={onCancel}>{t('cancel')}</button>
          <button className="btn btn-danger btn-sm" onClick={onConfirm}>{t('confirm')}</button>
        </div>
      </div>
    </div>
  )
}

function CreateUserModal({ onClose, onCreated, t }) {
  const [form, setForm] = useState({ name: '', email: '', password: '', role: 'banking' })
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState(null)

  async function handleSubmit(e) {
    e.preventDefault()
    setErr(null)
    if (!form.name || !form.email || !form.password) { setErr(t('allFieldsRequired')); return }
    if (form.password.length < 6) { setErr(t('passwordMinChars')); return }
    setLoading(true)
    try {
      const user = await createUser(form)
      onCreated(user)
      onClose()
    } catch (e) {
      setErr(e?.response?.data?.detail || t('failedCreateUser'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 9999, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ background: '#1e293b', borderRadius: 14, padding: 32, maxWidth: 440, width: '90%', border: '1px solid rgba(255,255,255,0.08)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
          <h5 style={{ margin: 0, color: '#e2e8f0' }}>{t('createNewUser')}</h5>
          <button onClick={onClose} style={{ background: 'none', border: 'none', color: '#64748b', cursor: 'pointer', fontSize: 20 }}>✕</button>
        </div>
        {err && <div style={{ background: '#7f1d1d33', color: '#fca5a5', borderRadius: 8, padding: '8px 14px', marginBottom: 16, fontSize: 13 }}>{err}</div>}
        <form onSubmit={handleSubmit}>
          {[
            { label: t('fullName'), name: 'name', type: 'text', placeholder: 'Mariem Nasri' },
            { label: t('emailAddress'), name: 'email', type: 'email', placeholder: 'user@vermeg.com' },
            { label: t('password'), name: 'password', type: 'password', placeholder: t('passwordMinChars') },
          ].map(f => (
            <div key={f.name} style={{ marginBottom: 16 }}>
              <label style={{ display: 'block', fontSize: 13, color: '#94a3b8', marginBottom: 6 }}>{f.label}</label>
              <input
                type={f.type} placeholder={f.placeholder} value={form[f.name]}
                onChange={e => setForm({ ...form, [f.name]: e.target.value })}
                style={{ width: '100%', background: '#0f172a', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8, color: '#e2e8f0', padding: '9px 14px', fontSize: 14 }}
              />
            </div>
          ))}
          <div style={{ marginBottom: 20 }}>
            <label style={{ display: 'block', fontSize: 13, color: '#94a3b8', marginBottom: 6 }}>{t('role')}</label>
            <div style={{ display: 'flex', gap: 8 }}>
              {ROLES.map(r => (
                <button key={r} type="button" onClick={() => setForm({ ...form, role: r })} style={{
                  flex: 1, padding: '7px 4px', borderRadius: 8, fontSize: 12, cursor: 'pointer',
                  border: `2px solid ${form.role === r ? ROLE_COLORS[r] : 'rgba(255,255,255,0.1)'}`,
                  background: form.role === r ? ROLE_COLORS[r] + '18' : 'transparent',
                  color: form.role === r ? ROLE_COLORS[r] : '#64748b', fontWeight: form.role === r ? 700 : 400,
                }}>{r}</button>
              ))}
            </div>
          </div>
          <div style={{ display: 'flex', gap: 10, justifyContent: 'flex-end' }}>
            <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>{t('cancel')}</button>
            <button type="submit" className="btn btn-success btn-sm" disabled={loading}>
              {loading ? t('creating') : t('createUser')}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function AdminDashboard() {
  const { t } = useTranslation()
  usePageTitle(t('adminDashboard'))

  const [activeTab, setActiveTab] = useState('overview')
  const [stats, setStats]         = useState(null)
  const [users, setUsers]         = useState([])
  const [pending, setPending]     = useState([])
  const [docs, setDocs]           = useState([])
  const [totalDocs, setTotalDocs] = useState(0)
  const [activity, setActivity]   = useState([])
  const [loading, setLoading]     = useState(false)

  const [docSearch, setDocSearch]   = useState('')
  const [docStatus, setDocStatus]   = useState('')
  const [docPage, setDocPage]       = useState(0)

  const [emailCfg, setEmailCfg]     = useState(null)
  const [emailForm, setEmailForm]   = useState({ smtp_host: 'smtp.gmail.com', smtp_port: '587', smtp_user: '', smtp_password: '', admin_email: '', app_url: 'http://localhost:3000' })
  const [emailSaving, setEmailSaving] = useState(false)
  const [confirm, setConfirm]       = useState(null)
  const [roleEditing, setRoleEditing] = useState(null)
  const [roleValue, setRoleValue]   = useState('')
  const [showCreateUser, setShowCreateUser] = useState(false)
  const [flash, setFlash]           = useState(null)

  const showFlash = (msg, isErr = false) => {
    setFlash({ msg, isErr })
    setTimeout(() => setFlash(null), 3500)
  }

  // ── Loaders ──────────────────────────────────────────────────────────────────
  const loadStats = useCallback(async () => {
    try { setStats(await getAdminStats()) } catch { /**/ }
  }, [])

  const loadUsers = useCallback(async () => {
    setLoading(true)
    try {
      const [u, p] = await Promise.all([getAdminUsers(), getPendingUsers()])
      setUsers(u.users || [])
      setPending(p.users || [])
    } catch { showFlash(t('failedLoadUsers'), true) }
    finally { setLoading(false) }
  }, [])

  const loadDocs = useCallback(async () => {
    setLoading(true)
    try {
      const data = await getAdminDocuments({ search: docSearch, status_filter: docStatus, limit: PAGE_SIZE, offset: docPage * PAGE_SIZE })
      setDocs(data.documents || [])
      setTotalDocs(data.total || 0)
    } catch { showFlash(t('failedLoadDocuments'), true) }
    finally { setLoading(false) }
  }, [docSearch, docStatus, docPage])

  const loadActivity = useCallback(async () => {
    setLoading(true)
    try { setActivity((await getActivityLog(50)).activity || []) }
    catch { showFlash(t('failedLoadActivity'), true) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => {
    loadStats()
    const interval = setInterval(loadStats, 30_000)
    return () => clearInterval(interval)
  }, [loadStats])
  useEffect(() => {
    if (activeTab === 'users' || activeTab === 'approvals') loadUsers()
    if (activeTab === 'documents') loadDocs()
    if (activeTab === 'activity') loadActivity()
    if (activeTab === 'system') {
      getEmailSettings().then(cfg => {
        setEmailCfg(cfg)
        setEmailForm(f => ({ ...f, smtp_host: cfg.smtp_host || 'smtp.gmail.com', smtp_port: cfg.smtp_port || '587', smtp_user: cfg.smtp_user || '', admin_email: cfg.admin_email || '', app_url: cfg.app_url || 'http://localhost:3000' }))
      }).catch(() => {})
    }
  }, [activeTab, loadUsers, loadDocs, loadActivity])

  // ── Actions ──────────────────────────────────────────────────────────────────
  async function handleRoleSave(email) {
    try {
      await updateUserRole(email, roleValue)
      setUsers(u => u.map(x => x.email === email ? { ...x, role: roleValue } : x))
      setRoleEditing(null)
      showFlash(t('roleUpdated'))
    } catch (e) { showFlash(e?.response?.data?.detail || t('error'), true) }
  }

  async function handleConfirmedAction() {
    const { action, id, label } = confirm
    setConfirm(null)
    try {
      if (action === 'deleteUser') {
        await deleteUser(id); setUsers(u => u.filter(x => x.email !== id)); showFlash(t('userDeleted'))
      } else if (action === 'deleteDoc') {
        await adminDeleteDocument(id); setDocs(d => d.filter(x => x.id !== id)); showFlash(t('documentDeleted'))
      } else if (action === 'rejectUser') {
        await rejectUser(id); setPending(p => p.filter(x => x.email !== id)); loadStats(); showFlash(t('userRejected'))
      }
    } catch (e) { showFlash(e?.response?.data?.detail || t('error'), true) }
  }

  async function handleApprove(email) {
    try {
      await approveUser(email)
      setPending(p => p.filter(x => x.email !== email))
      loadStats(); loadUsers()
      showFlash(t('userApproved'))
    } catch (e) { showFlash(e?.response?.data?.detail || t('error'), true) }
  }

  // ── Chart data ────────────────────────────────────────────────────────────────
  const byType = stats?.by_type || {}
  const chartLabels = Object.keys(byType)
  const chartValues = Object.values(byType)

  const roleLabels = Object.keys(stats?.by_role || { admin: 0, banking: 0, insurance: 0, compliance: 0 })
  const roleValues = Object.values(stats?.by_role || { admin: 0, banking: 0, insurance: 0, compliance: 0 })
  const roleColors = roleLabels.map(r => ROLE_COLORS[r] || '#94a3b8')

  const roleBarOptions = {
    chart: { type: 'bar', fontFamily: 'Inter, sans-serif', background: 'transparent', toolbar: { show: false } },
    plotOptions: { bar: { borderRadius: 6, horizontal: true, barHeight: '55%' } },
    colors: roleColors,
    xaxis: { categories: roleLabels, labels: { style: { colors: '#94a3b8', fontSize: '13px' } } },
    yaxis: { labels: { style: { colors: '#94a3b8', fontSize: '13px' } } },
    grid: { borderColor: 'rgba(255,255,255,0.06)' },
    dataLabels: { enabled: true, style: { colors: ['#fff'], fontSize: '12px' } },
    tooltip: { theme: 'dark' },
    fill: { colors: roleColors },
  }

  const tabs = [
    { key: 'overview',   label: t('tabOverview'),   icon: 'ti-layout-dashboard' },
    { key: 'approvals',  label: t('tabApprovals'),  icon: 'ti-user-check', badge: stats?.pending_users },
    { key: 'users',      label: t('users'),         icon: 'ti-users' },
    { key: 'activity',   label: t('tabActivity'),   icon: 'ti-history' },
  ]

  const totalPages = Math.ceil(totalDocs / PAGE_SIZE)

  // Compute KPI rates from raw counts when available to ensure dynamic values
  const totalDocsForRate = stats?.total_documents ?? 0
  const successRate = totalDocsForRate > 0 ? Math.round(((totalDocsForRate - (stats?.error_count ?? 0)) / totalDocsForRate) * 100) : (stats?.success_rate ?? 0)
  const errorRate = totalDocsForRate > 0 ? Math.round(((stats?.error_count ?? 0) / totalDocsForRate) * 100) : (stats?.error_rate ?? 0)
  const ocrFailRate = totalDocsForRate > 0 ? Math.round(((stats?.ocr_fail_count ?? 0) / totalDocsForRate) * 100) : (stats?.ocr_fail_rate ?? 0)
  const agentFailRate = totalDocsForRate > 0 ? Math.round(((stats?.agent_fail_count ?? 0) / totalDocsForRate) * 100) : (stats?.agent_fail_rate ?? 0)

  return (
    <div style={{ padding: '24px 28px', maxWidth: 1200 }}>

      {/* ── Header ── */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 28 }}>
        <div style={{ width: 40, height: 40, borderRadius: 10, background: 'linear-gradient(135deg, #f5a623, #e67e22)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <i className="ti ti-shield-check" style={{ fontSize: 20, color: '#fff' }} />
        </div>
        <div>
          <h4 style={{ margin: 0, color: 'var(--text-primary)', fontWeight: 700 }}>{t('adminDashboard')}</h4>
          <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{t('fullPlatformControl')}</div>
        </div>
      </div>

      {/* ── Flash ── */}
      {flash && (
        <div style={{
          padding: '10px 16px', borderRadius: 8, marginBottom: 20, fontSize: 14,
          background: flash.isErr ? '#7f1d1d33' : '#14532d33',
          color: flash.isErr ? '#fca5a5' : '#86efac',
          border: `1px solid ${flash.isErr ? '#ef444444' : '#22c55e44'}`,
        }}>
          <i className={`ti ${flash.isErr ? 'ti-alert-circle' : 'ti-circle-check'}`} style={{ marginRight: 8 }} />
          {flash.msg}
        </div>
      )}

      {/* ── Tabs ── */}
      <div style={{ display: 'flex', gap: 4, marginBottom: 24, borderBottom: '1px solid var(--border-color)', flexWrap: 'wrap' }}>
        {tabs.map(tab => (
          <button key={tab.key} onClick={() => setActiveTab(tab.key)} style={{
            background: 'none', border: 'none', cursor: 'pointer',
            padding: '10px 16px', borderRadius: '8px 8px 0 0',
            display: 'flex', alignItems: 'center', gap: 6, fontSize: 14, position: 'relative',
            fontWeight: activeTab === tab.key ? 600 : 400,
            color: activeTab === tab.key ? 'var(--primary)' : 'var(--text-secondary)',
            borderBottom: activeTab === tab.key ? '2px solid var(--primary)' : '2px solid transparent',
          }}>
            <i className={`ti ${tab.icon}`} />
            {tab.label}
            {tab.badge > 0 && (
              <span style={{ background: '#ef4444', color: '#fff', borderRadius: 20, fontSize: 10, fontWeight: 700, padding: '1px 6px' }}>{tab.badge}</span>
            )}
          </button>
        ))}
      </div>

      {/* TAB: Overview */}
      {activeTab === 'overview' && (
        <div>
          {/* ── Rate cards ── */}
          <div className="row g-4 mb-4">
            {[
              { icon: 'ti-circle-check', label: 'Success Rate',  value: `${successRate}%`,  color: '#4a9a74', bg: 'rgba(74,154,116,0.10)' },
              { icon: 'ti-alert-circle', label: 'Error Rate',    value: `${errorRate}%`,    color: '#c05555', bg: 'rgba(192,85,85,0.10)'  },
              { icon: 'ti-scan',         label: 'OCR Failures',  value: `${ocrFailRate}%`, color: '#c88c3c', bg: 'rgba(200,140,60,0.10)' },
              { icon: 'ti-robot',        label: 'Agent Failures',value: `${agentFailRate}%`,color: '#7b7fd4', bg: 'rgba(123,127,212,0.10)'},
            ].map(card => (
              <div key={card.label} className="col-6 col-xl-3">
                <div style={{
                  background: 'var(--bg-card)', border: '1px solid var(--border-color)',
                  borderRadius: 'var(--card-radius)', padding: '22px 20px',
                  display: 'flex', flexDirection: 'column', gap: 10,
                }}>
                  <div style={{ width: 40, height: 40, borderRadius: 10, background: card.bg, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                    <i className={`ti ${card.icon}`} style={{ color: card.color, fontSize: 20 }} />
                  </div>
                  <div style={{ fontSize: 28, fontWeight: 700, color: card.color, lineHeight: 1 }}>{card.value}</div>
                  <div style={{ fontSize: 13, color: 'var(--text-secondary)', fontWeight: 500 }}>{card.label}</div>
                </div>
              </div>
            ))}
          </div>

          {/* ── GLM Cost card ── */}
          <div style={{
            background: 'var(--bg-card)', border: '1px solid var(--border-color)',
            borderRadius: 'var(--card-radius)', padding: '18px 22px', marginBottom: 16,
            display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 16,
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
              <div style={{ width: 40, height: 40, borderRadius: 10, background: 'rgba(74,114,168,0.12)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                <i className="ti ti-receipt-2" style={{ color: 'var(--primary)', fontSize: 20 }} />
              </div>
              <div>
                <div style={{ fontWeight: 700, fontSize: 22, color: 'var(--text-primary)', lineHeight: 1 }}>
                  ${(stats?.total_ocr_cost ?? 0).toFixed(4)}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 3 }}>Total GLM-OCR spend</div>
              </div>
            </div>
            <div style={{ display: 'flex', gap: 28 }}>
              <div style={{ textAlign: 'center' }}>
                <div style={{ fontWeight: 700, fontSize: 16, color: 'var(--text-primary)' }}>
                  {(stats?.total_ocr_tokens ?? 0).toLocaleString()}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Total tokens</div>
              </div>
              <div style={{ textAlign: 'center' }}>
                <div style={{ fontWeight: 700, fontSize: 16, color: 'var(--text-primary)' }}>
                  ${(stats?.avg_ocr_cost ?? 0).toFixed(4)}
                </div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Avg cost / doc</div>
              </div>
              <div style={{ textAlign: 'center' }}>
                <div style={{ fontWeight: 700, fontSize: 16, color: 'var(--text-primary)' }}>$0.03</div>
                <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>Per 1M tokens</div>
              </div>
            </div>
          </div>

          {/* ── Failure breakdown bar ── */}
          <div style={{ background: 'var(--bg-card)', border: '1px solid var(--border-color)', borderRadius: 'var(--card-radius)', padding: 24 }}>
            <h6 style={{ color: 'var(--text-secondary)', marginBottom: 20, fontWeight: 600, fontSize: 12, textTransform: 'uppercase', letterSpacing: 1 }}>
              Failure Breakdown
            </h6>
            {(stats?.error_count ?? 0) === 0 ? (
              <div style={{ textAlign: 'center', padding: '24px 0', color: 'var(--text-secondary)', fontSize: 13 }}>
                <i className="ti ti-circle-check" style={{ fontSize: 28, color: '#4a9a74', display: 'block', marginBottom: 8 }} />
                No failures recorded
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
                {(() => {
                  const total = stats?.total_documents ?? 0
                  return [
                    { label: 'OCR failures',   count: stats?.ocr_fail_count ?? 0,   color: '#c88c3c' },
                    { label: 'Agent failures', count: stats?.agent_fail_count ?? 0, color: '#7b7fd4' },
                  ].map(row => {
                    const rate = total > 0 ? Math.round((row.count / total) * 100) : 0
                    return (
                      <div key={row.label}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 6 }}>
                          <span style={{ fontSize: 13, color: 'var(--text-primary)', fontWeight: 500 }}>{row.label}</span>
                          <span style={{ fontSize: 13, color: row.color, fontWeight: 700 }}>
                            {row.count} doc{row.count !== 1 ? 's' : ''} &nbsp;·&nbsp; {rate}%
                          </span>
                        </div>
                        <div style={{ height: 8, borderRadius: 4, background: 'rgba(255,255,255,0.06)', overflow: 'hidden' }}>
                          <div style={{ width: `${rate}%`, height: '100%', borderRadius: 4, background: row.color, transition: 'width 0.5s ease' }} />
                        </div>
                      </div>
                    )
                  })
                })()}
                <div style={{ marginTop: 8, fontSize: 12, color: 'var(--text-secondary)' }}>
                  Total errors: <strong style={{ color: 'var(--text-primary)' }}>{stats?.error_count}</strong> out of {stats?.total_documents} documents
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB: Approvals */}
      {activeTab === 'approvals' && (
        <div className="card-box" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '16px 20px', borderBottom: '1px solid var(--border-color)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{t('pendingRegistrations')}</span>
            <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{pending.length} {t('waiting')}</span>
          </div>
          {loading ? (
            <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-secondary)' }}>{t('loading')}</div>
          ) : pending.length === 0 ? (
            <div style={{ padding: 48, textAlign: 'center' }}>
              <i className="ti ti-circle-check" style={{ fontSize: 40, color: '#00a76f', display: 'block', marginBottom: 12 }} />
              <div style={{ color: 'var(--text-secondary)', fontSize: 14 }}>{t('noPendingApprovals')}</div>
            </div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ background: 'rgba(255,255,255,0.02)' }}>
                    {[t('name'), t('emailAddress'), t('role'), t('registered'), t('actions')].map(h => (
                      <th key={h} style={{ padding: '12px 16px', textAlign: 'left', fontSize: 12, color: 'var(--text-secondary)', fontWeight: 600, textTransform: 'uppercase' }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {pending.map((u, i) => (
                    <tr key={u.email} style={{ borderTop: i > 0 ? '1px solid var(--border-color)' : 'none' }}>
                      <td style={{ padding: '14px 16px', color: 'var(--text-primary)' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                          <div style={{ width: 34, height: 34, borderRadius: '50%', background: 'linear-gradient(135deg, #f5a623, #e67e22)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 14, fontWeight: 700, color: '#fff' }}>
                            {u.name?.charAt(0).toUpperCase()}
                          </div>
                          {u.name}
                        </div>
                      </td>
                      <td style={{ padding: '14px 16px', color: 'var(--text-secondary)', fontSize: 13 }}>{u.email}</td>
                      <td style={{ padding: '14px 16px' }}><RoleBadge role={u.role} /></td>
                      <td style={{ padding: '14px 16px', color: 'var(--text-secondary)', fontSize: 13 }}>{formatDate(u.created_at) || '—'}</td>
                      <td style={{ padding: '14px 16px' }}>
                        <div style={{ display: 'flex', gap: 8 }}>
                          <button className="btn btn-success btn-sm" style={{ padding: '5px 14px', fontSize: 12 }} onClick={() => handleApprove(u.email)}>
                            <i className="ti ti-check" /> {t('approve')}
                          </button>
                          <button className="btn btn-danger btn-sm" style={{ padding: '5px 14px', fontSize: 12 }}
                            onClick={() => setConfirm({ type: 'user', id: u.email, action: 'rejectUser', label: u.name })}>
                            <i className="ti ti-x" /> {t('reject')}
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* TAB: Users */}
      {activeTab === 'users' && (
        <div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 16 }}>
            <button className="btn btn-success btn-sm" style={{ padding: '8px 18px' }} onClick={() => setShowCreateUser(true)}>
              <i className="ti ti-user-plus" /> {t('createUser')}
            </button>
          </div>
          <div className="card-box" style={{ padding: 0, overflow: 'hidden' }}>
            <div style={{ padding: '16px 20px', borderBottom: '1px solid var(--border-color)', display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{t('allUsers')}</span>
              <span style={{ fontSize: 13, color: 'var(--text-secondary)' }}>{users.length} {t('total')}</span>
            </div>
            {loading ? (
              <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-secondary)' }}>{t('loading')}</div>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                  <thead>
                    <tr style={{ background: 'rgba(255,255,255,0.02)' }}>
                      {[t('user'), t('emailAddress'), t('role'), t('docs'), t('created'), t('actions')].map(h => (
                        <th key={h} style={{ padding: '12px 16px', textAlign: 'left', fontSize: 12, color: 'var(--text-secondary)', fontWeight: 600, textTransform: 'uppercase' }}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u, i) => (
                      <tr key={u.email} style={{ borderTop: i > 0 ? '1px solid var(--border-color)' : 'none' }}>
                        <td style={{ padding: '12px 16px', color: 'var(--text-primary)' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                            <div style={{ width: 32, height: 32, borderRadius: '50%', background: 'linear-gradient(135deg, #00a76f, #00875a)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 13, fontWeight: 700, color: '#fff', flexShrink: 0 }}>
                              {u.name?.charAt(0).toUpperCase()}
                            </div>
                            {u.name}
                          </div>
                        </td>
                        <td style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontSize: 13 }}>{u.email}</td>
                        <td style={{ padding: '12px 16px' }}>
                          {roleEditing === u.email ? (
                            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                              <select value={roleValue} onChange={e => setRoleValue(e.target.value)}
                                style={{ background: '#1e293b', border: '1px solid rgba(255,255,255,0.12)', borderRadius: 6, color: '#e2e8f0', padding: '4px 8px', fontSize: 13 }}>
                                {ROLES.map(r => <option key={r} value={r}>{r}</option>)}
                              </select>
                              <button className="btn btn-success btn-sm" style={{ padding: '3px 10px', fontSize: 12 }} onClick={() => handleRoleSave(u.email)}>{t('save')}</button>
                              <button className="btn btn-secondary btn-sm" style={{ padding: '3px 8px', fontSize: 12 }} onClick={() => setRoleEditing(null)}>✕</button>
                            </div>
                          ) : (
                            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                              <RoleBadge role={u.role} />
                              <button onClick={() => { setRoleEditing(u.email); setRoleValue(u.role) }}
                                style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-secondary)', padding: 0 }} title="Edit role">
                                <i className="ti ti-edit" style={{ fontSize: 14 }} />
                              </button>
                            </div>
                          )}
                        </td>
                        <td style={{ padding: '12px 16px', color: 'var(--text-primary)', fontWeight: 600 }}>{u.doc_count ?? 0}</td>
                        <td style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontSize: 13 }}>{formatDate(u.created_at) || '—'}</td>
                        <td style={{ padding: '12px 16px' }}>
                          <button className="btn btn-danger btn-sm" style={{ padding: '4px 12px', fontSize: 12 }}
                            onClick={() => setConfirm({ type: 'user', id: u.email, action: 'deleteUser', label: u.name })}>
                            <i className="ti ti-trash" /> {t('delete')}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB: Documents */}

      {/* TAB: Activity */}
      {activeTab === 'activity' && (
        <div className="card-box" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '16px 20px', borderBottom: '1px solid var(--border-color)' }}>
            <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{t('recentActivity')}</span>
          </div>
          {loading ? (
            <div style={{ padding: 40, textAlign: 'center', color: 'var(--text-secondary)' }}>{t('loading')}</div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ background: 'rgba(255,255,255,0.02)' }}>
                    {[t('documentName'), t('type'), t('user'), t('status'), t('uploaded'), t('completed')].map(h => (
                      <th key={h} style={{ padding: '12px 16px', textAlign: 'left', fontSize: 12, color: 'var(--text-secondary)', fontWeight: 600, textTransform: 'uppercase' }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {activity.length === 0 ? (
                    <tr><td colSpan={6} style={{ padding: 32, textAlign: 'center', color: 'var(--text-secondary)' }}>{t('noActivity')}</td></tr>
                  ) : activity.map((a, i) => (
                    <tr key={a.id} style={{ borderTop: i > 0 ? '1px solid var(--border-color)' : 'none' }}>
                      <td style={{ padding: '12px 16px', color: 'var(--text-primary)', maxWidth: 200 }}>
                        <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: 13 }}>{a.name}</div>
                      </td>
                      <td style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontSize: 13 }}>{a.doc_subtype || '—'}</td>
                      <td style={{ padding: '12px 16px' }}>
                        <div style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{a.user_email || '—'}</div>
                        {a.user_role && <RoleBadge role={a.user_role} />}
                      </td>
                      <td style={{ padding: '12px 16px' }}><StatusBadge status={a.status} /></td>
                      <td style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontSize: 12 }}>{formatDate(a.created_at)}</td>
                      <td style={{ padding: '12px 16px', color: 'var(--text-secondary)', fontSize: 12 }}>{formatDate(a.completed_at) || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}


      {/* ── Modals ── */}
      {confirm && (
        <ConfirmModal
          message={`${confirm.action === 'rejectUser' ? t('reject') : t('delete')} "${confirm.label}"?`}
          onConfirm={handleConfirmedAction}
          onCancel={() => setConfirm(null)}
          t={t}
        />
      )}
      {showCreateUser && (
        <CreateUserModal
          onClose={() => setShowCreateUser(false)}
          onCreated={user => { setUsers(u => [{ ...user, source: 'database', doc_count: 0 }, ...u]); showFlash(`${t('userApproved')}: ${user.email}`) }}
          t={t}
        />
      )}
    </div>
  )
}


