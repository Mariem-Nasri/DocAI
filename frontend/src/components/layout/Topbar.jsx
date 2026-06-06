/**
 * Topbar.jsx — Sticky top navigation bar with live notification bell.
 */

import { useLocation, Link, useNavigate }  from 'react-router-dom'
import { useEffect, useRef, useState }      from 'react'
import useLanguageStore                     from '../../store/useLanguageStore'
import useAuthStore                         from '../../store/useAuthStore'
import useThemeStore                        from '../../store/useThemeStore'
import { useTranslation }                   from '../../hooks/useTranslation'
import { getNotifications, markRead, markAllRead } from '../../services/notifications'

const ROUTE_LABELS = {
  '/dashboard':  ['Dashboard'],
  '/upload':     ['Dashboard', 'Upload Document'],
  '/documents':  ['Dashboard', 'Documents'],
  '/admin':      ['Dashboard', 'Admin Panel'],
  '/rules-terms':['Dashboard', 'Rules & Terms'],
}

function getBreadcrumb(pathname) {
  if (pathname.includes('/results')) return ['Dashboard', 'Documents', 'Results']
  return ROUTE_LABELS[pathname] || ['Dashboard']
}

const TYPE_ICON = {
  success:  { icon: 'ti-circle-check', color: '#00a76f' },
  error:    { icon: 'ti-alert-circle',  color: '#ef4444' },
  approval: { icon: 'ti-user-check',    color: '#f5a623' },
  info:     { icon: 'ti-bell',          color: '#58a6ff' },
}

