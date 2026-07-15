/**
 * Results.jsx
 * Split layout: PDF viewer (left) + extraction results (right)
 * Features:
 *   - PDF display via iframe for side-by-side comparison
 *   - Inline editable values (click pencil to edit)
 *   - Table fields rendered as editable grids
 *   - Save button to persist manual edits
 */

import { useEffect, useState, useCallback } from 'react'
import { useParams, Link }                  from 'react-router-dom'
import toast                                from 'react-hot-toast'
import ConfidenceBadge                      from '../components/common/ConfidenceBadge'
import StatusBadge                          from '../components/common/StatusBadge'
import FormatBadge                          from '../components/common/FormatBadge'
import PipelineStats                        from '../components/results/PipelineStats'
import ReprocessModal                       from '../components/results/ReprocessModal'
import DocViewer                            from '../components/results/DocViewer'
import api from '../services/api'
import {
  getDocumentResults,
  getDocumentStatus,
  exportResults,
  updateResults,
} from '../services/documents'
import usePolling  from '../hooks/usePolling'
import { formatDate } from '../utils/formatters'
import { useTranslation } from '../hooks/useTranslation'
import { usePageTitle }   from '../hooks/usePageTitle'

const PIPELINE_STEPS = [
  { key: 'ocr',       label: 'OCR',        icon: 'ti-scan' },
  { key: 'indexing',  label: 'Indexation', icon: 'ti-database' },
  { key: 'agent1',    label: 'Router',     icon: 'ti-route' },
  { key: 'agent2',    label: 'Table Extraction', icon: 'ti-table' },
  { key: 'agent3',    label: 'Validator',  icon: 'ti-shield-check' },
  { key: 'agent4',    label: 'Definitions',icon: 'ti-book' },
  { key: 'completed', label: 'Completed',  icon: 'ti-check' },
]

