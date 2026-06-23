/**
 * PipelineStats.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Pipeline execution statistics panel.
 * Displays confidence distribution (high/medium/low) and per-step timing.
 *
 * Props:
 *   stats: {
 *     total_keys,
 *     high_confidence, medium_confidence, low_confidence,
 *     total_llm_calls, keys_no_llm,
 *     ocr_seconds, document_map_seconds, total_seconds,
 *     keys: [{ keyName, seconds }]   — one entry per extracted field
 *   }
 */

// ── Mini stat card (local) ────────────────────────────────────────────────────
function StatMini({ label, value, color, icon }) {
  return (
    <div style={{
      flex: 1, minWidth: 110,
      padding: '12px 14px',
      background: 'rgba(255,255,255,0.04)',
      border: '1px solid var(--border-color)',
      borderRadius: 10,
      borderTop: `3px solid ${color}`,
    }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6 }}>
        <i className={`ti ${icon}`} style={{ fontSize: 16, color }} />
        <span style={{ fontSize: 11, color: 'var(--text-secondary)', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.5px' }}>
          {label}
        </span>
      </div>
      <div style={{ fontSize: 22, fontWeight: 700, color: 'var(--text-primary)' }}>{value ?? '—'}</div>
    </div>
  )
}

// ── Timing bar ────────────────────────────────────────────────────────────────
function TimingBar({ label, icon, color, seconds, maxSeconds }) {
  const pct = maxSeconds > 0 ? Math.round(((seconds || 0) / maxSeconds) * 100) : 0
  return (
    <div style={{ marginBottom: 10 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
        <span style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-primary)', display: 'flex', alignItems: 'center', gap: 6, minWidth: 0 }}>
          <i className={`ti ${icon}`} style={{ fontSize: 14, color, flexShrink: 0 }} />
          <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={label}>{label}</span>
        </span>
        <span style={{ fontSize: 12, color: 'var(--text-secondary)', flexShrink: 0, marginLeft: 8 }}>
          {seconds != null ? `${seconds.toFixed ? seconds.toFixed(2) : seconds}s` : '—'}
        </span>
      </div>
      <div style={{ height: 6, background: 'rgba(255,255,255,0.08)', borderRadius: 3, overflow: 'hidden' }}>
        <div style={{ height: '100%', width: `${pct}%`, background: color, borderRadius: 3, transition: 'width 0.5s ease' }} />
      </div>
    </div>
  )
}

// ── Main component ────────────────────────────────────────────────────────────
export default function PipelineStats({ stats }) {
  if (!stats) return null

  const {
    total_keys = 0,
    high_confidence   = 0,
    medium_confidence = 0,
    low_confidence    = 0,
    total_llm_calls   = 0,
    keys_no_llm       = 0,
    ocr_seconds           = null,
    document_map_seconds  = null,
    total_seconds         = null,
    keys: keyTimings  = [],
  } = stats

  // Confidence distribution percentages
  const highPct   = total_keys > 0 ? Math.round((high_confidence / total_keys) * 100)   : 0
  const medPct    = total_keys > 0 ? Math.round((medium_confidence / total_keys) * 100)  : 0
  const lowPct    = total_keys > 0 ? Math.round((low_confidence / total_keys) * 100)     : 0

  // ── Per-step timing: OCR + document map + one bar per extracted field ───────
  const TIMING_STEPS = [
    { label: 'OCR',           icon: 'ti-scan', color: '#2e86ab', seconds: ocr_seconds },
    { label: 'Document map',  icon: 'ti-map',  color: '#7c3aed', seconds: document_map_seconds },
    ...keyTimings.map(k => ({ label: k.keyName, icon: 'ti-key', color: '#1d6fa0', seconds: k.seconds })),
  ]
  const timingValues = TIMING_STEPS.map(s => s.seconds).filter(v => v != null)
  const maxSeconds = timingValues.length > 0 ? Math.max(...timingValues) : 1

  return (
    <div>
      {/* ── Top KPIs ── */}
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', marginBottom: 20 }}>
        <StatMini label="Total fields"         value={total_keys}       color="var(--primary)"   icon="ti-list" />
        <StatMini label="High confidence"    value={`${high_confidence} (${highPct}%)`}   color="var(--success)"  icon="ti-circle-check" />
        <StatMini label="Medium confidence"  value={`${medium_confidence} (${medPct}%)`}  color="var(--warning)"  icon="ti-alert-circle" />
        <StatMini label="Low confidence"     value={`${low_confidence} (${lowPct}%)`}     color="var(--danger)"   icon="ti-circle-x" />
        <StatMini label="LLM calls"          value={total_llm_calls}  color="#7c3aed"          icon="ti-brain" />
        <StatMini label="No LLM (fast)"      value={keys_no_llm}      color="#059669"           icon="ti-bolt" />
      </div>

      <div className="row g-4">
        {/* ── Confidence distribution bar ── */}
        <div className="col-md-5">
          <div className="card h-100">
            <div className="card-header d-flex align-items-center gap-2" style={{ fontSize: 13 }}>
              <i className="ti ti-chart-bar text-primary-app" />
              Confidence score distribution
            </div>
            <div className="card-body">
              {/* Stacked bar */}
              <div style={{ display: 'flex', height: 28, borderRadius: 8, overflow: 'hidden', marginBottom: 14 }}>
                {highPct > 0 && (
                  <div title={`High confidence: ${high_confidence} fields`} style={{ flex: highPct, background: 'var(--success)', transition: 'flex 0.5s' }} />
                )}
                {medPct > 0 && (
                  <div title={`Medium confidence: ${medium_confidence} fields`} style={{ flex: medPct, background: 'var(--warning)', transition: 'flex 0.5s' }} />
                )}
                {lowPct > 0 && (
                  <div title={`Low confidence: ${low_confidence} fields`} style={{ flex: lowPct, background: 'var(--danger)', transition: 'flex 0.5s' }} />
                )}
                {total_keys === 0 && (
                  <div style={{ flex: 1, background: 'rgba(255,255,255,0.08)' }} />
                )}
              </div>

              {/* Legend */}
              {[
                { label: 'High (≥ 80%)',    count: high_confidence,   pct: highPct,  color: 'var(--success)' },
                { label: 'Medium (50–79%)', count: medium_confidence, pct: medPct,   color: 'var(--warning)' },
                { label: 'Low (< 50%)',     count: low_confidence,    pct: lowPct,   color: 'var(--danger)'  },
              ].map(row => (
                <div key={row.label} style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <div style={{ width: 10, height: 10, borderRadius: '50%', background: row.color }} />
                    <span style={{ fontSize: 13 }}>{row.label}</span>
                  </div>
                  <span style={{ fontSize: 13, fontWeight: 600 }}>{row.count} <span style={{ color: 'var(--text-secondary)', fontWeight: 400 }}>({row.pct}%)</span></span>
                </div>
              ))}

              {/* LLM usage */}
              <hr style={{ borderColor: 'var(--border-color)', margin: '14px 0' }} />
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13 }}>
                <span style={{ color: 'var(--text-secondary)' }}>Total LLM calls</span>
                <span style={{ fontWeight: 600, color: '#7c3aed' }}>{total_llm_calls}</span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginTop: 6 }}>
                <span style={{ color: 'var(--text-secondary)' }}>Extraction without LLM (embedding only)</span>
                <span style={{ fontWeight: 600, color: 'var(--success)' }}>{keys_no_llm}</span>
              </div>
            </div>
          </div>
        </div>

        {/* ── Per-agent timing ── */}
        <div className="col-md-7">
          <div className="card h-100">
            <div className="card-header d-flex align-items-center justify-content-between gap-2" style={{ fontSize: 13 }}>
              <span className="d-flex align-items-center gap-2">
                <i className="ti ti-clock text-primary-app" />
                Execution time per step
              </span>
              {total_seconds != null && (
                <span style={{ fontSize: 12, color: 'var(--text-secondary)', fontWeight: 600 }}>
                  Total: {total_seconds.toFixed ? total_seconds.toFixed(1) : total_seconds}s
                </span>
              )}
            </div>
            <div className="card-body" style={{ maxHeight: 360, overflowY: 'auto' }}>
              {TIMING_STEPS.map((step, idx) => (
                <TimingBar
                  key={`${step.label}-${idx}`}
                  label={step.label}
                  icon={step.icon}
                  color={step.color}
                  seconds={step.seconds}
                  maxSeconds={maxSeconds}
                />
              ))}
              {timingValues.length === 0 && (
                <p style={{ color: 'var(--text-secondary)', fontSize: 13, textAlign: 'center', margin: 0 }}>
                  Timing data not available
                </p>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
