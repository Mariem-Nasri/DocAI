import { Link } from 'react-router-dom'
import { useTranslation } from '../hooks/useTranslation'
import { usePageTitle } from '../hooks/usePageTitle'

export default function NotFound() {
  const { t } = useTranslation()
  usePageTitle('404')

  return (
    <div className="page-enter" style={{
      display: 'flex', flexDirection: 'column',
      alignItems: 'center', justifyContent: 'center',
      minHeight: '70vh', textAlign: 'center', padding: '40px 20px',
    }}>
      <div style={{
        fontSize: 120, fontWeight: 900, lineHeight: 1,
        background: 'linear-gradient(135deg, var(--primary), #58a6ff)',
        WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent',
        marginBottom: 8,
      }}>
        404
      </div>
      <h2 style={{ fontSize: 26, fontWeight: 700, marginBottom: 10 }}>
        {t('pageNotFound')}
      </h2>
      <p style={{ color: 'var(--text-secondary)', marginBottom: 36, maxWidth: 420, lineHeight: 1.6 }}>
        {t('pageNotFoundDesc')}
      </p>
      <div className="d-flex gap-3">
        <button className="btn btn-outline-secondary" onClick={() => window.history.back()}>
          <i className="ti ti-arrow-left me-1" />{t('goBack')}
        </button>
        <Link to="/dashboard" className="btn btn-primary">
          <i className="ti ti-home me-1" />{t('goToDashboard')}
        </Link>
      </div>
    </div>
  )
}