function timeAgo(iso) {
  if (!iso) return ''
  const diff = Math.floor((Date.now() - new Date(iso).getTime()) / 1000)
  if (diff < 60)   return 'just now'
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`
  if (diff < 86400)return `${Math.floor(diff / 3600)}h ago`
  return `${Math.floor(diff / 86400)}d ago`
}

export default function Topbar({ onMenuToggle }) {
  const { pathname }                     = useLocation()
  const navigate                         = useNavigate()
  const { language, toggleLanguage }     = useLanguageStore()
  const { token }                        = useAuthStore()
  const { theme, toggleTheme }           = useThemeStore()
  const { t }                            = useTranslation()
  const crumbs                           = getBreadcrumb(pathname)
  const pageTitle                        = crumbs[crumbs.length - 1]

  const [notifs, setNotifs]     = useState([])
  const [unread, setUnread]     = useState(0)
  const [open, setOpen]         = useState(false)
  const dropdownRef             = useRef(null)

  // ── Poll every 30s ──────────────────────────────────────────────────────────
  async function fetchNotifs() {
    if (!token) return
    try {
      const data = await getNotifications()
      setNotifs(data.notifications || [])
      setUnread(data.unread || 0)
    } catch { /* ignore */ }
  }

  useEffect(() => {
    fetchNotifs()
    const id = setInterval(fetchNotifs, 30_000)
    return () => clearInterval(id)
  }, [token])

  // ── Close on outside click ──────────────────────────────────────────────────
  useEffect(() => {
    function handler(e) {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) setOpen(false)
    }
    document.addEventListener('mousedown', handler)
    return () => document.removeEventListener('mousedown', handler)
  }, [])

  async function handleMarkRead(id) {
    await markRead(id)
    setNotifs(n => n.map(x => x.id === id ? { ...x, read: true } : x))
    setUnread(u => Math.max(0, u - 1))
  }

  async function handleMarkAll() {
    await markAllRead()
    setNotifs(n => n.map(x => ({ ...x, read: true })))
    setUnread(0)
  }

  function handleNotifClick(notif) {
    if (!notif.read) handleMarkRead(notif.id)
    setOpen(false)
    if (notif.type === 'approval') navigate('/admin')
    else if (notif.type === 'success' || notif.type === 'error') navigate('/documents')
  }

  return (
    <div className="topbar">
      {/* ── Left: hamburger + breadcrumb ── */}
      <div className="topbar-left">
        <button className="btn-icon-topbar d-lg-none" onClick={onMenuToggle} aria-label="Toggle sidebar">
          <i className="ti ti-menu-2" />
        </button>
        <div>
          <h1 className="topbar-title">{pageTitle}</h1>
          <nav aria-label="breadcrumb">
            <ol className="breadcrumb mb-0" style={{ fontSize: 12 }}>
              {crumbs.map((crumb, idx) => {
                const isLast = idx === crumbs.length - 1
                return isLast ? (
                  <li key={crumb} className="breadcrumb-item active">{crumb}</li>
                ) : (
                  <li key={crumb} className="breadcrumb-item">
                    <Link to="/dashboard">{crumb}</Link>
                  </li>
                )
              })}
            </ol>
          </nav>
        </div>
      </div>

      {/* ── Right: actions ── */}
      <div className="topbar-right">
        <Link to="/upload" className="btn btn-primary btn-sm d-none d-md-flex align-items-center gap-1" title={t('uploadDocument')}>
          <i className="ti ti-plus" style={{ fontSize: 16 }} />
          {t('new')}
        </Link>

        <button
          className="btn-icon-topbar"
          onClick={toggleTheme}
          title={t('toggleTheme')}
          aria-label={t('toggleTheme')}
        >
          <i className={`ti ${theme === 'dark' ? 'ti-sun' : 'ti-moon'}`} />
        </button>

        <button className="btn-icon-topbar" onClick={toggleLanguage} title={t('changeLanguage')} aria-label={t('changeLanguage')}>
          <i className="ti ti-language" />
          <span style={{ fontSize: 11, fontWeight: 600, marginLeft: 4 }}>{language.toUpperCase()}</span>
        </button>

        {/* ── Notification Bell ── */}
        <div ref={dropdownRef} style={{ position: 'relative' }}>
          <button
            className="btn-icon-topbar"
            aria-label={t('openNotifications')}
            title={t('openNotifications')}
            onClick={() => setOpen(o => !o)}
            style={{ position: 'relative' }}
          >
            <i className="ti ti-bell" />
            {unread > 0 && (
              <span style={{
                position: 'absolute', top: 2, right: 2,
                background: '#ef4444', color: '#fff',
                borderRadius: '50%', fontSize: 10, fontWeight: 700,
                minWidth: 16, height: 16, lineHeight: '16px',
                textAlign: 'center', padding: '0 3px',
              }}>
                {unread > 9 ? '9+' : unread}
              </span>
            )}
          </button>

          {/* ── Dropdown ── */}
          {open && (
            <div style={{
              position: 'absolute', top: 'calc(100% + 8px)', right: 0,
              width: 360, maxHeight: 480,
              background: theme === 'light' ? '#ffffff' : '#1e293b',
              border: `1px solid ${theme === 'light' ? 'rgba(0,0,0,0.09)' : 'rgba(255,255,255,0.08)'}`,
              borderRadius: 12, boxShadow: '0 20px 60px rgba(0,0,0,0.2)',
              zIndex: 2000, display: 'flex', flexDirection: 'column', overflow: 'hidden',
            }}>
              {/* Header */}
              <div style={{ padding: '14px 18px', borderBottom: `1px solid ${theme === 'light' ? 'rgba(0,0,0,0.07)' : 'rgba(255,255,255,0.06)'}`, display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontWeight: 700, color: 'var(--text-primary)', fontSize: 14 }}>
                  {t('openNotifications')} {unread > 0 && <span style={{ background: '#ef4444', color: '#fff', borderRadius: 20, fontSize: 10, padding: '1px 6px', marginLeft: 6 }}>{unread}</span>}
                </span>
                {unread > 0 && (
                  <button onClick={handleMarkAll} style={{ background: 'none', border: 'none', cursor: 'pointer', color: '#00a76f', fontSize: 12, fontWeight: 600 }}>
                    {language === 'fr' ? 'Tout marquer lu' : 'Mark all read'}
                  </button>
                )}
              </div>

              {/* List */}
              <div style={{ overflowY: 'auto', flex: 1 }}>
                {notifs.length === 0 ? (
                  <div style={{ padding: 32, textAlign: 'center' }}>
                    <i className="ti ti-bell-off" style={{ fontSize: 32, color: 'var(--text-secondary)', display: 'block', marginBottom: 8, opacity: 0.4 }} />
                    <span style={{ color: 'var(--text-secondary)', fontSize: 13 }}>{language === 'fr' ? 'Aucune notification' : 'No notifications'}</span>
                  </div>
                ) : notifs.map(n => {
                  const { icon, color } = TYPE_ICON[n.type] || TYPE_ICON.info
                  const hoverBg = theme === 'light' ? 'rgba(0,0,0,0.04)' : 'rgba(255,255,255,0.04)'
                  return (
                    <div
                      key={n.id}
                      onClick={() => handleNotifClick(n)}
                      style={{
                        padding: '12px 18px', cursor: 'pointer', display: 'flex', gap: 12, alignItems: 'flex-start',
                        background: n.read ? 'transparent' : 'rgba(0,167,111,0.05)',
                        borderBottom: `1px solid ${theme === 'light' ? 'rgba(0,0,0,0.05)' : 'rgba(255,255,255,0.04)'}`,
                        transition: 'background 0.15s',
                      }}
                      onMouseEnter={e => e.currentTarget.style.background = hoverBg}
                      onMouseLeave={e => e.currentTarget.style.background = n.read ? 'transparent' : 'rgba(0,167,111,0.05)'}
                    >
                      <div style={{ width: 34, height: 34, borderRadius: '50%', background: color + '18', border: `1px solid ${color}33`, display: 'flex', alignItems: 'center', justifyContent: 'center', flexShrink: 0 }}>
                        <i className={`ti ${icon}`} style={{ color, fontSize: 16 }} />
                      </div>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 8 }}>
                          <span style={{ fontWeight: n.read ? 500 : 700, color: 'var(--text-primary)', fontSize: 13, lineHeight: 1.4 }}>{n.title}</span>
                          {!n.read && <span style={{ width: 7, height: 7, borderRadius: '50%', background: '#00a76f', flexShrink: 0, marginTop: 4 }} />}
                        </div>
                        <p style={{ margin: '3px 0 4px', color: 'var(--text-secondary)', fontSize: 12, lineHeight: 1.5, overflow: 'hidden', textOverflow: 'ellipsis', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>
                          {n.message}
                        </p>
                        <span style={{ color: 'var(--text-secondary)', fontSize: 11 }}>{timeAgo(n.created_at)}</span>
                      </div>
                    </div>
                  )
                })}
              </div>

              {/* Footer */}
              {notifs.length > 0 && (
                <div style={{ padding: '10px 18px', borderTop: `1px solid ${theme === 'light' ? 'rgba(0,0,0,0.07)' : 'rgba(255,255,255,0.06)'}`, textAlign: 'center' }}>
                  <button onClick={() => setOpen(false)} style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-secondary)', fontSize: 12 }}>
                    Close
                  </button>
                </div>
              )}
            </div>
          )}
        </div>

        <Link to="/settings" className="btn-icon-topbar" aria-label={t('openSettings')} title={t('openSettings')}>
          <i className="ti ti-settings" />
        </Link>
      </div>
    </div>
  )
}
