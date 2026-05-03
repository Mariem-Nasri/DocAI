/**
 * RulesTerms.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Dedicated page for browsing all agreement terms and rules extracted from a PDF.
 *
 * Flow:
 *   1. Dropdown lists all completed documents
 *   2. User selects one → full-document extraction runs (cached after first run)
 *   3. Two sections: Agreement Terms / Rules & Covenants
 *   4. Search + category filter
 */

import { useEffect, useState } from 'react'
import toast                   from 'react-hot-toast'
import PageHeader              from '../components/common/PageHeader'
import { getDocuments, getTermsRules } from '../services/documents'

// ── Category styles ───────────────────────────────────────────────────────────
const CATEGORY_STYLE = {
  covenant:            { bg: 'rgba(37,99,235,0.13)',  color: '#3b82f6', label: 'Covenant' },
  threshold:           { bg: 'rgba(124,58,237,0.13)', color: '#a78bfa', label: 'Threshold' },
  payment:             { bg: 'rgba(0,167,111,0.13)',  color: '#00a76f', label: 'Payment' },
  condition_precedent: { bg: 'rgba(234,179,8,0.13)',  color: '#ca8a04', label: 'Condition Precedent' },
  obligation:          { bg: 'rgba(239,68,68,0.13)',  color: '#ef4444', label: 'Obligation' },
  restriction:         { bg: 'rgba(249,115,22,0.13)', color: '#f97316', label: 'Restriction' },
  other:               { bg: 'rgba(255,255,255,0.06)', color: 'var(--text-secondary)', label: 'Other' },
}

function CategoryBadge({ category }) {
  const s = CATEGORY_STYLE[category] || CATEGORY_STYLE.other
  return (
    <span style={{ fontSize: 11, fontWeight: 600, padding: '2px 8px', borderRadius: 5, background: s.bg, color: s.color, whiteSpace: 'nowrap' }}>
      {s.label}
    </span>
  )
}

function PagePill({ page }) {
  if (!page) return null
  return (
    <span style={{ fontSize: 11, color: 'var(--text-secondary)', whiteSpace: 'nowrap' }}>
      <i className="ti ti-file-text me-1" />p.{page}
    </span>
  )
}

