/**
 * StatusBadge.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Pill badge for document processing status.
 *
 * Props:
 *   status: 'completed' | 'processing' | 'error' | 'pending'
 */

const STATUS_CONFIG = {
  completed:  { label: 'Completed',  variant: 'success',   icon: 'ti-check' },
  processing: { label: 'Processing', variant: 'warning',   icon: 'ti-loader-2', spin: true },
  error:      { label: 'Error',      variant: 'danger',    icon: 'ti-alert-circle' },
  pending:    { label: 'Pending',    variant: 'secondary', icon: 'ti-clock' },
}

export default function StatusBadge({ status }) {
  const cfg = STATUS_CONFIG[status] || STATUS_CONFIG.pending

  return (
    <span className={`status-badge ${cfg.variant}`}>
      {/* Spinning dot for processing, static dot for others */}
      {cfg.spin ? (
        <span className="status-dot spin" />
      ) : (
        <span className={`status-dot ${cfg.variant}`} />
      )}
      {cfg.label}
    </span>
  )
}
