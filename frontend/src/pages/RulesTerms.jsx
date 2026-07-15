/**
 * RulesTerms.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Dedicated page for browsing all agreement terms and rules extracted from a PDF.
 *
 * Flow:
 *   1. Dropdown lists all completed documents
 *   2. User selects one → full-document extraction runs (cached after first run)
 *   3. Agreement Terms section
 *   4. Search filter
 */

import { useEffect, useState, useRef, useCallback } from 'react'
import toast                   from 'react-hot-toast'
import PageHeader              from '../components/common/PageHeader'
import { getDocuments, getTermsRules, cancelTermsRules } from '../services/documents'

const LS_KEY = 'rulesTerms_selectedId'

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
  const [docs,          setDocs]          = useState([])
  const [selectedId,    setSelectedId]    = useState(() => localStorage.getItem(LS_KEY) || '')
  const [data,          setData]          = useState(null)
  const [loading,       setLoading]       = useState(false)
  const [search,        setSearch]        = useState('')
  const cancelRef   = useRef(false)
  const [stopping, setStopping] = useState(false)

  const [activeTab,     setActiveTab]     = useState('terms')

  // ── Load completed documents ──────────────────────────────────────────────
  useEffect(() => {
    getDocuments({ filter: 'completed', limit: 100 })
      .then(res => setDocs(res?.documents ?? res ?? []))
      .catch(() => toast.error('Could not load documents'))
  }, [])

  // ── Core polling logic — shared by handleSelect and mount restore ─────────
  const pollUntilDone = useCallback(async (docId, forceRefresh = false) => {
    cancelRef.current = false
    setStopping(false)
    setLoading(true)
    setData(null)
    try {
      let res = await getTermsRules(docId, forceRefresh)
      while (res.status === 'processing' && !cancelRef.current) {
        await new Promise(r => setTimeout(r, 4000))
        if (cancelRef.current) break
        res = await getTermsRules(docId)
      }
      if (!cancelRef.current) {
        if (res.status === 'cancelled') {
          toast('Extraction stopped.', { icon: '⏹' })
          setData(null)
        } else {
          setData(res)
          if (res.errors?.length) {
            toast.error(`Extraction completed with warnings: ${res.errors[0]}`)
          }
        }
      }
    } catch (err) {
      if (!cancelRef.current) {
        toast.error(err?.response?.data?.detail || 'Extraction failed')
      }
    } finally {
      if (!cancelRef.current) { setLoading(false); setStopping(false) }
    }
  }, [])

  // ── On mount: restore last selected doc and resume polling if needed ──────
  useEffect(() => {
    const saved = localStorage.getItem(LS_KEY)
    if (saved) {
      setSelectedId(saved)
      pollUntilDone(saved)
    }
    return () => { cancelRef.current = true }
  }, [pollUntilDone])

  // ── Select document ───────────────────────────────────────────────────────
  function handleSelect(docId) {
    cancelRef.current = true          // stop any in-flight poll
    setSelectedId(docId)
    setSearch('')
    if (!docId) {
      localStorage.removeItem(LS_KEY)
      setData(null)
      setLoading(false)
      return
    }
    localStorage.setItem(LS_KEY, docId)
    // give the cancel flag a tick to settle before starting a new poll
    setTimeout(() => pollUntilDone(docId), 0)
  }

  // ── Force re-extraction ───────────────────────────────────────────────────
  async function handleRefresh() {
    if (!selectedId) return
    await pollUntilDone(selectedId, true)
    toast.success('Re-extraction complete')
  }

  // ── Stop in-progress extraction ───────────────────────────────────────────
  async function handleStop() {
    if (!selectedId || stopping) return
    setStopping(true)
    try {
      await cancelTermsRules(selectedId)
      // polling loop will see "cancelled" on next poll and exit cleanly
    } catch (err) {
      toast.error(err?.response?.data?.detail || 'Could not stop extraction')
      setStopping(false)
    }
  }

  // ── Filtered data ─────────────────────────────────────────────────────────
  const q = search.toLowerCase()

  const terms = (data?.terms ?? []).filter(t =>
    (!q || t.term.toLowerCase().includes(q) || t.definition.toLowerCase().includes(q))
  )

  const rules = (data?.rules ?? []).filter(r =>
    (!q || r.rule_name.toLowerCase().includes(q) || r.condition.toLowerCase().includes(q) || (r.category && r.category.toLowerCase().includes(q)))
  )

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
                    <div style={{ padding: '8px 16px', borderRadius: 8, background: 'rgba(124,58,237,0.1)', border: '1px solid rgba(124,58,237,0.2)', textAlign: 'center', minWidth: 80 }}>
                      <div style={{ fontSize: 22, fontWeight: 700, color: '#7c3aed' }}>{data.total_rules ?? 0}</div>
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
        <div className="card py-5 text-center">
          <div className={`spinner-border mx-auto mb-3 ${stopping ? 'text-danger' : 'text-primary'}`} />
          <p className="text-muted" style={{ fontSize: 13 }}>
            {stopping ? 'Stopping extraction…' : 'Scanning full document for terms and rules…'}
          </p>
          <p style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
            {stopping
              ? 'Waiting for the current LLM call to finish before stopping.'
              : 'This may take 30–90 seconds. You can navigate away — extraction continues in the background.'}
          </p>
          {selectedId && (
            <div style={{ marginTop: 8 }}>
              <span style={{ fontSize: 11, background: 'rgba(0,167,111,0.1)', color: 'var(--primary)', padding: '3px 10px', borderRadius: 20, fontWeight: 600 }}>
                <i className="ti ti-loader-2 me-1" />
                {docs.find(d => d.id === selectedId)?.name || selectedId.slice(0, 8) + '…'}
              </span>
            </div>
          )}
          {!stopping && (
            <div style={{ marginTop: 20 }}>
              <button
                className="btn btn-sm btn-outline-danger"
                onClick={handleStop}
                style={{ borderRadius: 8, fontSize: 12 }}
              >
                <i className="ti ti-player-stop me-1" />Stop extraction
              </button>
            </div>
          )}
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
          {/* Search & Tabs */}
          <div className="d-flex align-items-center justify-content-between gap-3 mb-3 flex-wrap">
            {/* Tabs Selector */}
            <div className="d-flex gap-2">
              <button
                className={`btn btn-sm ${activeTab === 'terms' ? 'btn-primary' : 'btn-outline-secondary'}`}
                onClick={() => setActiveTab('terms')}
                style={{ borderRadius: 8, padding: '8px 16px', fontWeight: 600, fontSize: 13 }}
              >
                <i className="ti ti-book me-1" />
                Terms ({terms.length})
              </button>
              <button
                className={`btn btn-sm ${activeTab === 'rules' ? 'btn-primary' : 'btn-outline-secondary'}`}
                onClick={() => setActiveTab('rules')}
                style={{ borderRadius: 8, padding: '8px 16px', fontWeight: 600, fontSize: 13 }}
              >
                <i className="ti ti-scale me-1" />
                Rules ({rules.length})
              </button>
            </div>

            <div className="search-bar-wrap" style={{ flex: 1, maxWidth: 300, minWidth: 200 }}>
              <i className="ti ti-search" />
              <input
                type="text"
                className="form-control"
                placeholder={activeTab === 'terms' ? "Search terms..." : "Search rules..."}
                value={search}
                onChange={e => setSearch(e.target.value)}
              />
            </div>
          </div>

          {/* ── Terms tab ── */}
          {activeTab === 'terms' && (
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

          {/* ── Rules tab ── */}
          {activeTab === 'rules' && (
            <div className="card">
              <div className="card-header d-flex align-items-center gap-2">
                <i className="ti ti-scale text-primary-app" style={{ color: '#7c3aed' }} />
                <span style={{ fontWeight: 600 }}>Agreement Rules — {data.name}</span>
                <span className="badge bg-primary ms-1" style={{ fontSize: 11, background: '#7c3aed' }}>{rules.length}</span>
              </div>
              <div className="card-body">
                {rules.length === 0 ? (
                  <div className="text-center py-5" style={{ color: 'var(--text-secondary)' }}>
                    <i className="ti ti-scale" style={{ fontSize: 40, opacity: 0.25, display: 'block', marginBottom: 10 }} />
                    <p style={{ fontSize: 13 }}>{search ? 'No rules match your search.' : 'No financial rules or covenants found in this document.'}</p>
                  </div>
                ) : (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(420px, 1fr))', gap: 12 }}>
                    {rules.map((r, i) => (
                      <div key={i} style={{
                        padding: '14px 16px',
                        background: 'rgba(255,255,255,0.02)',
                        border: '1px solid var(--border-color)',
                        borderRadius: 10,
                      }}>
                        <div className="d-flex align-items-center justify-content-between mb-2 gap-2">
                          <span style={{ fontWeight: 700, fontSize: 14 }}>{r.rule_name}</span>
                          <div className="d-flex align-items-center gap-2">
                            {r.category && (
                              <span style={{
                                fontSize: 10,
                                fontWeight: 600,
                                textTransform: 'uppercase',
                                padding: '2px 6px',
                                borderRadius: 4,
                                background: 'rgba(124,58,237,0.15)',
                                color: '#a78bfa'
                              }}>
                                {r.category}
                              </span>
                            )}
                            <PagePill page={r.page} />
                          </div>
                        </div>
                        <p style={{
                          fontSize: 13, color: 'var(--text-secondary)',
                          margin: '0 0 8px 0', lineHeight: 1.65,
                          borderLeft: '2px solid rgba(124,58,237,0.4)',
                          paddingLeft: 10,
                        }}>
                          {r.condition}
                        </p>
                        {r.threshold && (
                          <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginTop: 6, display: 'flex', alignItems: 'center', gap: 4 }}>
                            <span style={{ fontWeight: 600, color: 'var(--text-primary)' }}>Threshold:</span>
                            <span style={{ background: 'rgba(255,255,255,0.05)', padding: '1px 6px', borderRadius: 4, border: '1px solid var(--border-color)', fontSize: 11.5 }}>
                              {r.threshold}
                            </span>
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
