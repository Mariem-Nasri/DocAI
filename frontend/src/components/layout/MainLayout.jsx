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
  const location = useLocation()

  return (
    <div style={{ display: 'flex', minHeight: '100vh' }}>
      <Sidebar isOpen={sidebarOpen} onClose={() => setSidebarOpen(false)} />

      <div id="content" style={{ flex: 1 }}>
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
