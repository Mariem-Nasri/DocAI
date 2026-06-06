import { Component } from 'react'
import { Link } from 'react-router-dom'
import { useTranslation } from '../../hooks/useTranslation'

function ErrorDisplay({ error }) {
  const { t } = useTranslation()
  return (
    <div className="error-boundary">
      <div className="error-card">
        <div className="error-header">
          <span className="error-icon">⚠️</span>
          <div>
            <h2>{t('errorUnexpected')}</h2>
            <p>{t('errorPageDesc')}</p>
          </div>
        </div>
        <div className="error-actions">
          <button className="btn btn-primary" onClick={() => window.location.reload()}>
            {t('reloadPage')}
          </button>
          <Link to="/dashboard" className="btn btn-outline-primary">
            {t('goToDashboard')}
          </Link>
        </div>
        <div className="error-details" aria-live="polite">
          <strong>{t('errorLabel')}:</strong> {String(error?.message || t('unknownError'))}
        </div>
      </div>
    </div>
  )
}

export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { hasError: false, error: null }
  }

  static getDerivedStateFromError(error) {
    return { hasError: true, error }
  }

  componentDidCatch(error, errorInfo) {
    console.error('ErrorBoundary caught an error:', error, errorInfo)
  }

  render() {
    if (!this.state.hasError) return this.props.children
    return <ErrorDisplay error={this.state.error} />
  }
}
