/**
 * ConfidenceBadge.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Displays an extraction confidence score as a coloured progress bar + %.
 *
 * Props:
 *   score: number        — 0 to 1  (e.g. 0.91 → 91%)
 *                        — OR 0 to 100
 *   value: any           — the extracted field value. When null/undefined,
 *                          the field was confirmed absent from the document —
 *                          shown as a neutral "Not found" badge instead of
 *                          being bucketed into the green/high confidence tier,
 *                          since a high score here means "confident it's
 *                          missing", not "reliable value".
 */

export default function ConfidenceBadge({ score, value }) {
  if (value === null || value === undefined || value === '') {
    return <span className="confidence-text not-found">Not found</span>
  }

  // Normalise: accept 0-1 or 0-100
  const pct    = score > 1 ? Math.round(score) : Math.round(score * 100)
  const level  = pct >= 80 ? 'high' : pct >= 50 ? 'medium' : 'low'

  return (
    <div className="confidence-bar-wrap">
      <div className="confidence-bar-track">
        <div
          className={`confidence-bar-fill ${level}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <span className={`confidence-text ${level}`}>{pct}%</span>
    </div>
  )
}
