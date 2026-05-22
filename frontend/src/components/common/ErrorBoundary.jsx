import { Component } from 'react'
import { Link } from 'react-router-dom'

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
    if (!this.state.hasError) {
      return this.props.children
    }

    return (
      <div className="error-boundary">
        <div className="error-card">
          <div className="error-header">
            <span className="error-icon">⚠️</span>
            <div>
              <h2>Unexpected error</h2>
              <p>Something went wrong while loading this page. Please refresh or return to the dashboard.</p>
            </div>
          </div>
          <div className="error-actions">
            <button className="btn btn-primary" onClick={() => window.location.reload()}>
              Reload page
            </button>
            <Link to="/dashboard" className="btn btn-outline-primary">
              Go to Dashboard
            </Link>
          </div>
          <div className="error-details" aria-live="polite">
            <strong>Error:</strong> {String(this.state.error?.message || 'Unknown error')}
          </div>
        </div>
      </div>
    )
  }
}
