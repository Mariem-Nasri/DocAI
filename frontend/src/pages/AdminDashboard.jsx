/**
 * AdminDashboard.jsx — Full admin control panel
 * Tabs: Overview (charts + KPIs) | Approvals | Users | Documents | Activity
 */

import { useEffect, useState, useCallback } from 'react'
import { Link } from 'react-router-dom'
import ReactApexChart from 'react-apexcharts'
import StatusBadge from '../components/common/StatusBadge'
import { formatDate } from '../utils/formatters'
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

function SourceBadge({ source }) {
  return (
    <span style={{
      display: 'inline-block', padding: '1px 8px', borderRadius: 20,
      fontSize: 11, fontWeight: 500,
      background: source === 'hardcoded' ? '#1e40af22' : '#16503022',
      color: source === 'hardcoded' ? '#93c5fd' : '#6ee7b7',
      border: `1px solid ${source === 'hardcoded' ? '#3b82f644' : '#34d39944'}`,
    }}>{source === 'hardcoded' ? 'built-in' : 'registered'}</span>
  )
}

function ConfirmModal({ message, onConfirm, onCancel }) {
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 9999, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ background: '#1e293b', borderRadius: 12, padding: 32, maxWidth: 400, width: '90%', border: '1px solid rgba(255,255,255,0.08)' }}>
        <div style={{ fontSize: 15, color: '#e2e8f0', marginBottom: 24 }}>{message}</div>
        <div style={{ display: 'flex', gap: 12, justifyContent: 'flex-end' }}>
          <button className="btn btn-secondary btn-sm" onClick={onCancel}>Cancel</button>
          <button className="btn btn-danger btn-sm" onClick={onConfirm}>Confirm</button>
        </div>
      </div>
    </div>
  )
}

