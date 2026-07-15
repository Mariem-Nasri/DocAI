/**
 * Sidebar.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Vertical navigation sidebar adapted from the Dasher Bootstrap template.
 * Uses React Router's NavLink for active-state highlighting.
 */

import { NavLink, useNavigate } from 'react-router-dom'
import useAuthStore from '../../store/useAuthStore'
import { useTranslation } from '../../hooks/useTranslation'
import { logoutKeycloak } from '../../services/keycloak'

// ── Component ─────────────────────────────────────────────────────────────────
export default function Sidebar({ isOpen, onClose, collapsed, onToggleCollapse }) {
  const navigate   = useNavigate()
  const { t }      = useTranslation()
  const { user, logout } = useAuthStore()

  // Navigation items with translations
  const NAV_ITEMS = [
    {
      label: 'MAIN',
      items: [
        { to: '/dashboard',   icon: 'ti-layout-dashboard', text: t('dashboard') },
        { to: '/upload',      icon: 'ti-cloud-upload',     text: t('uploadDocument') },
        { to: '/documents',   icon: 'ti-files',            text: t('documents') },
        ...(user?.role !== 'insurance' ? [{ to: '/rules-terms', icon: 'ti-book-2', text: 'Rules & Terms' }] : []),
        { to: '/settings',    icon: 'ti-settings',          text: t('settings') },
      ],
    },
    ...(user?.role === 'admin' ? [{
      label: 'ADMIN',
      items: [
        { to: '/admin', icon: 'ti-shield-check', text: 'Admin Panel' },
      ],
    }] : []),
  ]

  function handleLogout() {
    logout()
    const hadKeycloakSession = !!localStorage.getItem('docai_kc_id_token')
    if (hadKeycloakSession) {
      logoutKeycloak()  // redirects browser to Keycloak logout, then back to /login
    } else {
      navigate('/login')
    }
  }

  return (
    <>
      {/* Mobile overlay — closes sidebar on click */}
      {isOpen && (
        <div
          className="d-lg-none"
          onClick={onClose}
          style={{
            position: 'fixed', inset: 0,
            background: 'rgba(0,0,0,0.45)',
            zIndex: 1049,
          }}
        />
      )}

      {/* Sidebar panel */}
      <div id="miniSidebar" className={[isOpen ? 'open' : '', collapsed ? 'collapsed' : ''].join(' ').trim()}>

        {/* ── Brand Logo ── */}
        <div className="brand-logo">
          <div className="logo-icon">
            <i className="ti ti-brain" />
          </div>
          {!collapsed && (
            <div>
              <span className="site-logo-text">DocAI</span>
              <div style={{ fontSize: 10, color: 'rgba(255,255,255,0.4)', marginTop: 1 }}>
                Platform
              </div>
            </div>
          )}
          <button
            className="sidebar-collapse-toggle d-none d-lg-flex"
            onClick={onToggleCollapse}
            aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
          >
            <i className={`ti ${collapsed ? 'ti-chevron-right' : 'ti-chevron-left'}`} />
          </button>
        </div>

        {/* ── Navigation ── */}
        <ul className="sidebar-nav">
          {NAV_ITEMS.map((section) => (
            <div key={section.label}>
              {/* Section label */}
              <div className="nav-section-label">{section.label}</div>

              {/* Nav links */}
              {section.items.map((item) => (
                <li key={item.to} className="nav-item">
                  <NavLink
                    to={item.to}
                    className={({ isActive }) =>
                      'nav-link' + (isActive ? ' active' : '')
                    }
                    onClick={() => onClose && onClose()}
                    title={collapsed ? item.text : undefined}
                  >
                    <span className="nav-icon">
                      <i className={`ti ${item.icon}`} />
                    </span>
                    <span>{item.text}</span>
                  </NavLink>
                </li>
              ))}
            </div>
          ))}

          {/* ── Separator ── */}
          <li style={{ margin: '12px 10px' }}>
            <hr style={{ borderColor: 'rgba(255,255,255,0.08)', margin: 0 }} />
          </li>

          {/* ── System items ── */}
          <li className="nav-item">
            <button className="nav-link" onClick={handleLogout} title={collapsed ? t('logout') : undefined}>
              <span className="nav-icon">
                <i className="ti ti-logout" />
              </span>
              <span>{t('logout')}</span>
            </button>
          </li>
        </ul>

        {/* ── User area (bottom) ── */}
        <div className="sidebar-user">
          <div className="user-avatar">
            {user?.name?.charAt(0).toUpperCase() || 'U'}
          </div>
          <div className="user-info">
            <div className="user-name">{user?.name || 'Utilisateur'}</div>
            <div className="user-role">{user?.role || 'Intern'}</div>
          </div>
        </div>
      </div>
    </>
  )
}
