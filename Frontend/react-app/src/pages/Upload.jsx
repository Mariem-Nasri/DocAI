/**
 * Upload.jsx
 * 3-step wizard: PDF + doc type → Fields → Launch
 *
 * Step 1 field modes:
 *   template — pre-loaded checklist from the default template (optional, all ticked)
 *   custom   — manual entry with autocomplete suggestions from the template
 *   import   — drag-and-drop JSON file
 */

import { useState, useCallback, useEffect } from 'react'
import { useNavigate }                       from 'react-router-dom'
import { useDropzone }                       from 'react-dropzone'
import toast                                 from 'react-hot-toast'
import PageHeader                            from '../components/common/PageHeader'
import { uploadDocument, analyzeDocument, getTemplates, getTemplateFields } from '../services/documents'

const PDF_TYPES = { 'application/pdf': ['.pdf'], 'image/png': ['.png'], 'image/jpeg': ['.jpg', '.jpeg'], 'image/tiff': ['.tiff'] }
const JSON_TYPES = { 'application/json': ['.json'] }
const MAX_PDF   = 200 * 1024 * 1024

const STEPS = ['PDF Document', 'Fields to Extract', 'Launch']

const ROLE_ICONS  = { banking: 'ti-building-bank', insurance: 'ti-shield-check', compliance: 'ti-license', admin: 'ti-crown' }
const ROLE_COLORS = { banking: '#2e86ab', insurance: '#00a76f', compliance: '#b45309', admin: '#7c3aed' }