export default function Results() {
  const { t }           = useTranslation()
  const { id }          = useParams()
  const [data,          setData]          = useState(null)
  usePageTitle(data?.name ? `${t('results')} — ${data.name}` : t('results'))
  const [loading,       setLoading]       = useState(true)
  const [activeTab,     setActiveTab]     = useState('results')
  const [search,        setSearch]        = useState('')
  const [confFilter,    setConfFilter]    = useState('')
  const [showPdf,       setShowPdf]       = useState(false)
  const [editedFields,  setEditedFields]  = useState({})   // { idx: value }
  const [editingIdx,    setEditingIdx]    = useState(null)  // which row is in edit mode
  const [saving,        setSaving]        = useState(false)
  const [dirty,         setDirty]         = useState(false)
  const [exporting,     setExporting]     = useState(false)
  const [pdfBlobUrl,    setPdfBlobUrl]    = useState(null)
  const [pdfLoadError,  setPdfLoadError]  = useState(null)
  const [activeHighlight, setActiveHighlight] = useState(null) // { page, bbox, value }
  const [showReprocess, setShowReprocess] = useState(false)

  const CONFIDENCE_FILTERS = [
    { value: '',       label: t('allConfidenceLevels') },
    { value: 'high',   label: t('highConfidence') },
    { value: 'medium', label: t('mediumConfidence') },
    { value: 'low',    label: t('lowConfidence') },
  ]

  // ── Fetch results ────────────────────────────────────────────────────────
  async function fetchData() {
    try {
      const res = await getDocumentResults(id)
      setData(res)
      return res
    } catch {
      return null
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchData() }, [id])

  const [docMimeType, setDocMimeType] = useState('application/pdf')

  // Build the authenticated PDF URL for PDF.js to use directly.
  // PDF.js will make range requests against this URL, so large PDFs like the
  // 20-page loan agreement load page-by-page instead of stalling the browser
  // while the full multi-MB file is downloaded as a blob.
  const API_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api'

  useEffect(() => {
    if (!showPdf || pdfBlobUrl) return
    setPdfLoadError(null)

    const token = localStorage.getItem('docai_token')

    // HEAD request first to detect MIME type without downloading the full body.
    // Fallback: assume application/pdf if HEAD fails (some proxies block HEAD).
    const pdfApiUrl = `${API_BASE}/documents/${id}/pdf`
    fetch(pdfApiUrl, {
      method: 'HEAD',
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then(res => {
        if (!res.ok) {
          setDocMimeType('application/pdf')
          return
        }
        const mime = res.headers.get('content-type') || 'application/pdf'
        setDocMimeType(mime)
      })
      .catch(() => setDocMimeType('application/pdf'))

    // Pass the direct URL (with token embedded as a header hint) to DocViewer.
    // DocViewer/PDF.js will call getDocument({ url, httpHeaders }) which
    // enables native byte-range fetching — no more full-file download wait.
    setPdfBlobUrl(pdfApiUrl + (token ? `?_t=${encodeURIComponent(token)}` : ''))
  }, [id, showPdf]) // eslint-disable-line react-hooks/exhaustive-deps

  // Reset PDF state when the document changes.
  useEffect(() => {
    setPdfBlobUrl(null)
    setPdfLoadError(null)
  }, [id])

  // While processing: poll the lightweight /status endpoint (no OCR text).
  // Only fetch full results once when status flips to completed.
  usePolling(async () => {
    if (data?.status === 'completed' || data?.status === 'error') return
    try {
      const status = await getDocumentStatus(id)
      if (status.status === 'completed' || status.status === 'error') {
        await fetchData()
        if (status.status === 'completed') toast.success('Extraction complete!')
      } else {
        setData(prev => prev ? { ...prev, ...status } : prev)
      }
    } catch { /* ignore */ }
  }, data?.status !== 'completed' && data?.status !== 'error' ? 4000 : null)

  // ── Edit helpers ─────────────────────────────────────────────────────────
  function startEdit(idx) {
    setEditingIdx(idx)
    if (!(idx in editedFields)) {
      setEditedFields(p => ({ ...p, [idx]: data.fields[idx]?.value ?? '' }))
    }
  }

  function cancelEdit() { setEditingIdx(null) }

  function commitEdit(idx, val) {
    setEditedFields(p => ({ ...p, [idx]: val }))
    setEditingIdx(null)
    setDirty(true)
  }

  function updateTableCell(fieldIdx, rowIdx, colKey, val) {
    const fields  = mergedFields()
    const field   = fields[fieldIdx]
    const newRows = field.rows.map((r, ri) =>
      ri === rowIdx ? { ...r, [colKey]: val } : r
    )
    setEditedFields(p => ({
      ...p,
      [`table_${fieldIdx}`]: newRows,
    }))
    setDirty(true)
  }

  // ── Merge edits with original data ───────────────────────────────────────
  const mergedFields = useCallback(() => {
    if (!data?.fields) return []
    return data.fields.map((f, idx) => {
      const edited = editedFields[idx]
      const tableEdited = editedFields[`table_${idx}`]
      return {
        ...f,
        value: edited !== undefined ? edited : f.value,
        rows:  tableEdited !== undefined ? tableEdited : f.rows,
      }
    })
  }, [data, editedFields])

  // ── Save edits ───────────────────────────────────────────────────────────
  async function handleSave() {
    setSaving(true)
    try {
      await updateResults(id, mergedFields())
      toast.success('Changes saved')
      setDirty(false)
    } catch {
      toast.error('Failed to save changes')
    } finally {
      setSaving(false)
    }
  }

  // ── Export ────────────────────────────────────────────────────────────────
  async function handleExport(format) {
    setExporting(true)
    try {
      const blob = await exportResults(id, format)
      const url  = URL.createObjectURL(blob)
      const a    = document.createElement('a')
      a.href     = url
      a.download = `${data?.name?.replace('.pdf','') || 'results'}.${format}`
      a.click()
      URL.revokeObjectURL(url)
    } catch {
      const content = format === 'json'
        ? JSON.stringify(mergedFields(), null, 2)
        : ['keyName,value,score,page,format']
            .concat(mergedFields().map(f =>
              `"${f.keyName}","${f.value ?? ''}",${f.score ?? ''},${f.page ?? ''},${f.expected_format ?? ''}`
            )).join('\n')
      const blob = new Blob([content], { type: format === 'json' ? 'application/json' : 'text/csv' })
      const url  = URL.createObjectURL(blob)
      const a    = document.createElement('a'); a.href = url
      a.download = `extraction.${format}`; a.click()
      URL.revokeObjectURL(url)
    } finally {
      setExporting(false)
    }
  }

  if (loading) return (
    <div className="text-center py-5">
      <div className="spinner-border text-primary" />
      <p className="mt-2 text-muted small">{t('loadingResults')}</p>
    </div>
  )

  const fields   = mergedFields()
  const stepIdx  = PIPELINE_STEPS.findIndex(s => s.key === (data?.pipeline_step || 'completed'))

  const filtered = fields.filter(f => {
    const pct = f.score > 1 ? f.score : (f.score ?? 0) * 100
    if (search && !f.keyName.toLowerCase().includes(search.toLowerCase()) &&
        !String(f.value ?? '').toLowerCase().includes(search.toLowerCase())) return false
    if (confFilter === 'high'   && pct < 80)  return false
    if (confFilter === 'medium' && (pct < 50 || pct >= 80)) return false
    if (confFilter === 'low'    && pct >= 50) return false
    return true
  })

  return (
    <div style={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}>

      {/* ── Header ── */}
      <div className="d-flex align-items-start justify-content-between mb-3 flex-wrap gap-2">
        <div>
          <div className="d-flex align-items-center gap-2 mb-1">
            <Link to="/documents" className="btn btn-sm p-1" style={{ color: 'var(--text-secondary)', background: 'none', border: 'none' }}>
              <i className="ti ti-arrow-left" style={{ fontSize: 18 }} />
            </Link>
            <h2 style={{ fontSize: 20, fontWeight: 700, margin: 0 }}>
              {data?.name}
              <span className="doc-id-cell ms-2" style={{ fontSize: 13 }}>#{id?.slice(0,8)}</span>
            </h2>
          </div>
          <div className="d-flex align-items-center gap-2 flex-wrap">
            <StatusBadge status={data?.status} />
            <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>{formatDate(data?.created_at)}</span>
            {data?.avg_confidence != null && (
              <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                Avg score&nbsp;
                <strong style={{ color: data.avg_confidence >= 0.8 ? 'var(--success)' : 'var(--warning)' }}>
                  {Math.round(data.avg_confidence * 100)}%
                </strong>
              </span>
            )}
            {data?.ocr_cost > 0 && (
              <span style={{
                fontSize: 12, color: 'var(--text-secondary)',
                display: 'inline-flex', alignItems: 'center', gap: 4,
              }}>
                <i className="ti ti-receipt-2" style={{ fontSize: 13 }} />
                OCR&nbsp;
                <strong style={{ color: 'var(--primary)' }}>
                  ${data.ocr_cost.toFixed(4)}
                </strong>
                <span style={{ opacity: 0.6 }}>({(data.ocr_tokens ?? 0).toLocaleString()} tok)</span>
              </span>
            )}
          </div>
        </div>

        <div className="d-flex gap-2 flex-wrap align-items-center">
          {/* Document viewer toggle */}
          <button
            className={`btn btn-sm ${showPdf ? 'btn-primary' : 'btn-outline-secondary'}`}
            onClick={() => setShowPdf(p => !p)}
            title={showPdf ? 'Hide document viewer' : 'Show document viewer'}
          >
            <i className={`ti ${showPdf ? 'ti-layout-sidebar-left-collapse' : 'ti-layout-sidebar-left-expand'} me-1`} />
            {showPdf ? 'Hide viewer' : 'Show viewer'}
          </button>
          {activeHighlight && (
            <button
              className="btn btn-sm btn-outline-warning"
              onClick={() => setActiveHighlight(null)}
              title="Clear highlight"
            >
              <i className="ti ti-highlight-off me-1" />Clear
            </button>
          )}

          {/* Save */}
          {dirty && (
            <button className="btn btn-success btn-sm" onClick={handleSave} disabled={saving}>
              {saving ? <span className="spinner-border spinner-border-sm me-1" /> : <i className="ti ti-device-floppy me-1" />}
              {t('saveChanges')}
            </button>
          )}

          <button className="btn btn-outline-primary btn-sm" onClick={() => handleExport('json')} disabled={exporting || data?.status !== 'completed'}>
            <i className="ti ti-file-type-json me-1" />JSON
          </button>
          <button className="btn btn-outline-secondary btn-sm" onClick={() => handleExport('csv')} disabled={exporting || data?.status !== 'completed'}>
            <i className="ti ti-file-type-csv me-1" />CSV
          </button>

          {/* Reprocess with different keys */}
          <button
            className="btn btn-outline-primary btn-sm"
            onClick={() => setShowReprocess(true)}
            disabled={data?.status !== 'completed'}
            title="Re-run extraction with a different key set"
          >
            <i className="ti ti-refresh me-1" />Reprocess
          </button>
        </div>
      </div>

      {showReprocess && (
        <ReprocessModal
          docId={id}
          currentSubtype={data?.doc_subtype}
          onClose={() => setShowReprocess(false)}
          onLaunched={() => fetchData()}
        />
      )}

      {/* ── Pipeline Stepper ── */}
      <div className="card mb-3">
        <div className="card-body py-3 px-4">
          <div className="pipeline-stepper">
            {PIPELINE_STEPS.map((step, idx) => {
              const isDone  = data?.status === 'completed' || idx < stepIdx
              const isActive= idx === stepIdx && data?.status !== 'completed'
              const isError = data?.status === 'error' && idx === stepIdx
              return (
                <div key={step.key} className={`step-item ${isDone ? 'completed' : ''} ${isActive ? 'active' : ''}`}>
                  <div className={`step-circle ${isError ? 'error' : isDone ? 'completed' : isActive ? 'active' : ''}`}>
                    {isError  ? <i className="ti ti-x" style={{ fontSize: 13 }} /> :
                     isDone   ? <i className="ti ti-check" style={{ fontSize: 13 }} /> :
                     isActive ? <span className="spinner-border spinner-border-sm" style={{ width: 14, height: 14 }} /> :
                     <i className={`ti ${step.icon}`} style={{ fontSize: 13 }} />}
                  </div>
                  <span className="step-label">{step.label}</span>
                </div>
              )
            })}
          </div>
        </div>
      </div>

      {/* ── Error ── */}
      {data?.status === 'error' && (
        <div className="alert alert-danger d-flex gap-2 mb-3">
          <i className="ti ti-alert-circle mt-1" />
          <div>
            <strong>{t('processingError')}</strong>
            <div style={{ fontSize: 13 }}>{data?.error_msg || t('retryExtraction')}</div>
          </div>
        </div>
      )}

      {/* ── Split layout ── */}
      <div style={{ display: 'flex', gap: 16, flex: 1, minHeight: 0, alignItems: 'flex-start' }}>

        {/* ── PDF Viewer ── */}
        {showPdf && (
          <div style={{
            width: 420, minWidth: 320, flexShrink: 0,
            border: '1px solid var(--border-color)', borderRadius: 10,
            overflow: 'hidden', background: '#1a1a2e',
            height: 'calc(100vh - 280px)', position: 'sticky', top: 80,
          }}>
            {/* Viewer header */}
            <div style={{
              padding: '10px 14px', borderBottom: '1px solid var(--border-color)',
              display: 'flex', alignItems: 'center', gap: 8,
              fontSize: 13, fontWeight: 600, flexShrink: 0,
            }}>
              <i className={`ti ${docMimeType.startsWith('image/') ? 'ti-photo' : 'ti-file-type-pdf text-danger'}`} />
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{data?.name}</span>
              {pdfBlobUrl && (
                <a
                  href={pdfBlobUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="btn btn-sm btn-outline-secondary ms-auto"
                  style={{ fontSize: 11, padding: '2px 8px', flexShrink: 0 }}
                >
                  <i className="ti ti-external-link me-1" />{t('open')}
                </a>
              )}
            </div>

            {/* Document viewer */}
            {pdfBlobUrl ? (
              <DocViewer
                blobUrl={pdfBlobUrl}
                mimeType={docMimeType}
                highlight={activeHighlight}
                height="calc(100% - 44px)"
              />
            ) : pdfLoadError ? (
              <div className="d-flex align-items-center justify-content-center h-100 text-center px-3" style={{ color: '#f87171', fontSize: 13 }}>
                <div>
                  <i className="ti ti-alert-triangle d-block mb-2" style={{ fontSize: 24 }} />
                  {pdfLoadError}
                </div>
              </div>
            ) : (
              <div className="d-flex align-items-center justify-content-center h-100" style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
                <div className="spinner-border spinner-border-sm me-2" />{t('loadingPdf')}
              </div>
            )}
          </div>
        )}

        {/* ── Right panel ── */}
        <div style={{ flex: 1, minWidth: 0 }}>

          {/* Tabs */}
          <ul className="nav nav-tabs mb-3" style={{ borderBottom: '2px solid var(--border-color)' }}>
            {[
              { key: 'results', label: t('results'),    icon: 'ti-table-export' },
              { key: 'json',    label: t('rawJSON'),   icon: 'ti-braces' },
              { key: 'stats',   label: t('tabStats'),  icon: 'ti-chart-bar' },
              { key: 'ocr',     label: t('tabOCRText'),icon: 'ti-scan' },
            ].map(tab => (
              <li key={tab.key} className="nav-item">
                <button
                  className={`nav-link ${activeTab === tab.key ? 'active' : ''}`}
                  onClick={() => setActiveTab(tab.key)}
                  style={{
                    border: 'none',
                    borderBottom: activeTab === tab.key ? '2px solid var(--primary)' : '2px solid transparent',
                    color: activeTab === tab.key ? 'var(--primary)' : 'var(--text-secondary)',
                    fontWeight: activeTab === tab.key ? 600 : 400,
                    background: 'none', padding: '8px 14px', marginBottom: -2, fontSize: 13,
                  }}
                >
                  <i className={`ti ${tab.icon} me-1`} />{tab.label}
                  {tab.key === 'results' && (
                    <span className="ms-2 badge bg-primary" style={{ fontSize: 11 }}>
                      {filtered.length}/{fields.length}
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>

          {/* ══ TAB: Results ══ */}
          {activeTab === 'results' && (
            <div>
              {/* Filters */}
              <div className="card mb-3">
                <div className="card-body py-2 px-3">
                  <div className="row g-2 align-items-center">
                    <div className="col-md-6">
                      <div className="search-bar-wrap">
                        <i className="ti ti-search" />
                        <input
                          type="text" className="form-control"
                          value={search} onChange={e => setSearch(e.target.value)}
                          placeholder={t('searchField')}
                        />
                      </div>
                    </div>
                    <div className="col-md-4">
                      <select className="form-select" style={{ fontSize: 13, height: 38, borderRadius: 8 }}
                        value={confFilter} onChange={e => setConfFilter(e.target.value)}>
                        {CONFIDENCE_FILTERS.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                      </select>
                    </div>
                    <div className="col-md-2">
                      {(search || confFilter) && (
                        <button className="btn btn-outline-secondary btn-sm w-100"
                          onClick={() => { setSearch(''); setConfFilter('') }}>
                          <i className="ti ti-x me-1" />{t('reset')}
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              </div>

              {/* Fields */}
              {data?.status !== 'completed' && data?.status !== 'error' ? (
                <div className="card text-center py-5">
                  <div className="spinner-border text-primary mx-auto" />
                  <p className="mt-2 text-muted small">{t('pipelineRunning')}</p>
                </div>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {filtered.map((field, idx) => {
                    const isTable   = Array.isArray(field.rows) && field.rows.length > 0
                    const realIdx   = fields.indexOf(field)
                    const isEditing = editingIdx === realIdx
                    return (
                      <FieldCard
                        key={realIdx}
                        field={field}
                        realIdx={realIdx}
                        isTable={isTable}
                        isEditing={isEditing}
                        isHighlighted={activeHighlight?._idx === realIdx}
                        onStartEdit={() => startEdit(realIdx)}
                        onCancelEdit={cancelEdit}
                        onCommitEdit={val => commitEdit(realIdx, val)}
                        onCellEdit={(rowIdx, colKey, val) => updateTableCell(realIdx, rowIdx, colKey, val)}
                        editedValue={editedFields[realIdx]}
                        onLocate={() => {
                          if (!showPdf) setShowPdf(true)
                          const hl = field.highlight
                          // Use highlight's page first (most accurate), then field.page
                          const page = hl?.page || Number(field.page) || 1
                          // Use a short prefix for text search — long values match poorly
                          const rawValue = isTable
                            ? (field.table_title || (field.headers && field.headers[0]) || '')
                            : String(field.value ?? '')
                          const searchValue = rawValue.slice(0, 60)
                          if (hl) {
                            setActiveHighlight({ ...hl, page, value: searchValue, _idx: realIdx })
                          } else {
                            setActiveHighlight({ page, value: searchValue, _idx: realIdx })
                          }
                        }}
                      />
                    )
                  })}
                  {filtered.length === 0 && (
                    <div className="card text-center py-4" style={{ color: 'var(--text-secondary)' }}>
                      {t('noFieldsMatch')}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* ══ TAB: JSON ══ */}
          {activeTab === 'json' && (() => {
            const highlight = (json) => {
              return json
                .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
                .replace(
                  /("(\\u[a-zA-Z0-9]{4}|\\[^u]|[^\\"])*"(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d*)?(?:[eE][+\-]?\d+)?)/g,
                  (match) => {
                    if (/^"/.test(match)) {
                      if (/:$/.test(match)) return `<span style="color:#1a56db;font-weight:600">${match}</span>`
                      return `<span style="color:#166534">${match}</span>`
                    }
                    if (/true|false/.test(match)) return `<span style="color:#9333ea;font-weight:600">${match}</span>`
                    if (/null/.test(match))       return `<span style="color:#9ca3af;font-style:italic">${match}</span>`
                    return `<span style="color:#b45309;font-weight:600">${match}</span>`
                  }
                )
            }
            const raw = JSON.stringify(mergedFields(), null, 2)
            return (
              <div className="card">
                <div className="card-header d-flex align-items-center gap-2" style={{ fontSize: 13 }}>
                  <i className="ti ti-braces text-primary-app" />{t('rawJSON')}
                  <div className="ms-auto d-flex align-items-center gap-3">
                    <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                      <span style={{ display:'inline-block', width:10, height:10, borderRadius:2, background:'#1a56db', marginRight:4 }} />keys
                      <span style={{ display:'inline-block', width:10, height:10, borderRadius:2, background:'#166534', margin:'0 4px 0 10px' }} />strings
                      <span style={{ display:'inline-block', width:10, height:10, borderRadius:2, background:'#b45309', margin:'0 4px 0 10px' }} />numbers
                      <span style={{ display:'inline-block', width:10, height:10, borderRadius:2, background:'#9333ea', margin:'0 4px 0 10px' }} />bool
                    </span>
                    <button className="btn btn-outline-secondary btn-sm" style={{ fontSize: 12 }}
                      onClick={() => {
                        const blob = new Blob([raw], { type: 'application/json' })
                        const url  = URL.createObjectURL(blob)
                        const a    = document.createElement('a')
                        a.href = url; a.download = `${data?.name?.replace('.pdf','') ?? 'results'}.json`; a.click()
                        URL.revokeObjectURL(url)
                      }}>
                      <i className="ti ti-download me-1" />{t('download')}
                    </button>
                  </div>
                </div>
                <div className="card-body p-0">
                  <pre
                    style={{
                      margin: 0,
                      padding: '20px 28px',
                      background: '#f8fafc',
                      color: '#111827',
                      fontSize: 13.5,
                      lineHeight: 1.7,
                      fontFamily: "'JetBrains Mono','Fira Code','Cascadia Code',Consolas,'Courier New',monospace",
                      fontVariantLigatures: 'none',
                      overflowX: 'auto',
                      maxHeight: 640,
                      overflowY: 'auto',
                      borderRadius: '0 0 10px 10px',
                      tabSize: 2,
                    }}
                    dangerouslySetInnerHTML={{ __html: highlight(raw) }}
                  />
                </div>
              </div>
            )
          })()}

          {/* ══ TAB: Stats ══ */}
          {activeTab === 'stats' && <PipelineStats stats={data?.pipeline_stats} />}

          {/* ══ TAB: OCR ══ */}
          {activeTab === 'ocr' && (
            <div className="card">
              <div className="card-header d-flex align-items-center gap-2">
                <i className="ti ti-scan text-primary-app" />{t('tabOCRText')}
                <span style={{ marginLeft: 'auto', fontSize: 11, color: 'var(--text-secondary)' }}>{t('readOnly')}</span>
              </div>
              <div className="card-body">
                {data?.ocr_text
                  ? <div className="ocr-viewer">{data.ocr_text}</div>
                  : <div className="empty-state py-4"><i className="ti ti-scan" style={{ fontSize: 40 }} /><p>{t('notAvailable')}</p></div>
                }
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}


// ── Field Card ────────────────────────────────────────────────────────────────
function FieldCard({ field, realIdx, isTable, isEditing, isHighlighted, onStartEdit, onCancelEdit, onCommitEdit, onCellEdit, editedValue, onLocate }) {
  const [localVal, setLocalVal] = useState(editedValue ?? field.value ?? '')

  useEffect(() => {
    setLocalVal(editedValue !== undefined ? editedValue : field.value ?? '')
  }, [field.value, editedValue, isEditing])

  const score = field.score > 1 ? field.score / 100 : (field.score ?? 0)
  const scoreColor = score >= 0.8 ? '#00a76f' : score >= 0.5 ? '#f59e0b' : '#ef4444'

  return (
    <div
      className="card"
      style={{
        borderLeft: `3px solid ${isHighlighted ? '#f59e0b' : scoreColor}`,
        boxShadow: isHighlighted ? '0 0 0 2px rgba(245,158,11,0.3)' : undefined,
        transition: 'box-shadow 0.2s',
      }}
    >
      <div className="card-body py-3 px-4">

        {/* ── Header row ── */}
        <div className="d-flex align-items-center justify-content-between mb-2 flex-wrap gap-2">
          <div className="d-flex align-items-center gap-2 flex-wrap">
            <span style={{ fontWeight: 700, fontSize: 14 }}>{field.keyName}</span>
            <FormatBadge format={field.expected_format} formatValid={field.format_valid} />
            {field.page && (
              <span style={{ fontSize: 11, color: 'var(--text-secondary)' }}>
                <i className="ti ti-file-text me-1" />p.{field.page}
              </span>
            )}
          </div>
          <div className="d-flex align-items-center gap-2">
            <ConfidenceBadge score={field.score ?? 0} value={isTable ? (field.rows?.length ? field.rows : null) : field.value} />
            {/* Locate in document — show for text fields (value present) and table fields */}
            {onLocate && (field.value != null || isTable) && (
              <button
                className={`btn btn-sm ${isHighlighted ? 'btn-warning' : 'btn-outline-secondary'}`}
                style={{ padding: '2px 8px', fontSize: 12 }}
                onClick={onLocate}
                title={isHighlighted ? 'Highlighted in viewer' : 'Locate in document'}
              >
                <i className={`ti ${isHighlighted ? 'ti-map-pin-filled' : 'ti-map-pin'}`} />
              </button>
            )}
            {!isTable && !isEditing && (
              <button
                className="btn btn-sm btn-outline-secondary"
                style={{ padding: '2px 8px', fontSize: 12 }}
                onClick={onStartEdit}
                title="Edit value"
              >
                <i className="ti ti-pencil" />
              </button>
            )}
          </div>
        </div>

        {/* ── Value / edit ── */}
        {isTable ? (
          <TableField field={field} onCellEdit={onCellEdit} />
        ) : field.found_in === 'table' && field.value ? (
          <TableTextFallback value={field.value} />
        ) : isEditing ? (
          <div className="d-flex gap-2 align-items-center mt-1">
            <input
              className="form-control form-control-sm"
              style={{ fontFamily: 'Courier New, monospace', fontSize: 13 }}
              value={localVal}
              autoFocus
              onChange={e => setLocalVal(e.target.value)}
              onKeyDown={e => {
                if (e.key === 'Enter') onCommitEdit(localVal)
                if (e.key === 'Escape') onCancelEdit()
              }}
            />
            <button className="btn btn-success btn-sm px-3" onClick={() => onCommitEdit(localVal)}>
              <i className="ti ti-check" />
            </button>
            <button className="btn btn-outline-secondary btn-sm px-3" onClick={onCancelEdit}>
              <i className="ti ti-x" />
            </button>
          </div>
        ) : (
          <>
            <div
              style={{
                fontSize: 13,
                color: field.value != null ? 'var(--text-primary)' : '#6b7280',
                fontStyle: field.value != null ? 'normal' : 'italic',
                padding: '6px 10px',
                background: 'rgba(255,255,255,0.03)',
                borderRadius: 6,
                cursor: 'pointer',
                border: '1px dashed transparent',
                transition: 'border-color 0.15s',
              }}
              title="Click pencil to edit"
            >
              {field.value != null ? String(field.value) : 'Not found'}
            </div>
            {field.source_table_title && (
              <SourceTableRef
                title={field.source_table_title}
                headers={field.source_table_headers}
                rows={field.source_table_rows}
              />
            )}
          </>
        )}

        {/* ── Reason ── */}
        {field.reason
          && field.reason !== 'Value not found in document text.'
          && field.reason !== 'Table extracted directly — validator skipped'
          && (
          <div style={{ fontSize: 11.5, color: 'var(--text-secondary)', marginTop: 6, fontStyle: 'italic' }}>
            <i className="ti ti-info-circle me-1" />{field.reason}
          </div>
        )}
      </div>
    </div>
  )
}


// ── Table text fallback — renders semicolon/newline-separated table text as a grid
function TableTextFallback({ value }) {
  const raw = String(value)
  // Split on semicolons or newlines to get individual entries
  const entries = raw.split(/[;\n]+/).map(s => s.trim()).filter(Boolean)

  // Try to detect "label - value" pattern (e.g. "Beginning April 15 - 3.56%")
  const parsed = entries.map(entry => {
    const m = entry.match(/^(.+?)\s*[-–—:]\s*([0-9][^\s]*)(.*)$/)
    return m ? { label: m[1].trim(), value: (m[2] + m[3]).trim() } : { label: entry, value: '' }
  })

  const hasValues = parsed.some(r => r.value)

  if (!hasValues) {
    return (
      <div style={{ fontSize: 13, padding: '6px 10px', background: 'rgba(255,255,255,0.03)', borderRadius: 6 }}>
        {raw}
      </div>
    )
  }

  return (
    <div style={{ overflowX: 'auto', marginTop: 8 }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12.5, background: 'rgba(255,255,255,0.02)', borderRadius: 8, overflow: 'hidden' }}>
        <thead>
          <tr style={{ background: 'rgba(0,167,111,0.1)' }}>
            <th style={{ padding: '8px 12px', textAlign: 'left', fontWeight: 700, fontSize: 12, color: 'var(--primary)', borderBottom: '2px solid rgba(0,167,111,0.3)' }}>Period</th>
            <th style={{ padding: '8px 12px', textAlign: 'left', fontWeight: 700, fontSize: 12, color: 'var(--primary)', borderBottom: '2px solid rgba(0,167,111,0.3)' }}>Value</th>
          </tr>
        </thead>
        <tbody>
          {parsed.map((row, i) => (
            <tr key={i} style={{ borderBottom: '1px solid var(--border-color)' }}>
              <td style={{ padding: '6px 12px', fontSize: 12 }}>{row.label}</td>
              <td style={{ padding: '6px 12px', fontSize: 12, fontWeight: 600 }}>{row.value || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 4 }}>
        {parsed.length} entries — extracted from table (text mode)
      </div>
    </div>
  )
}


// ── Table Field ───────────────────────────────────────────────────────────────
function TableField({ field, onCellEdit }) {
  const rows    = field.rows    || []
  const headers = field.headers || (rows.length > 0 ? Object.keys(rows[0]) : [])

  if (rows.length === 0) {
    return <span style={{ color: '#6b7280', fontStyle: 'italic', fontSize: 13 }}>No table data</span>
  }

  return (
    <div style={{ overflowX: 'auto', marginTop: 8 }}>
      {field.table_title && (
        <div style={{ fontSize: 12.5, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 6 }}>
          {field.table_title}
        </div>
      )}
      <table style={{
        width: '100%', borderCollapse: 'collapse',
        fontSize: 12.5, background: 'rgba(255,255,255,0.02)',
        borderRadius: 8, overflow: 'hidden',
      }}>
        <thead>
          <tr style={{ background: 'rgba(0,167,111,0.1)' }}>
            {headers.map(h => (
              <th key={h} style={{
                padding: '8px 12px', textAlign: 'left',
                fontWeight: 700, fontSize: 12,
                color: 'var(--primary)',
                borderBottom: '2px solid rgba(0,167,111,0.3)',
                whiteSpace: 'nowrap',
              }}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIdx) => (
            <tr key={rowIdx} style={{ borderBottom: '1px solid var(--border-color)' }}>
              {headers.map(col => (
                <td key={col} style={{ padding: '6px 12px' }}>
                  <EditableCell
                    value={row[col] ?? ''}
                    onChange={val => onCellEdit(rowIdx, col, val)}
                  />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <div style={{ fontSize: 11, color: 'var(--text-secondary)', marginTop: 4 }}>
        {rows.length} row{rows.length !== 1 ? 's' : ''} — click any cell to edit
      </div>
    </div>
  )
}


// ── Source table reference (for scalar fields extracted from a table) ─────────
function SourceTableRef({ title, headers, rows }) {
  const [open, setOpen] = useState(false)
  if (!headers || !rows || rows.length === 0) return null

  return (
    <div style={{ marginTop: 10 }}>
      <button
        onClick={() => setOpen(o => !o)}
        style={{
          display: 'flex', alignItems: 'center', gap: 6,
          background: 'none', border: 'none', cursor: 'pointer',
          padding: '4px 0', color: 'var(--text-secondary)', fontSize: 12,
        }}
      >
        <i className={`ti ${open ? 'ti-chevron-down' : 'ti-chevron-right'}`} style={{ fontSize: 11 }} />
        Source: <strong style={{ color: 'var(--text-primary)' }}>{title || 'table'}</strong>
        <span style={{ color: 'var(--text-secondary)' }}>({rows.length} row{rows.length !== 1 ? 's' : ''})</span>
      </button>

      {open && (
        <div style={{ overflowX: 'auto', marginTop: 6 }}>
          <table style={{
            width: '100%', borderCollapse: 'collapse',
            fontSize: 12, background: 'rgba(255,255,255,0.02)',
            borderRadius: 6, overflow: 'hidden',
          }}>
            <thead>
              <tr style={{ background: 'rgba(99,102,241,0.1)' }}>
                {headers.map(h => (
                  <th key={h} style={{
                    padding: '6px 10px', textAlign: 'left',
                    fontWeight: 700, fontSize: 11.5,
                    color: '#818cf8',
                    borderBottom: '1px solid rgba(99,102,241,0.25)',
                    whiteSpace: 'nowrap',
                  }}>
                    {h || '—'}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, ri) => (
                <tr key={ri} style={{ borderBottom: '1px solid var(--border-color)', opacity: 0.9 }}>
                  {headers.map(col => (
                    <td key={col} style={{ padding: '5px 10px', fontSize: 12 }}>
                      {row[col] ?? ''}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}


// ── Editable table cell ───────────────────────────────────────────────────────
function EditableCell({ value, onChange }) {
  const [editing, setEditing] = useState(false)
  const [local,   setLocal]   = useState(value)

  useEffect(() => { setLocal(value) }, [value])

  if (editing) {
    return (
      <input
        className="form-control form-control-sm"
        style={{ fontSize: 12, minWidth: 80 }}
        value={local}
        autoFocus
        onChange={e => setLocal(e.target.value)}
        onBlur={() => { onChange(local); setEditing(false) }}
        onKeyDown={e => {
          if (e.key === 'Enter') { onChange(local); setEditing(false) }
          if (e.key === 'Escape') { setLocal(value); setEditing(false) }
        }}
      />
    )
  }

  return (
    <span
      onClick={() => setEditing(true)}
      style={{
        cursor: 'text', display: 'block',
        padding: '2px 6px', borderRadius: 4,
        border: '1px solid transparent',
        transition: 'border-color 0.15s',
        minHeight: 22,
      }}
      title="Click to edit"
      onMouseEnter={e => e.currentTarget.style.borderColor = 'var(--border-color)'}
      onMouseLeave={e => e.currentTarget.style.borderColor = 'transparent'}
    >
      {local !== '' ? local : <span style={{ color: '#9ca3af', fontStyle: 'italic' }}>—</span>}
    </span>
  )
}