function CreateUserModal({ onClose, onCreated }) {
  const [form, setForm] = useState({ name: '', email: '', password: '', role: 'banking' })
  const [loading, setLoading] = useState(false)
  const [err, setErr] = useState(null)

  async function handleSubmit(e) {
    e.preventDefault()
    setErr(null)
    if (!form.name || !form.email || !form.password) { setErr('All fields required'); return }
    if (form.password.length < 6) { setErr('Password min 6 characters'); return }
    setLoading(true)
    try {
      const user = await createUser(form)
      onCreated(user)
      onClose()
    } catch (e) {
      setErr(e?.response?.data?.detail || 'Failed to create user')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 9999, background: 'rgba(0,0,0,0.6)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
      <div style={{ background: '#1e293b', borderRadius: 14, padding: 32, maxWidth: 440, width: '90%', border: '1px solid rgba(255,255,255,0.08)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 24 }}>
          <h5 style={{ margin: 0, color: '#e2e8f0' }}>Create New User</h5>
          <button onClick={onClose} style={{ background: 'none', border: 'none', color: '#64748b', cursor: 'pointer', fontSize: 20 }}>✕</button>
        </div>
        {err && <div style={{ background: '#7f1d1d33', color: '#fca5a5', borderRadius: 8, padding: '8px 14px', marginBottom: 16, fontSize: 13 }}>{err}</div>}
        <form onSubmit={handleSubmit}>
          {[
            { label: 'Full Name', name: 'name', type: 'text', placeholder: 'Mariem Nasri' },
            { label: 'Email', name: 'email', type: 'email', placeholder: 'user@vermeg.com' },
            { label: 'Password', name: 'password', type: 'password', placeholder: 'Min. 6 characters' },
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
            <label style={{ display: 'block', fontSize: 13, color: '#94a3b8', marginBottom: 6 }}>Role</label>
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
            <button type="button" className="btn btn-secondary btn-sm" onClick={onClose}>Cancel</button>
            <button type="submit" className="btn btn-success btn-sm" disabled={loading}>
              {loading ? 'Creating…' : 'Create User'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

// ── Main Page ─────────────────────────────────────────────────────────────────
export default function AdminDashboard() {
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
    } catch { showFlash('Failed to load users', true) }
    finally { setLoading(false) }
  }, [])

  const loadDocs = useCallback(async () => {
    setLoading(true)
    try {
      const data = await getAdminDocuments({ search: docSearch, status_filter: docStatus, limit: PAGE_SIZE, offset: docPage * PAGE_SIZE })
      setDocs(data.documents || [])
      setTotalDocs(data.total || 0)
    } catch { showFlash('Failed to load documents', true) }
    finally { setLoading(false) }
  }, [docSearch, docStatus, docPage])

  const loadActivity = useCallback(async () => {
    setLoading(true)
    try { setActivity((await getActivityLog(50)).activity || []) }
    catch { showFlash('Failed to load activity', true) }
    finally { setLoading(false) }
  }, [])

  useEffect(() => { loadStats() }, [loadStats])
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
      showFlash(`Role updated to "${roleValue}"`)
    } catch (e) { showFlash(e?.response?.data?.detail || 'Failed', true) }
  }

  async function handleConfirmedAction() {
    const { type, id, action } = confirm
    setConfirm(null)
    try {
      if (action === 'deleteUser') {
        await deleteUser(id); setUsers(u => u.filter(x => x.email !== id)); showFlash(`User deleted`)
      } else if (action === 'deleteDoc') {
        await adminDeleteDocument(id); setDocs(d => d.filter(x => x.id !== id)); showFlash(`Document deleted`)
      } else if (action === 'rejectUser') {
        await rejectUser(id); setPending(p => p.filter(x => x.email !== id)); loadStats(); showFlash(`User rejected`)
      }
    } catch (e) { showFlash(e?.response?.data?.detail || 'Action failed', true) }
  }

  async function handleApprove(email) {
    try {
      await approveUser(email)
      setPending(p => p.filter(x => x.email !== email))
      loadStats(); loadUsers()
      showFlash(`User ${email} approved`)
    } catch (e) { showFlash(e?.response?.data?.detail || 'Failed', true) }
  }

  // ── Chart data ────────────────────────────────────────────────────────────────
  const byType = stats?.by_type || {}
  const chartLabels = Object.keys(byType)
  const chartValues = Object.values(byType)

  const donutOptions = {
    chart: { type: 'donut', fontFamily: 'Inter, sans-serif', background: 'transparent' },
    labels: chartLabels,
    colors: ['#00a76f', '#58a6ff', '#f5a623', '#a78bfa', '#f87171'],
    legend: { position: 'bottom', fontSize: '12px', labels: { colors: '#94a3b8' } },
    plotOptions: { pie: { donut: { size: '68%', labels: { show: true, total: { show: true, label: 'Total', fontSize: '13px', fontWeight: 600, color: '#e2e8f0' } } } } },
    dataLabels: { enabled: false },
    stroke: { width: 0 },
    tooltip: { theme: 'dark' },
  }

  const barOptions = {
    chart: { type: 'bar', fontFamily: 'Inter, sans-serif', background: 'transparent', toolbar: { show: false } },
    plotOptions: { bar: { borderRadius: 6, horizontal: false, columnWidth: '50%' } },
    colors: ['#00a76f'],
    xaxis: { categories: chartLabels, labels: { style: { colors: '#94a3b8', fontSize: '12px' } } },
    yaxis: { labels: { style: { colors: '#94a3b8' } } },
    grid: { borderColor: 'rgba(255,255,255,0.06)' },
    dataLabels: { enabled: false },
    tooltip: { theme: 'dark' },
  }

  const tabs = [
    { key: 'overview',   label: 'Overview',   icon: 'ti-layout-dashboard' },
    { key: 'approvals',  label: 'Approvals',  icon: 'ti-user-check', badge: stats?.pending_users },
    { key: 'users',      label: 'Users',      icon: 'ti-users' },
    { key: 'documents',  label: 'Documents',  icon: 'ti-files' },
    { key: 'activity',   label: 'Activity',   icon: 'ti-history' },
    { key: 'system',     label: 'System',     icon: 'ti-settings' },
  ]

  const totalPages = Math.ceil(totalDocs / PAGE_SIZE)

  return (
    <div style={{ padding: '24px 28px', maxWidth: 1200 }}>

      {/* ── Header ── */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 28 }}>
        <div style={{ width: 40, height: 40, borderRadius: 10, background: 'linear-gradient(135deg, #f5a623, #e67e22)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
          <i className="ti ti-shield-check" style={{ fontSize: 20, color: '#fff' }} />
        </div>
        <div>
          <h4 style={{ margin: 0, color: '#e2e8f0', fontWeight: 700 }}>Admin Dashboard</h4>
          <div style={{ fontSize: 13, color: '#64748b' }}>Full platform control</div>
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
      <div style={{ display: 'flex', gap: 4, marginBottom: 24, borderBottom: '1px solid rgba(255,255,255,0.06)', flexWrap: 'wrap' }}>
        {tabs.map(tab => (
          <button key={tab.key} onClick={() => setActiveTab(tab.key)} style={{
            background: 'none', border: 'none', cursor: 'pointer',
            padding: '10px 16px', borderRadius: '8px 8px 0 0',
            display: 'flex', alignItems: 'center', gap: 6, fontSize: 14, position: 'relative',
            fontWeight: activeTab === tab.key ? 600 : 400,
            color: activeTab === tab.key ? '#00a76f' : '#94a3b8',
            borderBottom: activeTab === tab.key ? '2px solid #00a76f' : '2px solid transparent',
          }}>
            <i className={`ti ${tab.icon}`} />
            {tab.label}
            {tab.badge > 0 && (
              <span style={{ background: '#ef4444', color: '#fff', borderRadius: 20, fontSize: 10, fontWeight: 700, padding: '1px 6px' }}>{tab.badge}</span>
            )}
          </button>
        ))}
      </div>

      {/* ══════════════════════════════════════════════════════════════════════ */}
      {/* TAB: Overview */}
      {/* ══════════════════════════════════════════════════════════════════════ */}
      {activeTab === 'overview' && (
        <div>
          <div className="kpi-grid" style={{ marginBottom: 28 }}>
            <KPICard icon="ti-users"       label="Total Users"      value={stats?.total_users}      variant="primary" />
            <KPICard icon="ti-user-clock"  label="Pending Approval" value={stats?.pending_users}    variant="warning" badge={stats?.pending_users} />
            <KPICard icon="ti-files"       label="Total Documents"  value={stats?.total_documents}  variant="success" />
            <KPICard icon="ti-chart-bar"   label="Success Rate"     value={stats ? `${stats.success_rate}%` : '—'} variant="info" />
            <KPICard icon="ti-loader"      label="Processing"       value={stats?.processing_count} variant="secondary" />
            <KPICard icon="ti-star"        label="Avg Confidence"   value={stats ? `${(stats.avg_confidence * 100).toFixed(1)}%` : '—'} variant="primary" />
          </div>

          {chartLabels.length > 0 && (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 20 }}>
              <div className="card-box" style={{ padding: 24 }}>
                <h6 style={{ color: '#94a3b8', marginBottom: 16, fontWeight: 600, fontSize: 12, textTransform: 'uppercase', letterSpacing: 1 }}>Documents by Type</h6>
                <ReactApexChart type="donut" series={chartValues} options={donutOptions} height={260} />
              </div>
              <div className="card-box" style={{ padding: 24 }}>
                <h6 style={{ color: '#94a3b8', marginBottom: 16, fontWeight: 600, fontSize: 12, textTransform: 'uppercase', letterSpacing: 1 }}>Volume by Type</h6>
                <ReactApexChart type="bar" series={[{ name: 'Documents', data: chartValues }]} options={barOptions} height={260} />
              </div>
            </div>
          )}
        </div>
      )}

      {/* ══════════════════════════════════════════════════════════════════════ */}
      {/* TAB: Approvals */}
      {/* ══════════════════════════════════════════════════════════════════════ */}
      {activeTab === 'approvals' && (
        <div className="card-box" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '16px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <span style={{ fontWeight: 600, color: '#e2e8f0' }}>Pending Registrations</span>
            <span style={{ fontSize: 13, color: '#64748b' }}>{pending.length} waiting</span>
          </div>
          {loading ? (
            <div style={{ padding: 40, textAlign: 'center', color: '#64748b' }}>Loading…</div>
          ) : pending.length === 0 ? (
            <div style={{ padding: 48, textAlign: 'center' }}>
              <i className="ti ti-circle-check" style={{ fontSize: 40, color: '#00a76f', display: 'block', marginBottom: 12 }} />
              <div style={{ color: '#64748b', fontSize: 14 }}>No pending approvals</div>
            </div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ background: 'rgba(255,255,255,0.02)' }}>
                    {['Name', 'Email', 'Role', 'Registered', 'Actions'].map(h => (
                      <th key={h} style={{ padding: '12px 16px', textAlign: 'left', fontSize: 12, color: '#64748b', fontWeight: 600, textTransform: 'uppercase' }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {pending.map((u, i) => (
                    <tr key={u.email} style={{ borderTop: i > 0 ? '1px solid rgba(255,255,255,0.04)' : 'none' }}>
                      <td style={{ padding: '14px 16px', color: '#e2e8f0' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                          <div style={{ width: 34, height: 34, borderRadius: '50%', background: 'linear-gradient(135deg, #f5a623, #e67e22)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 14, fontWeight: 700, color: '#fff' }}>
                            {u.name?.charAt(0).toUpperCase()}
                          </div>
                          {u.name}
                        </div>
                      </td>
                      <td style={{ padding: '14px 16px', color: '#94a3b8', fontSize: 13 }}>{u.email}</td>
                      <td style={{ padding: '14px 16px' }}><RoleBadge role={u.role} /></td>
                      <td style={{ padding: '14px 16px', color: '#64748b', fontSize: 13 }}>{formatDate(u.created_at) || '—'}</td>
                      <td style={{ padding: '14px 16px' }}>
                        <div style={{ display: 'flex', gap: 8 }}>
                          <button className="btn btn-success btn-sm" style={{ padding: '5px 14px', fontSize: 12 }} onClick={() => handleApprove(u.email)}>
                            <i className="ti ti-check" /> Approve
                          </button>
                          <button className="btn btn-danger btn-sm" style={{ padding: '5px 14px', fontSize: 12 }}
                            onClick={() => setConfirm({ type: 'user', id: u.email, action: 'rejectUser', label: u.name })}>
                            <i className="ti ti-x" /> Reject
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

      {/* ══════════════════════════════════════════════════════════════════════ */}
      {/* TAB: Users */}
      {/* ══════════════════════════════════════════════════════════════════════ */}
      {activeTab === 'users' && (
        <div>
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 16 }}>
            <button className="btn btn-success btn-sm" style={{ padding: '8px 18px' }} onClick={() => setShowCreateUser(true)}>
              <i className="ti ti-user-plus" /> Create User
            </button>
          </div>
          <div className="card-box" style={{ padding: 0, overflow: 'hidden' }}>
            <div style={{ padding: '16px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)', display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ fontWeight: 600, color: '#e2e8f0' }}>All Users</span>
              <span style={{ fontSize: 13, color: '#64748b' }}>{users.length} total</span>
            </div>
            {loading ? (
              <div style={{ padding: 40, textAlign: 'center', color: '#64748b' }}>Loading…</div>
            ) : (
              <div style={{ overflowX: 'auto' }}>
                <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                  <thead>
                    <tr style={{ background: 'rgba(255,255,255,0.02)' }}>
                      {['User', 'Email', 'Role', 'Type', 'Docs', 'Created', 'Actions'].map(h => (
                        <th key={h} style={{ padding: '12px 16px', textAlign: 'left', fontSize: 12, color: '#64748b', fontWeight: 600, textTransform: 'uppercase' }}>{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {users.map((u, i) => (
                      <tr key={u.email} style={{ borderTop: i > 0 ? '1px solid rgba(255,255,255,0.04)' : 'none' }}>
                        <td style={{ padding: '12px 16px', color: '#e2e8f0' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
                            <div style={{ width: 32, height: 32, borderRadius: '50%', background: 'linear-gradient(135deg, #00a76f, #00875a)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 13, fontWeight: 700, color: '#fff', flexShrink: 0 }}>
                              {u.name?.charAt(0).toUpperCase()}
                            </div>
                            {u.name}
                          </div>
                        </td>
                        <td style={{ padding: '12px 16px', color: '#94a3b8', fontSize: 13 }}>{u.email}</td>
                        <td style={{ padding: '12px 16px' }}>
                          {roleEditing === u.email && u.source !== 'hardcoded' ? (
                            <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
                              <select value={roleValue} onChange={e => setRoleValue(e.target.value)}
                                style={{ background: '#1e293b', border: '1px solid rgba(255,255,255,0.12)', borderRadius: 6, color: '#e2e8f0', padding: '4px 8px', fontSize: 13 }}>
                                {ROLES.map(r => <option key={r} value={r}>{r}</option>)}
                              </select>
                              <button className="btn btn-success btn-sm" style={{ padding: '3px 10px', fontSize: 12 }} onClick={() => handleRoleSave(u.email)}>Save</button>
                              <button className="btn btn-secondary btn-sm" style={{ padding: '3px 8px', fontSize: 12 }} onClick={() => setRoleEditing(null)}>✕</button>
                            </div>
                          ) : (
                            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                              <RoleBadge role={u.role} />
                              {u.source !== 'hardcoded' && (
                                <button onClick={() => { setRoleEditing(u.email); setRoleValue(u.role) }}
                                  style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#64748b', padding: 0 }} title="Edit role">
                                  <i className="ti ti-edit" style={{ fontSize: 14 }} />
                                </button>
                              )}
                            </div>
                          )}
                        </td>
                        <td style={{ padding: '12px 16px' }}><SourceBadge source={u.source} /></td>
                        <td style={{ padding: '12px 16px', color: '#e2e8f0', fontWeight: 600 }}>{u.doc_count ?? 0}</td>
                        <td style={{ padding: '12px 16px', color: '#64748b', fontSize: 13 }}>{formatDate(u.created_at) || '—'}</td>
                        <td style={{ padding: '12px 16px' }}>
                          {u.source !== 'hardcoded' ? (
                            <button className="btn btn-danger btn-sm" style={{ padding: '4px 12px', fontSize: 12 }}
                              onClick={() => setConfirm({ type: 'user', id: u.email, action: 'deleteUser', label: u.name })}>
                              <i className="ti ti-trash" /> Delete
                            </button>
                          ) : (
                            <span style={{ fontSize: 12, color: '#475569' }}>—</span>
                          )}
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

      {/* ══════════════════════════════════════════════════════════════════════ */}
      {/* TAB: Documents */}
      {/* ══════════════════════════════════════════════════════════════════════ */}
      {activeTab === 'documents' && (
        <div>
          <div style={{ display: 'flex', gap: 12, marginBottom: 16, flexWrap: 'wrap' }}>
            <input type="text" placeholder="Search documents…" value={docSearch}
              onChange={e => { setDocSearch(e.target.value); setDocPage(0) }}
              onKeyDown={e => e.key === 'Enter' && loadDocs()}
              style={{ flex: 1, minWidth: 200, background: '#1e293b', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8, color: '#e2e8f0', padding: '8px 14px', fontSize: 14 }}
            />
            <select value={docStatus} onChange={e => { setDocStatus(e.target.value); setDocPage(0) }}
              style={{ background: '#1e293b', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8, color: '#e2e8f0', padding: '8px 14px', fontSize: 14 }}>
              <option value="">All statuses</option>
              <option value="pending">Pending</option>
              <option value="processing">Processing</option>
              <option value="completed">Completed</option>
              <option value="error">Error</option>
            </select>
            <button className="btn btn-primary btn-sm" onClick={loadDocs} style={{ padding: '8px 16px' }}>
              <i className="ti ti-search" /> Search
            </button>
          </div>

          <div className="card-box" style={{ padding: 0, overflow: 'hidden' }}>
            <div style={{ padding: '16px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)', display: 'flex', justifyContent: 'space-between' }}>
              <span style={{ fontWeight: 600, color: '#e2e8f0' }}>All Documents</span>
              <span style={{ fontSize: 13, color: '#64748b' }}>{totalDocs} total</span>
            </div>
            {loading ? (
              <div style={{ padding: 40, textAlign: 'center', color: '#64748b' }}>Loading…</div>
            ) : (
              <>
                <div style={{ overflowX: 'auto' }}>
                  <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                    <thead>
                      <tr style={{ background: 'rgba(255,255,255,0.02)' }}>
                        {['Document', 'Type', 'User', 'Status', 'Created', 'Actions'].map(h => (
                          <th key={h} style={{ padding: '12px 16px', textAlign: 'left', fontSize: 12, color: '#64748b', fontWeight: 600, textTransform: 'uppercase' }}>{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {docs.length === 0 ? (
                        <tr><td colSpan={6} style={{ padding: 32, textAlign: 'center', color: '#64748b' }}>No documents found</td></tr>
                      ) : docs.map((d, i) => (
                        <tr key={d.id} style={{ borderTop: i > 0 ? '1px solid rgba(255,255,255,0.04)' : 'none' }}>
                          <td style={{ padding: '12px 16px', color: '#e2e8f0', maxWidth: 200 }}>
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                              <i className="ti ti-file-text" style={{ color: '#58a6ff', flexShrink: 0 }} />
                              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{d.name}</span>
                            </div>
                          </td>
                          <td style={{ padding: '12px 16px', color: '#94a3b8', fontSize: 13 }}>{d.doc_subtype || d.document_type}</td>
                          <td style={{ padding: '12px 16px' }}>
                            <div style={{ fontSize: 12, color: '#94a3b8' }}>{d.user_email || '—'}</div>
                            {d.user_role && <RoleBadge role={d.user_role} />}
                          </td>
                          <td style={{ padding: '12px 16px' }}><StatusBadge status={d.status} /></td>
                          <td style={{ padding: '12px 16px', color: '#64748b', fontSize: 13 }}>{formatDate(d.created_at)}</td>
                          <td style={{ padding: '12px 16px' }}>
                            <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                              {d.status === 'completed' && (
                                <Link to={`/documents/${d.id}/results`} style={{ color: '#58a6ff', fontSize: 13, textDecoration: 'none' }} title="View results">
                                  <i className="ti ti-eye" />
                                </Link>
                              )}
                              <button className="btn btn-danger btn-sm" style={{ padding: '4px 10px', fontSize: 12 }}
                                onClick={() => setConfirm({ type: 'doc', id: d.id, action: 'deleteDoc', label: d.name })}>
                                <i className="ti ti-trash" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                {/* Pagination */}
                {totalPages > 1 && (
                  <div style={{ padding: '14px 20px', borderTop: '1px solid rgba(255,255,255,0.06)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span style={{ fontSize: 13, color: '#64748b' }}>
                      Page {docPage + 1} of {totalPages}
                    </span>
                    <div style={{ display: 'flex', gap: 8 }}>
                      <button className="btn btn-secondary btn-sm" disabled={docPage === 0} onClick={() => setDocPage(p => p - 1)} style={{ padding: '5px 14px', fontSize: 13 }}>
                        ← Prev
                      </button>
                      <button className="btn btn-secondary btn-sm" disabled={docPage >= totalPages - 1} onClick={() => setDocPage(p => p + 1)} style={{ padding: '5px 14px', fontSize: 13 }}>
                        Next →
                      </button>
                    </div>
                  </div>
                )}
              </>
            )}
          </div>
        </div>
      )}

      {/* ══════════════════════════════════════════════════════════════════════ */}
      {/* TAB: Activity */}
      {/* ══════════════════════════════════════════════════════════════════════ */}
      {activeTab === 'activity' && (
        <div className="card-box" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '16px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
            <span style={{ fontWeight: 600, color: '#e2e8f0' }}>Recent Activity</span>
          </div>
          {loading ? (
            <div style={{ padding: 40, textAlign: 'center', color: '#64748b' }}>Loading…</div>
          ) : (
            <div style={{ overflowX: 'auto' }}>
              <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead>
                  <tr style={{ background: 'rgba(255,255,255,0.02)' }}>
                    {['Document', 'Type', 'User', 'Status', 'Uploaded', 'Completed'].map(h => (
                      <th key={h} style={{ padding: '12px 16px', textAlign: 'left', fontSize: 12, color: '#64748b', fontWeight: 600, textTransform: 'uppercase' }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {activity.length === 0 ? (
                    <tr><td colSpan={6} style={{ padding: 32, textAlign: 'center', color: '#64748b' }}>No activity yet</td></tr>
                  ) : activity.map((a, i) => (
                    <tr key={a.id} style={{ borderTop: i > 0 ? '1px solid rgba(255,255,255,0.04)' : 'none' }}>
                      <td style={{ padding: '12px 16px', color: '#e2e8f0', maxWidth: 200 }}>
                        <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontSize: 13 }}>{a.name}</div>
                      </td>
                      <td style={{ padding: '12px 16px', color: '#94a3b8', fontSize: 13 }}>{a.doc_subtype || '—'}</td>
                      <td style={{ padding: '12px 16px' }}>
                        <div style={{ fontSize: 12, color: '#94a3b8' }}>{a.user_email || '—'}</div>
                        {a.user_role && <RoleBadge role={a.user_role} />}
                      </td>
                      <td style={{ padding: '12px 16px' }}><StatusBadge status={a.status} /></td>
                      <td style={{ padding: '12px 16px', color: '#64748b', fontSize: 12 }}>{formatDate(a.created_at)}</td>
                      <td style={{ padding: '12px 16px', color: '#64748b', fontSize: 12 }}>{formatDate(a.completed_at) || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* ══════════════════════════════════════════════════════════════════════ */}
      {/* TAB: System */}
      {/* ══════════════════════════════════════════════════════════════════════ */}
      {activeTab === 'system' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }}>

          {/* ── Email Settings ── */}
          <div className="card-box" style={{ padding: 24 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 20 }}>
              <div>
                <h6 style={{ color: '#e2e8f0', margin: 0, fontWeight: 700, fontSize: 15 }}>
                  <i className="ti ti-mail" style={{ marginRight: 8, color: '#58a6ff' }} />
                  Email Notifications
                </h6>
                <p style={{ color: '#64748b', fontSize: 13, margin: '4px 0 0' }}>Configure SMTP to send emails to admin and users.</p>
              </div>
              <span style={{
                padding: '4px 12px', borderRadius: 20, fontSize: 12, fontWeight: 600,
                background: emailCfg?.configured ? '#00a76f22' : '#f5a62322',
                color: emailCfg?.configured ? '#00a76f' : '#f5a623',
                border: `1px solid ${emailCfg?.configured ? '#00a76f44' : '#f5a62344'}`,
              }}>
                {emailCfg?.configured ? '● Configured' : '○ Not configured'}
              </span>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16, marginBottom: 16 }}>
              {[
                { label: 'Gmail / SMTP address', key: 'smtp_user', type: 'email', placeholder: 'yourname@gmail.com', full: true },
                { label: 'App Password', key: 'smtp_password', type: 'password', placeholder: 'Gmail App Password (16 chars)', full: true },
                { label: 'Admin Email (receives approvals)', key: 'admin_email', type: 'email', placeholder: 'admin@vermeg.com', full: true },
                { label: 'App URL (used in email links)', key: 'app_url', type: 'text', placeholder: 'http://localhost:3000', full: true },
                { label: 'SMTP Host', key: 'smtp_host', type: 'text', placeholder: 'smtp.gmail.com' },
                { label: 'SMTP Port', key: 'smtp_port', type: 'text', placeholder: '587' },
              ].map(f => (
                <div key={f.key} style={{ gridColumn: f.full ? 'span 2' : 'span 1' }}>
                  <label style={{ display: 'block', fontSize: 13, color: '#94a3b8', marginBottom: 6 }}>{f.label}</label>
                  <input
                    type={f.type} placeholder={f.placeholder}
                    value={emailForm[f.key]}
                    onChange={e => setEmailForm(fm => ({ ...fm, [f.key]: e.target.value }))}
                    style={{ width: '100%', background: '#0f172a', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8, color: '#e2e8f0', padding: '9px 14px', fontSize: 14, boxSizing: 'border-box' }}
                  />
                </div>
              ))}
            </div>

            <div style={{ background: 'rgba(88,166,255,0.06)', border: '1px solid rgba(88,166,255,0.15)', borderRadius: 8, padding: '10px 14px', marginBottom: 20, fontSize: 13, color: '#93c5fd' }}>
              <i className="ti ti-info-circle" style={{ marginRight: 6 }} />
              For Gmail: enable 2-Step Verification then generate an <strong>App Password</strong> at <em>myaccount.google.com/apppasswords</em>. Use that as the password above.
            </div>

            <div style={{ display: 'flex', gap: 10 }}>
              <button
                className="btn btn-success btn-sm"
                style={{ padding: '9px 20px' }}
                disabled={emailSaving}
                onClick={async () => {
                  setEmailSaving(true)
                  try {
                    await saveEmailSettings(emailForm)
                    showFlash('Email settings saved')
                    const cfg = await getEmailSettings()
                    setEmailCfg(cfg)
                  } catch (e) { showFlash(e?.response?.data?.detail || 'Save failed', true) }
                  finally { setEmailSaving(false) }
                }}
              >
                <i className="ti ti-device-floppy" /> {emailSaving ? 'Saving…' : 'Save Settings'}
              </button>
              <button
                className="btn btn-secondary btn-sm"
                style={{ padding: '9px 20px' }}
                onClick={async () => {
                  try {
                    const res = await testEmail()
                    showFlash(res.message)
                  } catch (e) { showFlash(e?.response?.data?.detail || 'Test failed', true) }
                }}
              >
                <i className="ti ti-send" /> Send Test Email
              </button>
            </div>
          </div>

          <div className="card-box" style={{ padding: 24 }}>
            <h6 style={{ color: '#94a3b8', marginBottom: 16, fontWeight: 600, fontSize: 12, textTransform: 'uppercase', letterSpacing: 1 }}>Built-in Accounts</h6>
            <p style={{ color: '#64748b', fontSize: 13, marginBottom: 16 }}>Always available — not stored in the database.</p>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr style={{ background: 'rgba(255,255,255,0.02)' }}>
                  {['Email', 'Role', 'Password'].map(h => (
                    <th key={h} style={{ padding: '10px 14px', textAlign: 'left', fontSize: 12, color: '#64748b', fontWeight: 600, textTransform: 'uppercase' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {[
                  { email: 'admin@vermeg.com',     role: 'admin',      pwd: 'admin2025' },
                  { email: 'mariem@vermeg.com',     role: 'banking',    pwd: 'vermeg2025' },
                  { email: 'insurance@vermeg.com',  role: 'insurance',  pwd: 'insurance2025' },
                  { email: 'compliance@vermeg.com', role: 'compliance', pwd: 'compliance2025' },
                ].map((acc, i) => (
                  <tr key={acc.email} style={{ borderTop: i > 0 ? '1px solid rgba(255,255,255,0.04)' : 'none' }}>
                    <td style={{ padding: '10px 14px', color: '#e2e8f0', fontSize: 13 }}>{acc.email}</td>
                    <td style={{ padding: '10px 14px' }}><RoleBadge role={acc.role} /></td>
                    <td style={{ padding: '10px 14px', color: '#64748b', fontSize: 13, fontFamily: 'monospace' }}>{acc.pwd}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="card-box" style={{ padding: 24 }}>
            <h6 style={{ color: '#94a3b8', marginBottom: 16, fontWeight: 600, fontSize: 12, textTransform: 'uppercase', letterSpacing: 1 }}>Role Permissions</h6>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 12 }}>
              {[
                { role: 'admin',      docs: 'All document types + admin panel' },
                { role: 'banking',    docs: 'ISDA, Loan Agreement, Credit Agreement' },
                { role: 'insurance',  docs: 'Insurance Policy, Invoice, Settlement' },
                { role: 'compliance', docs: 'Compliance Report, Risk Assessment, Audit' },
              ].map(item => (
                <div key={item.role} style={{ padding: 16, borderRadius: 10, background: 'rgba(255,255,255,0.03)', border: '1px solid rgba(255,255,255,0.07)' }}>
                  <RoleBadge role={item.role} />
                  <p style={{ margin: '10px 0 0', color: '#64748b', fontSize: 13, lineHeight: 1.5 }}>{item.docs}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ── Modals ── */}
      {confirm && (
        <ConfirmModal
          message={`${confirm.action === 'rejectUser' ? 'Reject' : 'Delete'} "${confirm.label}"? This cannot be undone.`}
          onConfirm={handleConfirmedAction}
          onCancel={() => setConfirm(null)}
        />
      )}
      {showCreateUser && (
        <CreateUserModal
          onClose={() => setShowCreateUser(false)}
          onCreated={user => { setUsers(u => [{ ...user, source: 'database', doc_count: 0 }, ...u]); showFlash(`User ${user.email} created`) }}
        />
      )}
    </div>
  )
}