export default function Upload() {
  const navigate = useNavigate()

  // ── Step & PDF ────────────────────────────────────────────────────────────
  const [step,       setStep]      = useState(0)
  const [pdfFile,    setPdfFile]   = useState(null)

  // ── Doc type (role-aware) ─────────────────────────────────────────────────
  const [subtypes,   setSubtypes]  = useState([])
  const [docSubtype, setDocSubtype]= useState('')
  const [userRole,   setUserRole]  = useState('')

  // ── Template fields (fetched when docSubtype changes) ─────────────────────
  const [templateFields,   setTemplateFields]  = useState([])   // full field list from API
  const [loadingFields,    setLoadingFields]   = useState(false)

  // ── Field mode ────────────────────────────────────────────────────────────
  const [fieldMode, setFieldMode] = useState('template')        // 'template'|'custom'|'import'

  // template mode: set of checked keyNames
  const [selectedKeys, setSelectedKeys] = useState(new Set())

  // custom mode: [{id, keyName, keyNameDescription}]
  const [customFields, setCustomFields] = useState([])
  const [suggestion,   setSuggestion]   = useState({})          // {fieldId: matchedSuggestion}

  // import mode
  const [jsonFile,   setJsonFile]   = useState(null)
  const [parsedKeys, setParsedKeys] = useState([])

  const [ocrQuality,   setOcrQuality]   = useState('high')   // 'high' | 'fast' | 'lighton'
  const [tableFormat,  setTableFormat]  = useState('ascii')  // 'ascii' | 'raw'
  const [submitting, setSubmitting] = useState(false)

  // ── Load role-aware subtypes on mount ─────────────────────────────────────
  useEffect(() => {
    getTemplates()
      .then(({ role, subtypes: allowed }) => {
        setUserRole(role)
        setSubtypes(allowed)
        if (allowed.length > 0) setDocSubtype(allowed[0].subtype)
      })
      .catch(() => toast.error('Could not load document types — check your session'))
  }, [])

  // ── Fetch template fields whenever docSubtype changes ─────────────────────
  useEffect(() => {
    if (!docSubtype) return
    setLoadingFields(true)
    getTemplateFields(docSubtype)
      .then(({ fields }) => {
        setTemplateFields(fields)
        // pre-select all by default
        setSelectedKeys(new Set(fields.map(f => f.keyName)))
      })
      .catch(() => setTemplateFields([]))
      .finally(() => setLoadingFields(false))
  }, [docSubtype])

  // ── PDF dropzone ──────────────────────────────────────────────────────────
  const onDropPdf = useCallback((accepted, rejected) => {
    if (rejected.length > 0) {
      const err = rejected[0].errors[0]
      toast.error(err.code === 'file-too-large' ? 'File too large (max 200 MB)' : 'Unsupported format')
      return
    }
    setPdfFile(accepted[0])
  }, [])

  const { getRootProps: pdfRoot, getInputProps: pdfInput, isDragActive: pdfDrag } =
    useDropzone({ onDrop: onDropPdf, accept: PDF_TYPES, maxSize: MAX_PDF, multiple: false })

  // ── JSON dropzone ─────────────────────────────────────────────────────────
  const onDropJson = useCallback((accepted, rejected) => {
    if (rejected.length > 0) { toast.error('Invalid JSON file'); return }
    const file = accepted[0]
    const reader = new FileReader()
    reader.onload = (e) => {
      try {
        const parsed = JSON.parse(e.target.result)
        if (!Array.isArray(parsed)) throw new Error('JSON must be an array []')
        if (parsed.length > 0 && !parsed[0]?.keyName) throw new Error('Each entry must have a "keyName" field')
        setJsonFile(file)
        setParsedKeys(parsed)
        toast.success(`${parsed.length} field(s) loaded`)
      } catch (err) { toast.error(`Invalid JSON: ${err.message}`) }
    }
    reader.readAsText(file)
  }, [])

  const { getRootProps: jsonRoot, getInputProps: jsonInput, isDragActive: jsonDrag } =
    useDropzone({ onDrop: onDropJson, accept: JSON_TYPES, multiple: false })

  // ── Custom field helpers ──────────────────────────────────────────────────
  function addCustomField() {
    setCustomFields(f => [...f, { id: Date.now(), keyName: '', keyNameDescription: '' }])
  }

  function updateCustomField(id, patch) {
    setCustomFields(f => f.map(x => x.id === id ? { ...x, ...patch } : x))
  }

  function removeCustomField(id) {
    setCustomFields(f => f.filter(x => x.id !== id))
    setSuggestion(s => { const c = { ...s }; delete c[id]; return c })
  }

  function applySuggestion(field, sug) {
    updateCustomField(field.id, { keyName: sug.keyName, keyNameDescription: sug.keyNameDescription || '' })
    setSuggestion(s => { const c = { ...s }; delete c[field.id]; return c })
  }

  function getSuggestions(query) {
    if (!query || query.length < 2) return []
    const q = query.toLowerCase()
    return templateFields.filter(f =>
      f.keyName.toLowerCase().includes(q) &&
      !customFields.some(cf => cf.keyName === f.keyName)
    ).slice(0, 6)
  }

  // ── Navigation ────────────────────────────────────────────────────────────
  function next() {
    if (step === 0 && !pdfFile)    { toast.error('Please select a PDF file'); return }
    if (step === 0 && !docSubtype) { toast.error('Please select a document type'); return }
    if (step === 0 && loadingFields) { toast.error('Loading template fields — please wait a moment'); return }
    if (step === 1) {
      if (fieldMode === 'template' && loadingFields) { toast.error('Template still loading — please wait'); return }
      if (fieldMode === 'template' && templateFields.length === 0) { toast.error('Template failed to load — try switching to Custom mode'); return }
      if (fieldMode === 'template' && selectedKeys.size === 0) { toast.error('Select at least one field'); return }
      if (fieldMode === 'custom'   && customFields.length === 0)         { toast.error('Add at least one field'); return }
      if (fieldMode === 'custom'   && !customFields.every(f => f.keyName.trim())) { toast.error('All fields need a name'); return }
      if (fieldMode === 'import'   && !jsonFile)                         { toast.error('Import a JSON file first'); return }
    }
    setStep(s => Math.min(s + 1, STEPS.length - 1))
  }

  function prev() { setStep(s => Math.max(s - 1, 0)) }

  // ── Resolve final key list ────────────────────────────────────────────────
  function resolveKeys() {
    if (fieldMode === 'template') {
      return templateFields
        .filter(f => selectedKeys.has(f.keyName))
        .map(({ keyName, keyNameDescription, expectedFormat }) => ({ keyName, keyNameDescription, expectedFormat }))
    }
    if (fieldMode === 'custom') {
      return customFields.map(({ keyName, keyNameDescription }) => ({ keyName: keyName.trim(), keyNameDescription: keyNameDescription || '' }))
    }
    return parsedKeys
  }

  function fieldCount() {
    if (fieldMode === 'template') return selectedKeys.size
    if (fieldMode === 'custom')   return customFields.filter(f => f.keyName.trim()).length
    return parsedKeys.length
  }

  const [notifyEmail, setNotifyEmail] = useState(false)

  // ── Submit ────────────────────────────────────────────────────────────────
  async function onSubmit() {
    setSubmitting(true)
    try {
      const form = new FormData()
      form.append('pdf_file',        pdfFile)
      form.append('doc_subtype',     docSubtype)
      form.append('extra_keys',      JSON.stringify(resolveKeys()))
      form.append('pipeline_config', JSON.stringify({ ocr_quality: ocrQuality, table_format: tableFormat }))

      const { id } = await uploadDocument(form)
      toast.success('Document uploaded!')
      await analyzeDocument(id, notifyEmail)
      toast.success('Pipeline launched — track progress in Documents')
      navigate('/documents')
    } catch (err) {
      if (!err.response) {
        toast.error('Cannot reach backend — run: uvicorn main:app --reload --port 8000', { duration: 6000 })
      } else if (err.response.status === 401) {
        toast.error('Session expired — please log in again')
      } else {
        toast.error(err.response?.data?.detail || `Error ${err.response?.status}`)
      }
    } finally {
      setSubmitting(false)
    }
  }

  // ── Shared tab-button style ───────────────────────────────────────────────
  const tabBtn = (mode) => ({
    flex: 1, padding: '8px 12px', borderRadius: 8, fontSize: 13, fontWeight: 600,
    border: `2px solid ${fieldMode === mode ? 'var(--primary)' : 'rgba(255,255,255,0.1)'}`,
    background: fieldMode === mode ? 'rgba(0,167,111,0.12)' : 'rgba(255,255,255,0.03)',
    color: fieldMode === mode ? 'var(--primary)' : 'var(--text-secondary)',
    cursor: 'pointer', transition: 'all 0.15s',
    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6,
  })

  return (
    <div>
      <PageHeader title="Upload Document" subtitle="Import your PDF and launch extraction in 3 steps" />

      {/* ── Step indicator ── */}
      <div className="card mb-4">
        <div className="card-body py-3">
          <div className="d-flex align-items-center justify-content-center">
            {STEPS.map((label, idx) => (
              <div key={label} className="d-flex align-items-center">
                <div className="d-flex flex-column align-items-center" style={{ minWidth: 100 }}>
                  <div style={{
                    width: 40, height: 40, borderRadius: '50%',
                    display: 'flex', alignItems: 'center', justifyContent: 'center',
                    fontWeight: 700, fontSize: 15,
                    background: idx < step ? 'var(--primary)' : idx === step ? 'transparent' : 'rgba(255,255,255,0.04)',
                    border: `2px solid ${idx <= step ? 'var(--primary)' : 'rgba(255,255,255,0.1)'}`,
                    color:  idx < step ? '#fff' : idx === step ? 'var(--primary)' : 'var(--text-secondary)',
                  }}>
                    {idx < step ? <i className="ti ti-check" style={{ fontSize: 16 }} /> : idx + 1}
                  </div>
                  <span style={{ fontSize: 13, fontWeight: 600, marginTop: 6, textAlign: 'center', color: idx <= step ? 'var(--primary)' : '#adb5bd' }}>
                    {label}
                  </span>
                </div>
                {idx < STEPS.length - 1 && (
                  <div style={{ width: 50, height: 2, background: idx < step ? 'var(--primary)' : 'rgba(255,255,255,0.08)', marginBottom: 20, flexShrink: 0 }} />
                )}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* ══ STEP 0 — PDF + doc type ══ */}
      {step === 0 && (
        <div className="row g-4">
          <div className="col-lg-7">
            <div className="card h-100">
              <div className="card-header d-flex align-items-center gap-2">
                <i className="ti ti-file-type-pdf text-primary-app" />Document File
                <span className="badge bg-danger ms-1" style={{ fontSize: 10 }}>Required</span>
              </div>
              <div className="card-body">
                <div {...pdfRoot()} className={`drop-zone ${pdfDrag ? 'drag-over' : ''} ${pdfFile ? 'has-file' : ''}`}>
                  <input {...pdfInput()} />
                  {pdfFile ? (
                    <>
                      <div className="drop-zone-icon"><i className="ti ti-file-check" style={{ color: 'var(--success)' }} /></div>
                      <div className="fw-600">{pdfFile.name}</div>
                      <div className="drop-zone-hint">{(pdfFile.size / 1024 / 1024).toFixed(2)} MB · Click to change</div>
                    </>
                  ) : (
                    <>
                      <div className="drop-zone-icon"><i className="ti ti-cloud-upload" /></div>
                      <div className="fw-600">Drag your file here</div>
                      <div className="drop-zone-text">or click to browse</div>
                      <div className="drop-zone-hint mt-2">PDF, PNG, JPG, TIFF — Max 200 MB</div>
                    </>
                  )}
                </div>
              </div>
            </div>
          </div>

          <div className="col-lg-5">
            <div className="card h-100">
              <div className="card-header d-flex align-items-center gap-2">
                <i className="ti ti-tag text-primary-app" />Document Type
                {userRole && (
                  <span style={{
                    marginLeft: 'auto',
                    background: `${ROLE_COLORS[userRole] ?? '#888'}22`,
                    color: ROLE_COLORS[userRole] ?? '#888',
                    border: `1px solid ${ROLE_COLORS[userRole] ?? '#888'}55`,
                    borderRadius: 6, padding: '2px 8px', fontSize: 11, fontWeight: 700,
                    textTransform: 'capitalize', display: 'flex', alignItems: 'center', gap: 4,
                  }}>
                    <i className={`ti ${ROLE_ICONS[userRole] ?? 'ti-user'}`} style={{ fontSize: 12 }} />
                    {userRole}
                  </span>
                )}
              </div>
              <div className="card-body">
                <p style={{ fontSize: 13, color: 'var(--text-secondary)' }}>Available document types for your role.</p>
                {subtypes.length === 0 ? (
                  <div className="text-center py-3" style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
                    <span className="spinner-border spinner-border-sm me-2" />Loading…
                  </div>
                ) : (
                  <div className="d-flex flex-column gap-2">
                    {subtypes.map(({ subtype, display_name }) => (
                      <button key={subtype} type="button" onClick={() => setDocSubtype(subtype)} style={{
                        padding: '10px 16px', borderRadius: 8, textAlign: 'left',
                        border: `2px solid ${docSubtype === subtype ? 'var(--primary)' : 'var(--border-color)'}`,
                        background: docSubtype === subtype ? 'rgba(0,167,111,0.1)' : 'rgba(255,255,255,0.03)',
                        color: docSubtype === subtype ? 'var(--primary)' : 'var(--text-primary)',
                        fontWeight: docSubtype === subtype ? 600 : 400,
                        fontSize: 13.5, cursor: 'pointer', transition: 'all 0.15s',
                        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                      }}>
                        {display_name}
                        {docSubtype === subtype && <i className="ti ti-check" />}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ══ STEP 1 — Fields to Extract ══ */}
      {step === 1 && (
        <div className="card">
          <div className="card-header d-flex align-items-center gap-2">
            <i className="ti ti-braces text-primary-app" />Fields to Extract
            <span className="badge bg-danger ms-1" style={{ fontSize: 10 }}>Required</span>
            <span className="ms-auto" style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
              {subtypes.find(s => s.subtype === docSubtype)?.display_name ?? docSubtype}
            </span>
          </div>
          <div className="card-body">

            {/* ── Mode tabs ── */}
            <div style={{ display: 'flex', gap: 8, marginBottom: 24 }}>
              <button type="button" style={tabBtn('template')} onClick={() => setFieldMode('template')}>
                <i className="ti ti-layout-list" />Default Template
                {fieldMode === 'template' && selectedKeys.size > 0 &&
                  <span style={{ background: 'var(--primary)', color: '#fff', borderRadius: 10, padding: '0 6px', fontSize: 11 }}>{selectedKeys.size}</span>
                }
              </button>
              <button type="button" style={tabBtn('custom')} onClick={() => setFieldMode('custom')}>
                <i className="ti ti-pencil" />Custom Fields
                {fieldMode === 'custom' && customFields.length > 0 &&
                  <span style={{ background: 'var(--primary)', color: '#fff', borderRadius: 10, padding: '0 6px', fontSize: 11 }}>{customFields.length}</span>
                }
              </button>
              <button type="button" style={tabBtn('import')} onClick={() => setFieldMode('import')}>
                <i className="ti ti-upload" />Import JSON
                {fieldMode === 'import' && jsonFile &&
                  <span style={{ background: 'var(--primary)', color: '#fff', borderRadius: 10, padding: '0 6px', fontSize: 11 }}>{parsedKeys.length}</span>
                }
              </button>
            </div>

            {/* ══ Template mode ══ */}
            {fieldMode === 'template' && (
              <div>
                <div className="d-flex align-items-center justify-content-between mb-3">
                  <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
                    Default fields for this document type. Uncheck any you don't need.
                  </div>
                  <div className="d-flex gap-2">
                    <button type="button" className="btn btn-sm btn-outline-secondary"
                      onClick={() => setSelectedKeys(new Set(templateFields.map(f => f.keyName)))}>
                      Select all
                    </button>
                    <button type="button" className="btn btn-sm btn-outline-secondary"
                      onClick={() => setSelectedKeys(new Set())}>
                      Clear
                    </button>
                  </div>
                </div>

                {loadingFields ? (
                  <div className="text-center py-4" style={{ color: 'var(--text-secondary)' }}>
                    <span className="spinner-border spinner-border-sm me-2" />Loading template…
                  </div>
                ) : templateFields.length === 0 ? (
                  <div className="text-center py-4" style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
                    No default template for this document type.
                  </div>
                ) : (
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 8 }}>
                    {templateFields.map(field => {
                      const checked = selectedKeys.has(field.keyName)
                      return (
                        <div
                          key={field.keyName}
                          onClick={() => {
                            const next = new Set(selectedKeys)
                            checked ? next.delete(field.keyName) : next.add(field.keyName)
                            setSelectedKeys(next)
                          }}
                          style={{
                            display: 'flex', alignItems: 'flex-start', gap: 10,
                            padding: '10px 12px', borderRadius: 8, cursor: 'pointer',
                            border: `1.5px solid ${checked ? 'var(--primary)' : 'rgba(255,255,255,0.08)'}`,
                            background: checked ? 'rgba(0,167,111,0.08)' : 'rgba(255,255,255,0.02)',
                            transition: 'all 0.15s',
                          }}
                        >
                          <div style={{
                            width: 18, height: 18, borderRadius: 4, flexShrink: 0, marginTop: 1,
                            border: `2px solid ${checked ? 'var(--primary)' : 'rgba(255,255,255,0.2)'}`,
                            background: checked ? 'var(--primary)' : 'transparent',
                            display: 'flex', alignItems: 'center', justifyContent: 'center',
                          }}>
                            {checked && <i className="ti ti-check" style={{ fontSize: 11, color: '#fff' }} />}
                          </div>
                          <div style={{ minWidth: 0 }}>
                            <div style={{ fontSize: 13, fontWeight: 600, color: checked ? 'var(--text-primary)' : 'var(--text-secondary)' }}>
                              {field.keyName}
                            </div>
                            {field.keyNameDescription && (
                              <div style={{ fontSize: 11, color: 'rgba(148,163,184,0.5)', marginTop: 2, lineHeight: 1.4 }}>
                                {field.keyNameDescription}
                              </div>
                            )}
                            {field.expectedFormat && field.expectedFormat !== 'text' && (
                              <span style={{
                                display: 'inline-block', marginTop: 4, fontSize: 10, fontWeight: 600,
                                padding: '1px 6px', borderRadius: 4,
                                background: 'rgba(124,58,237,0.15)', color: '#a78bfa',
                              }}>
                                {field.expectedFormat}
                              </span>
                            )}
                          </div>
                        </div>
                      )
                    })}
                  </div>
                )}

                {selectedKeys.size > 0 && (
                  <div className="mt-3" style={{ fontSize: 13, color: 'var(--primary)' }}>
                    <i className="ti ti-check me-1" />{selectedKeys.size} field{selectedKeys.size > 1 ? 's' : ''} selected
                  </div>
                )}
              </div>
            )}

            {/* ══ Custom mode ══ */}
            {fieldMode === 'custom' && (
              <div>
                <div className="d-flex justify-content-between align-items-center mb-3">
                  <div style={{ fontSize: 13, color: 'var(--text-secondary)' }}>
                    Type a field name — suggestions from the template will appear.
                  </div>
                  <button className="btn btn-sm btn-primary" onClick={addCustomField}>
                    <i className="ti ti-plus me-1" />Add field
                  </button>
                </div>

                {customFields.length === 0 ? (
                  <div className="text-center py-5" style={{ color: 'var(--text-secondary)' }}>
                    <i className="ti ti-list-details" style={{ fontSize: 44, opacity: 0.25, display: 'block', marginBottom: 12 }} />
                    <p style={{ fontSize: 13 }}>No fields yet</p>
                    <button className="btn btn-sm btn-primary" onClick={addCustomField}>
                      <i className="ti ti-plus me-1" />Add first field
                    </button>
                  </div>
                ) : (
                  <div className="d-flex flex-column gap-3">
                    {customFields.map((field, idx) => {
                      const sugs = suggestion[field.id] !== undefined
                        ? []
                        : getSuggestions(field.keyName)
                      return (
                        <div key={field.id}>
                          <div className="d-flex gap-2 align-items-start">
                            <span className="badge mt-2" style={{ background: 'var(--primary)', minWidth: 24, textAlign: 'center' }}>{idx + 1}</span>
                            <div style={{ flex: 1 }}>
                              {/* Key name input with suggestions */}
                              <div style={{ position: 'relative' }}>
                                <input
                                  type="text"
                                  className="form-control form-control-sm"
                                  placeholder="Field name (e.g. Loan Amount)"
                                  value={field.keyName}
                                  onChange={e => {
                                    updateCustomField(field.id, { keyName: e.target.value })
                                    setSuggestion(s => { const c = { ...s }; delete c[field.id]; return c })
                                  }}
                                  style={{ marginBottom: 4 }}
                                />
                                {/* Suggestions dropdown */}
                                {sugs.length > 0 && (
                                  <div style={{
                                    position: 'absolute', top: '100%', left: 0, right: 0, zIndex: 50,
                                    background: 'var(--card-bg, #1a1f2e)', border: '1px solid var(--border-color)',
                                    borderRadius: 8, boxShadow: '0 8px 24px rgba(0,0,0,0.4)',
                                    overflow: 'hidden',
                                  }}>
                                    {sugs.map(sug => (
                                      <div
                                        key={sug.keyName}
                                        onClick={() => applySuggestion(field, sug)}
                                        style={{
                                          padding: '8px 12px', cursor: 'pointer', fontSize: 13,
                                          borderBottom: '1px solid rgba(255,255,255,0.05)',
                                          transition: 'background 0.1s',
                                        }}
                                        onMouseEnter={e => e.currentTarget.style.background = 'rgba(0,167,111,0.1)'}
                                        onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                                      >
                                        <div style={{ fontWeight: 600, color: 'var(--primary)' }}>{sug.keyName}</div>
                                        {sug.keyNameDescription && (
                                          <div style={{ fontSize: 11, color: 'rgba(148,163,184,0.5)', marginTop: 1 }}>
                                            {sug.keyNameDescription}
                                          </div>
                                        )}
                                      </div>
                                    ))}
                                  </div>
                                )}
                              </div>
                              <input
                                type="text"
                                className="form-control form-control-sm"
                                placeholder="Description (optional)"
                                value={field.keyNameDescription}
                                onChange={e => updateCustomField(field.id, { keyNameDescription: e.target.value })}
                                style={{ fontSize: 12 }}
                              />
                            </div>
                            <button className="btn btn-sm btn-ghost text-danger mt-1"
                              onClick={() => removeCustomField(field.id)} title="Remove">
                              <i className="ti ti-trash" />
                            </button>
                          </div>
                        </div>
                      )
                    })}
                  </div>
                )}

                {/* Quick-add from template */}
                {templateFields.length > 0 && (
                  <div className="mt-4">
                    <div style={{ fontSize: 12, color: 'var(--text-secondary)', marginBottom: 8 }}>
                      <i className="ti ti-bolt me-1" />Quick-add from template:
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                      {templateFields
                        .filter(f => !customFields.some(cf => cf.keyName === f.keyName))
                        .map(f => (
                          <button
                            key={f.keyName}
                            type="button"
                            onClick={() => setCustomFields(prev => [...prev, {
                              id: Date.now() + Math.random(),
                              keyName: f.keyName,
                              keyNameDescription: f.keyNameDescription || '',
                            }])}
                            style={{
                              padding: '4px 10px', borderRadius: 20, fontSize: 12,
                              border: '1px solid rgba(0,167,111,0.3)',
                              background: 'rgba(0,167,111,0.06)',
                              color: 'var(--primary)', cursor: 'pointer',
                              transition: 'all 0.15s',
                            }}
                            onMouseEnter={e => e.currentTarget.style.background = 'rgba(0,167,111,0.15)'}
                            onMouseLeave={e => e.currentTarget.style.background = 'rgba(0,167,111,0.06)'}
                          >
                            + {f.keyName}
                          </button>
                        ))
                      }
                    </div>
                  </div>
                )}
              </div>
            )}

            {/* ══ Import JSON mode ══ */}
            {fieldMode === 'import' && (
              <div>
                <div {...jsonRoot()} className={`drop-zone ${jsonDrag ? 'drag-over' : ''} ${jsonFile ? 'has-file' : ''}`} style={{ padding: '28px 20px' }}>
                  <input {...jsonInput()} />
                  {jsonFile ? (
                    <>
                      <div className="drop-zone-icon"><i className="ti ti-file-check" style={{ color: 'var(--success)', fontSize: 32 }} /></div>
                      <div className="fw-600">{jsonFile.name}</div>
                      <div className="drop-zone-hint">{parsedKeys.length} field(s) · Click to change</div>
                    </>
                  ) : (
                    <>
                      <div className="drop-zone-icon" style={{ fontSize: 32 }}><i className="ti ti-braces" /></div>
                      <div className="fw-600">Drag your JSON file here</div>
                      <div className="drop-zone-hint mt-1">
                        Format: <code>[&#123;"keyName": "Loan Number", "keyNameDescription": "..."&#125;]</code>
                      </div>
                    </>
                  )}
                </div>
                <div className="alert alert-light border mt-3 d-flex gap-2" style={{ fontSize: 12.5 }}>
                  <i className="ti ti-info-circle mt-1 text-primary-app" />
                  <div>JSON array where each object has <code>keyName</code> (required) and <code>keyNameDescription</code> (optional).</div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* ══ STEP 2 — Review & Launch ══ */}
      {step === 2 && (
        <div className="card">
          <div className="card-header d-flex align-items-center gap-2">
            <i className="ti ti-rocket text-primary-app" />Summary before launch
          </div>
          <div className="card-body">
            <div className="row g-3 mb-4">
              <div className="col-md-4">
                <div className="p-3 rounded-3" style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-color)' }}>
                  <div className="fw-600 mb-2" style={{ fontSize: 13 }}><i className="ti ti-file-text me-1 text-primary-app" />Document</div>
                  <div style={{ fontSize: 13 }}>{pdfFile?.name}</div>
                  <div className="text-muted" style={{ fontSize: 12 }}>
                    {(pdfFile?.size / 1024 / 1024).toFixed(2)} MB · {subtypes.find(s => s.subtype === docSubtype)?.display_name ?? docSubtype}
                  </div>
                </div>
              </div>
              <div className="col-md-4">
                <div className="p-3 rounded-3" style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-color)' }}>
                  <div className="fw-600 mb-2" style={{ fontSize: 13 }}><i className="ti ti-braces me-1 text-primary-app" />Fields</div>
                  <div style={{ fontSize: 13 }}>{fieldCount()} field{fieldCount() !== 1 ? 's' : ''}</div>
                  <div className="text-muted" style={{ fontSize: 12 }}>
                    {fieldMode === 'template' ? 'From default template' : fieldMode === 'custom' ? 'Custom fields' : jsonFile?.name}
                  </div>
                </div>
              </div>
              <div className="col-md-4">
                <div className="p-3 rounded-3" style={{ background: 'rgba(255,255,255,0.03)', border: '1px solid var(--border-color)' }}>
                  <div className="fw-600 mb-2" style={{ fontSize: 13 }}><i className="ti ti-cpu me-1 text-primary-app" />Pipeline</div>
                  <div style={{ fontSize: 13 }}>4 AI Agents</div>
                  <div className="text-muted" style={{ fontSize: 12 }}>OCR → Indexing → Extraction → Validation</div>
                </div>
              </div>
            </div>

            {/* OCR Quality toggle */}
            <div className="mb-4">
              <div className="fw-600 mb-2" style={{ fontSize: 13 }}>
                <i className="ti ti-scan me-1 text-primary-app" />OCR Engine
              </div>
              <div style={{ display: 'flex', gap: 10 }}>
                {[
                  {
                    value: 'high',
                    label: 'High Quality',
                    sub: 'GLM-OCR via Ollama — best for complex scanned documents, tables, low-quality scans',
                    icon: 'ti-stars',
                    color: '#7c3aed',
                    time: '~18 s/page',
                  },
                  {
                    value: 'lighton',
                    label: 'LightOnOCR',
                    sub: 'LightOnOCR-2-1B — 1B model, state-of-the-art on benchmarks, worth testing',
                    icon: 'ti-sparkles',
                    color: '#f59e0b',
                    time: '~? s/page',
                  },
                  {
                    value: 'fast',
                    label: 'Fast',
                    sub: 'Tesseract — good for clean scans, results in seconds',
                    icon: 'ti-bolt',
                    color: '#00a76f',
                    time: '~1-2 s/page',
                  },
                ].map(opt => (
                  <div
                    key={opt.value}
                    onClick={() => setOcrQuality(opt.value)}
                    style={{
                      flex: 1, padding: '12px 14px', borderRadius: 10, cursor: 'pointer',
                      border: `2px solid ${ocrQuality === opt.value ? opt.color : 'rgba(255,255,255,0.08)'}`,
                      background: ocrQuality === opt.value ? `${opt.color}12` : 'rgba(255,255,255,0.02)',
                      transition: 'all 0.15s',
                    }}
                  >
                    <div className="d-flex align-items-center gap-2 mb-1">
                      <i className={`ti ${opt.icon}`} style={{ color: opt.color, fontSize: 16 }} />
                      <span style={{ fontWeight: 700, fontSize: 13, color: ocrQuality === opt.value ? opt.color : 'var(--text-primary)' }}>
                        {opt.label}
                      </span>
                      <span style={{
                        marginLeft: 'auto', fontSize: 11, fontWeight: 600,
                        background: `${opt.color}18`, color: opt.color,
                        padding: '1px 7px', borderRadius: 10,
                      }}>
                        {opt.time}
                      </span>
                    </div>
                    <div style={{ fontSize: 11.5, color: 'rgba(148,163,184,0.6)', lineHeight: 1.4 }}>{opt.sub}</div>
                  </div>
                ))}
              </div>
            </div>

            {/* Table Output Format toggle */}
            <div className="mb-4">
              <div className="fw-600 mb-2" style={{ fontSize: 13 }}>
                <i className="ti ti-table me-1 text-primary-app" />Table Output Format
              </div>
              <div style={{ display: 'flex', gap: 10 }}>
                {[
                  {
                    value: 'ascii',
                    label: 'ASCII Tables',
                    sub: 'Renders tables as ASCII box art — good for reading, but may misalign columns with complex headers',
                    icon: 'ti-layout-grid',
                    color: '#2e86ab',
                  },
                  {
                    value: 'raw',
                    label: 'Raw Markdown',
                    sub: 'Keeps tables as pipe-table markdown — exact column structure, recommended for better AI extraction accuracy',
                    icon: 'ti-file-code',
                    color: '#7c3aed',
                  },
                ].map(opt => (
                  <div
                    key={opt.value}
                    onClick={() => setTableFormat(opt.value)}
                    style={{
                      flex: 1, padding: '12px 14px', borderRadius: 10, cursor: 'pointer',
                      border: `2px solid ${tableFormat === opt.value ? opt.color : 'rgba(255,255,255,0.08)'}`,
                      background: tableFormat === opt.value ? `${opt.color}12` : 'rgba(255,255,255,0.02)',
                      transition: 'all 0.15s',
                    }}
                  >
                    <div className="d-flex align-items-center gap-2 mb-1">
                      <i className={`ti ${opt.icon}`} style={{ color: opt.color, fontSize: 16 }} />
                      <span style={{ fontWeight: 700, fontSize: 13, color: tableFormat === opt.value ? opt.color : 'var(--text-primary)' }}>
                        {opt.label}
                      </span>
                      {opt.value === 'raw' && (
                        <span style={{
                          marginLeft: 'auto', fontSize: 11, fontWeight: 600,
                          background: '#7c3aed18', color: '#7c3aed',
                          padding: '1px 7px', borderRadius: 10,
                        }}>Recommended</span>
                      )}
                    </div>
                    <div style={{ fontSize: 11.5, color: 'rgba(148,163,184,0.6)', lineHeight: 1.4 }}>{opt.sub}</div>
                  </div>
                ))}
              </div>
            </div>

            <div className="alert alert-light border d-flex align-items-center gap-2 flex-wrap" style={{ fontSize: 12.5 }}>
              <i className="ti ti-info-circle text-primary-app" />
              <span>Pipeline stages:</span>
              {[
                { icon: 'ti-scan',         label: 'OCR',         color: '#2e86ab' },
                { icon: 'ti-database',     label: 'Indexation',  color: '#7c3aed' },
                { icon: 'ti-route',        label: 'Router',      color: '#1d6fa0' },
                { icon: 'ti-table',        label: 'Table',       color: '#7c3aed' },
                { icon: 'ti-shield-check', label: 'Validator',   color: '#b45309' },
                { icon: 'ti-book',         label: 'Definitions', color: '#007a52' },
              ].map((s, i, arr) => (
                <span key={s.label} className="d-flex align-items-center gap-1">
                  <span style={{ background: `${s.color}18`, color: s.color, border: `1px solid ${s.color}44`, borderRadius: 6, padding: '2px 8px', fontWeight: 600, fontSize: 12 }}>
                    <i className={`ti ${s.icon} me-1`} />{s.label}
                  </span>
                  {i < arr.length - 1 && <i className="ti ti-chevron-right" style={{ color: '#adb5bd', fontSize: 12 }} />}
                </span>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ── Navigation ── */}
      <div className="d-flex justify-content-between mt-4">
        <button className="btn btn-outline-secondary" onClick={prev} disabled={step === 0}>
          <i className="ti ti-arrow-left me-1" />Previous
        </button>
        {step < STEPS.length - 1 ? (
          <button className="btn btn-primary" onClick={next}>
            Next <i className="ti ti-arrow-right ms-1" />
          </button>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: 10 }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer', fontSize: 13, color: '#94a3b8', userSelect: 'none' }}>
              <input
                type="checkbox"
                checked={notifyEmail}
                onChange={e => setNotifyEmail(e.target.checked)}
                style={{ width: 15, height: 15, accentColor: '#00a76f', cursor: 'pointer' }}
              />
              <i className="ti ti-mail" style={{ fontSize: 14, color: notifyEmail ? '#00a76f' : '#64748b' }} />
              Notify me by email when done
            </label>
            <button className="btn btn-primary px-4" onClick={onSubmit} disabled={submitting}>
              {submitting
                ? <><span className="spinner-border spinner-border-sm me-2" />Processing...</>
                : <><i className="ti ti-rocket me-1" />Launch extraction</>
              }
            </button>
          </div>
        )}
      </div>
    </div>
  )
}
