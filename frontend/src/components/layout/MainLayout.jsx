/**
 * MainLayout.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Root layout for authenticated pages.
 * Structure mirrors the Dasher template: Sidebar + #content wrapper.
 * Uses React Router's <Outlet /> to render child page components.
 */

import { useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'
import Sidebar from './Sidebar'
import Topbar  from './Topbar'

export default function MainLayout() {
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem('docai_sidebar_collapsed') === '1')
  const location = useLocation()

  function toggleCollapsed() {
    setCollapsed((c) => {
      const next = !c
      localStorage.setItem('docai_sidebar_collapsed', next ? '1' : '0')
      return next
    })
  }

  return (
    <div style={{ display: 'flex', minHeight: '100vh' }}>
      <Sidebar
        isOpen={sidebarOpen}
        onClose={() => setSidebarOpen(false)}
        collapsed={collapsed}
        onToggleCollapse={toggleCollapsed}
      />

      <div id="content" className={collapsed ? 'sidebar-collapsed' : ''} style={{ flex: 1 }}>
        <Topbar onMenuToggle={() => setSidebarOpen(true)} />

        <div className="custom-container">
          <div key={location.pathname} className="page-enter">
            <Outlet />
          </div>
        </div>
      </div>
    </div>
  )
}
