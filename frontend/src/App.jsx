import { Suspense, lazy } from 'react'
import { Routes, Route, Navigate } from 'react-router-dom'
import MainLayout from './components/layout/MainLayout'
import ErrorBoundary from './components/common/ErrorBoundary'
import PageLoading from './components/common/PageLoading'
import useAuthStore from './store/useAuthStore'

const Login    = lazy(() => import('./pages/auth/Login'))
const NotFound = lazy(() => import('./pages/NotFound'))
const Signup = lazy(() => import('./pages/auth/Signup'))
const KeycloakCallback = lazy(() => import('./pages/auth/KeycloakCallback'))
const Dashboard = lazy(() => import('./pages/Dashboard'))
const Upload = lazy(() => import('./pages/Upload'))
const ExtractFields = lazy(() => import('./pages/ExtractFields'))
const Documents = lazy(() => import('./pages/Documents'))
const Results = lazy(() => import('./pages/Results'))
const RulesTerms = lazy(() => import('./pages/RulesTerms'))
const AdminDashboard = lazy(() => import('./pages/AdminDashboard'))
const Settings = lazy(() => import('./pages/Settings'))

// ── Protected Route wrapper ──────────────────────────────────────────────────
function ProtectedRoute({ children }) {
  const { token } = useAuthStore()
  if (!token) return <Navigate to="/login" replace />
  return children
}

// ── Admin-only Route wrapper ─────────────────────────────────────────────────
function AdminRoute({ children }) {
  const { token, user } = useAuthStore()
  if (!token) return <Navigate to="/login" replace />
  if (user?.role !== 'admin') return <Navigate to="/dashboard" replace />
  return children
}

// ── App Routes ───────────────────────────────────────────────────────────────
export default function App() {
  return (
    <ErrorBoundary>
      <Suspense fallback={<PageLoading message="Loading application..." />}>
        <Routes>
          {/* Public */}
          <Route path="/login" element={<Login />} />
          <Route path="/signup" element={<Signup />} />
          <Route path="/auth/callback" element={<KeycloakCallback />} />

          {/* Protected — wrapped inside MainLayout (sidebar + topbar) */}
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <MainLayout />
              </ProtectedRoute>
            }
          >
            <Route index element={<Navigate to="/dashboard" replace />} />
            <Route path="dashboard" element={<Dashboard />} />
            <Route path="upload" element={<Upload />} />
            <Route path="extract-fields" element={<ExtractFields />} />
            <Route path="documents" element={<Documents />} />
            <Route path="documents/:id/results" element={<Results />} />
            <Route path="rules-terms" element={<RulesTerms />} />
            <Route path="settings" element={<Settings />} />
            <Route
              path="admin"
              element={
                <AdminRoute>
                  <AdminDashboard />
                </AdminRoute>
              }
            />
          </Route>

          {/* Catch-all — 404 */}
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  )
}