// ── Main page ─────────────────────────────────────────────────────────────────
export default function RulesTerms() {
  const [docs,         setDocs]         = useState([])
  const [selectedId,   setSelectedId]   = useState('')
  const [data,         setData]         = useState(null)   // {terms, rules, ...}
  const [loading,      setLoading]      = useState(false)
  const [search,       setSearch]       = useState('')
  const [activeSection, setActiveSection] = useState('terms') // 'terms' | 'rules'
  const [categoryFilter, setCategoryFilter] = useState('')

  // ── Load completed documents ──────────────────────────────────────────────
  useEffect(() => {
    getDocuments({ filter: 'completed', limit: 100 })
      .then(res => setDocs(res?.documents ?? res ?? []))
      .catch(() => toast.error('Could not load documents'))
  }, [])

  // ── Select document and run extraction ────────────────────────────────────
  async function handleSelect(docId) {
    setSelectedId(docId)
    setData(null)
    setSearch('')
    setCategoryFilter('')
    if (!docId) return

    setLoading(true)
    try {
      let res = await getTermsRules(docId)
      // Backend returns immediately with status="processing" — poll until done
      while (res.status === 'processing') {
        await new Promise(r => setTimeout(r, 4000))
        res = await getTermsRules(docId)
      }
      setData(res)
      if (res.errors?.length) {
        toast.error(`Extraction completed with warnings: ${res.errors[0]}`)
      }
    } catch (err) {
      toast.error(err?.response?.data?.detail || 'Extraction failed')
    } finally {
      setLoading(false)
    }
  }

  // ── Force re-extraction ───────────────────────────────────────────────────
  async function handleRefresh() {
    if (!selectedId) return
    setLoading(true)
    try {
      let res = await getTermsRules(selectedId, true)
      while (res.status === 'processing') {
        await new Promise(r => setTimeout(r, 4000))
        res = await getTermsRules(selectedId)
      }
      setData(res)
      toast.success('Re-extraction complete')
    } catch {
      toast.error('Re-extraction failed')
    } finally {
      setLoading(false)
    }
  }

  // ── Filtered data ─────────────────────────────────────────────────────────
  const q = search.toLowerCase()

  const terms = (data?.terms ?? []).filter(t =>
    (!q || t.term.toLowerCase().includes(q) || t.definition.toLowerCase().includes(q))
  )

  const rules = (data?.rules ?? []).filter(r =>
    (!categoryFilter || r.category === categoryFilter) &&
    (!q || r.rule_name.toLowerCase().includes(q) || r.condition.toLowerCase().includes(q) ||
      String(r.threshold ?? '').toLowerCase().includes(q))
  )

  const categories = [...new Set((data?.rules ?? []).map(r => r.category).filter(Boolean))]

  return (
    <div>
      <PageHeader
        title="Agreement Terms & Rules"
        subtitle="Browse all terms defined and rules enforced in a document"
      />

      {/* ── Document selector ── */}
      <div className="card mb-4">
        <div className="card-body">
          <div className="row g-3 align-items-end">
            <div className="col-md-5">
              <label style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 6, display: 'block' }}>
                <i className="ti ti-file-text me-1" />Select Document
              </label>
              <select
                className="form-select"
                value={selectedId}
                onChange={e => handleSelect(e.target.value)}
                style={{ fontSize: 13.5, height: 42, borderRadius: 8 }}
              >
                <option value="">— Choose a completed document —</option>
                {docs.map(d => (
                  <option key={d.id} value={d.id}>{d.name}</option>
                ))}
              </select>
              {docs.length === 0 && (
                <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 4 }}>
                  No completed documents found. Upload and analyze a PDF first.
                </div>
              )}
            </div>

            {selectedId && data && !loading && (
              <>
                <div className="col-md-5">
                  <div className="d-flex gap-3">
                    <div style={{ padding: '8px 16px', borderRadius: 8, background: 'rgba(0,167,111,0.1)', border: '1px solid rgba(0,167,111,0.2)', textAlign: 'center', minWidth: 80 }}>
                      <div style={{ fontSize: 22, fontWeight: 700, color: '#00a76f' }}>{data.total_terms}</div>
                      <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>Terms</div>
                    </div>
                    <div style={{ padding: '8px 16px', borderRadius: 8, background: 'rgba(37,99,235,0.1)', border: '1px solid rgba(37,99,235,0.2)', textAlign: 'center', minWidth: 80 }}>
                      <div style={{ fontSize: 22, fontWeight: 700, color: '#3b82f6' }}>{data.total_rules}</div>
                      <div style={{ fontSize: 11, color: 'var(--text-secondary)' }}>Rules</div>
                    </div>
                  </div>
                </div>
                <div className="col-md-2 d-flex align-items-end">
                  <button
                    className="btn btn-outline-secondary btn-sm w-100"
                    onClick={handleRefresh}
                    disabled={loading}
                    title="Force re-extraction"
                  >
                    <i className="ti ti-refresh me-1" />Re-extract
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      </div>

      {/* ── Loading ── */}
      {loading && (
        <div className="text-center py-5">
          <div className="spinner-border text-primary mb-3" />
          <p className="text-muted" style={{ fontSize: 13 }}>
            Scanning full document for terms and rules...<br />
            <span style={{ fontSize: 12 }}>This may take 30–90 seconds for long documents.</span>
          </p>
        </div>
      )}

      {/* ── Empty state ── */}
      {!selectedId && !loading && (
        <div className="text-center py-5" style={{ color: 'var(--text-secondary)' }}>
          <i className="ti ti-book-2" style={{ fontSize: 56, opacity: 0.2, display: 'block', marginBottom: 14 }} />
          <p style={{ fontSize: 15 }}>Select a document to extract its agreement terms and rules</p>
        </div>
      )}

      {/* ── Content ── */}
      {data && !loading && (
        <>
          {/* Search + section tabs + category filter */}
          <div className="d-flex align-items-center gap-3 mb-3 flex-wrap">
            <div className="search-bar-wrap" style={{ flex: 1, minWidth: 220 }}>
              <i className="ti ti-search" />
              <input
                type="text"
                className="form-control"
                placeholder="Search terms or rules..."
                value={search}
                onChange={e => setSearch(e.target.value)}
              />
            </div>

            <div className="btn-group">
              <button
                className={`btn btn-sm ${activeSection === 'terms' ? 'btn-primary' : 'btn-outline-secondary'}`}
                onClick={() => { setActiveSection('terms'); setCategoryFilter('') }}
              >
                <i className="ti ti-book me-1" />Agreement Terms
                <span className={`ms-1 badge ${activeSection === 'terms' ? 'bg-white text-primary' : 'bg-primary'}`} style={{ fontSize: 10 }}>
                  {terms.length}
                </span>
              </button>
              <button
                className={`btn btn-sm ${activeSection === 'rules' ? 'btn-primary' : 'btn-outline-secondary'}`}
                onClick={() => setActiveSection('rules')}
              >
                <i className="ti ti-gavel me-1" />Rules & Covenants
                <span className={`ms-1 badge ${activeSection === 'rules' ? 'bg-white text-primary' : 'bg-primary'}`} style={{ fontSize: 10 }}>
                  {rules.length}
                </span>
              </button>
            </div>

            {activeSection === 'rules' && categories.length > 0 && (
              <select
                className="form-select"
                style={{ width: 'auto', fontSize: 13, height: 36, borderRadius: 8 }}
                value={categoryFilter}
                onChange={e => setCategoryFilter(e.target.value)}
              >
                <option value="">All categories</option>
                {categories.map(c => (
                  <option key={c} value={c}>{CATEGORY_STYLE[c]?.label ?? c}</option>
                ))}
              </select>
            )}
          </div>

          {/* ── Terms section ── */}
          {activeSection === 'terms' && (
            <div className="card">
              <div className="card-header d-flex align-items-center gap-2">
                <i className="ti ti-book text-primary-app" />
                <span style={{ fontWeight: 600 }}>Agreement Terms — {data.name}</span>
                <span className="badge bg-primary ms-1" style={{ fontSize: 11 }}>{terms.length}</span>
              </div>
              <div className="card-body">
                {terms.length === 0 ? (
                  <div className="text-center py-5" style={{ color: 'var(--text-secondary)' }}>
                    <i className="ti ti-book" style={{ fontSize: 40, opacity: 0.25, display: 'block', marginBottom: 10 }} />
                    <p style={{ fontSize: 13 }}>{search ? 'No terms match your search.' : 'No defined terms found in this document.'}</p>
                  </div>
                ) : (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(420px, 1fr))', gap: 12 }}>
                    {terms.map((t, i) => (
                      <div key={i} style={{
                        padding: '14px 16px',
                        background: 'rgba(255,255,255,0.02)',
                        border: '1px solid var(--border-color)',
                        borderRadius: 10,
                      }}>
                        <div className="d-flex align-items-center justify-content-between mb-2 gap-2">
                          <span style={{ fontWeight: 700, fontSize: 14 }}>{t.term}</span>
                          <PagePill page={t.page} />
                        </div>
                        <p style={{
                          fontSize: 13, color: 'var(--text-secondary)',
                          margin: 0, lineHeight: 1.65,
                          borderLeft: '2px solid rgba(0,167,111,0.4)',
                          paddingLeft: 10,
                        }}>
                          {t.definition}
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}

          {/* ── Rules section ── */}
          {activeSection === 'rules' && (
            <div className="card">
              <div className="card-header d-flex align-items-center gap-2">
                <i className="ti ti-gavel text-primary-app" />
                <span style={{ fontWeight: 600 }}>Rules & Covenants — {data.name}</span>
                <span className="badge bg-primary ms-1" style={{ fontSize: 11 }}>{rules.length}</span>
              </div>
              <div className="card-body p-0">
                {rules.length === 0 ? (
                  <div className="text-center py-5" style={{ color: 'var(--text-secondary)' }}>
                    <i className="ti ti-gavel" style={{ fontSize: 40, opacity: 0.25, display: 'block', marginBottom: 10 }} />
                    <p style={{ fontSize: 13 }}>{search ? 'No rules match your search.' : 'No rules found in this document.'}</p>
                  </div>
                ) : (
                  rules.map((r, i) => (
                    <div key={i} style={{
                      padding: '16px 20px',
                      borderBottom: i < rules.length - 1 ? '1px solid var(--border-color)' : 'none',
                      display: 'flex', gap: 16,
                    }}>
                      {/* Category indicator */}
                      <div style={{
                        width: 4, borderRadius: 4, flexShrink: 0,
                        background: CATEGORY_STYLE[r.category]?.color ?? 'var(--border-color)',
                        alignSelf: 'stretch',
                      }} />

                      <div style={{ flex: 1 }}>
                        <div className="d-flex align-items-center gap-2 mb-2 flex-wrap">
                          <span style={{ fontWeight: 700, fontSize: 14 }}>{r.rule_name}</span>
                          <CategoryBadge category={r.category} />
                          <PagePill page={r.page} />
                        </div>

                        {r.threshold && (
                          <div style={{
                            display: 'inline-block', marginBottom: 8,
                            padding: '3px 10px', borderRadius: 6,
                            background: 'rgba(0,167,111,0.1)', color: '#00a76f',
                            fontWeight: 700, fontSize: 13, fontFamily: 'Courier New, monospace',
                          }}>
                            {r.threshold}
                          </div>
                        )}

                        <div style={{
                          fontSize: 13, color: 'var(--text-secondary)',
                          lineHeight: 1.7,
                          padding: '10px 14px',
                          background: 'rgba(255,255,255,0.02)',
                          border: '1px solid var(--border-color)',
                          borderLeft: `3px solid ${CATEGORY_STYLE[r.category]?.color ?? 'var(--primary)'}`,
                          borderRadius: '0 8px 8px 0',
                        }}>
                          {r.condition}
                        </div>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
