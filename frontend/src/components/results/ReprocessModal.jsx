/**
 * ReprocessModal.jsx
 * ──────────────────────────────────────────────────────────────────────────────
 * Lets the user re-run extraction on an already-processed document with a
 * different key set (a new template subtype, or a custom field list).
 * Mirrors the template/custom field-picker pattern from Upload.jsx, scoped
 * down to what's needed for a one-shot reprocess action.
 *
 * The backend reuses the cached OCR text — only the agent extraction phase
 * re-runs (see POST /documents/{id}/reprocess).
 */

import { useState, useEffect } from 'react'
import toast from 'react-hot-toast'
import { getTemplates, getTemplateFields, reprocessDocument } from '../../services/documents'

export default function ReprocessModal({ docId, currentSubtype, onClose, onLaunched }) {
  const [subtypes,       setSubtypes]       = useState([])
  const [docSubtype,     setDocSubtype]     = useState(currentSubtype || '')
  const [templateFields, setTemplateFields] = useState([])
  const [loadingFields,  setLoadingFields]  = useState(false)
  const [fieldMode,      setFieldMode]      = useState('template')   // 'template' | 'custom'
  const [selectedKeys,   setSelectedKeys]   = useState(new Set())
  const [customFields,   setCustomFields]   = useState([])
  const [submitting,     setSubmitting]     = useState(false)

  useEffect(() => {
    getTemplates()
      .then(({ subtypes: allowed }) => {
        setSubtypes(allowed)
        if (!docSubtype && allowed.length > 0) setDocSubtype(allowed[0].subtype)
      })
      .catch(() => toast.error('Could not load document types'))
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!docSubtype) return
    setLoadingFields(true)
    getTemplateFields(docSubtype)
      .then(({ fields }) => {
        setTemplateFields(fields)
        setSelectedKeys(new Set(fields.map(f => f.keyName)))
      })
      .catch(() => setTemplateFields([]))
      .finally(() => setLoadingFields(false))
  }, [docSubtype])

  function addCustomField() {
    setCustomFields(f => [{ id: Date.now(), keyName: '', keyNameDescription: '' }, ...f])
  }
  function updateCustomField(id, patch) {
    setCustomFields(f => f.map(x => x.id === id ? { ...x, ...patch } : x))
  }
  function removeCustomField(id) {
    setCustomFields(f => f.filter(x => x.id !== id))
  }

  function handleJsonUpload(e) {
    const file = e.target.files?.[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      try {
        const parsed = JSON.parse(reader.result)
        const list = Array.isArray(parsed) ? parsed : parsed.keys
        if (!Array.isArray(list)) throw new Error('Expected an array or { "keys": [...] }')
        const parsedFields = list
          .filter(k => k?.keyName)
          .map((k, i) => ({
            id: Date.now() + i,
            keyName: String(k.keyName).trim(),
            keyNameDescription: k.keyNameDescription || '',
          }))
        if (parsedFields.length === 0) throw new Error('No valid fields found in file')
        // Add to the existing custom fields, skipping ones already present by name.
        setCustomFields(f => {
          const existingNames = new Set(f.map(x => x.keyName.trim().toLowerCase()))
          const additions = parsedFields.filter(x => !existingNames.has(x.keyName.toLowerCase()))
          return [...additions, ...f]
        })
        toast.success(`Loaded ${parsedFields.length} field(s) from JSON`)
      } catch (err) {
        toast.error(`Invalid JSON file: ${err.message}`)
      }
    }
    reader.readAsText(file)
    e.target.value = ''  // allow re-selecting the same file
  }

  function resolveKeys() {
    if (fieldMode === 'template') {
      return templateFields
        .filter(f => selectedKeys.has(f.keyName))
        .map(({ keyName, keyNameDescription, expectedFormat }) => ({ keyName, keyNameDescription, expectedFormat }))
    }
    return customFields
      .filter(f => f.keyName.trim())
      .map(({ keyName, keyNameDescription }) => ({ keyName: keyName.trim(), keyNameDescription: keyNameDescription || '' }))
  }

  async function handleLaunch() {
    const keys = resolveKeys()
    if (keys.length === 0) {
      toast.error('Add at least one field')
      return
    }
    setSubmitting(true)
    try {
      // Template mode with the full template selected → let the backend reload
      // the template fresh (extra_keys omitted); otherwise send the explicit list.
      const useTemplateAsIs = fieldMode === 'template' && keys.length === templateFields.length
      await reprocessDocument(docId, {
        docSubtype,
        extraKeys: useTemplateAsIs ? null : keys,
      })
      toast.success('Reprocessing started')
      onLaunched?.()
      onClose()
    } catch (err) {
      toast.error(err.response?.data?.detail || 'Failed to start reprocessing')
    } finally {
      setSubmitting(false)
    }
  }

  const tabBtn = (mode) => ({
    flex: 1, padding: '8px 12px', borderRadius: 8, fontSize: 13, fontWeight: 600,
    border: `2px solid ${fieldMode === mode ? 'var(--primary)' : 'rgba(255,255,255,0.1)'}`,
    background: fieldMode === mode ? 'rgba(0,167,111,0.12)' : 'rgba(255,255,255,0.03)',
    color: fieldMode === mode ? 'var(--primary)' : 'var(--text-secondary)',
    cursor: 'pointer', transition: 'all 0.15s',
    display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 6,
  })

  return (
    <div
      style={{
        position: 'fixed', inset: 0, background: 'rgba(0,0,0,0.55)', zIndex: 1000,
        display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 20,
      }}
      onClick={onClose}
    >
      <div
        className="card"
        style={{ width: '100%', maxWidth: 640, maxHeight: '85vh', overflowY: 'auto' }}
        onClick={e => e.stopPropagation()}
      >
        <div className="card-header d-flex align-items-center justify-content-between">
          <span className="d-flex align-items-center gap-2">
            <i className="ti ti-refresh text-primary-app" />
            Reprocess with different keys
          </span>
          <button className="btn btn-sm p-1" style={{ background: 'none', border: 'none' }} onClick={onClose}>
            <i className="ti ti-x" />
          </button>
        </div>
        <div className="card-body">
          <p style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>
            OCR is not re-run — only extraction with the new key set.
          </p>

          {/* ── Doc type ── */}
          <div className="mb-3">
            <label style={{ fontSize: 12, fontWeight: 600, color: 'var(--text-secondary)', marginBottom: 6, display: 'block' }}>
              Document type
            </label>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {subtypes.map(({ subtype, display_name }) => (
                <button key={subtype} type="button" onClick={() => setDocSubtype(subtype)} style={{
                  padding: '6px 12px', borderRadius: 8, fontSize: 12.5,
                  border: `2px solid ${docSubtype === subtype ? 'var(--primary)' : 'var(--border-color)'}`,
                  background: docSubtype === subtype ? 'rgba(0,167,111,0.1)' : 'rgba(255,255,255,0.03)',
                  color: docSubtype === subtype ? 'var(--primary)' : 'var(--text-primary)',
                  fontWeight: docSubtype === subtype ? 600 : 400, cursor: 'pointer',
                }}>
                  {display_name}
                </button>
              ))}
            </div>
          </div>

          {/* ── Mode tabs ── */}
          <div style={{ display: 'flex', gap: 8, marginBottom: 16 }}>
            <button type="button" style={tabBtn('template')} onClick={() => setFieldMode('template')}>
              <i className="ti ti-layout-list" />Template fields
            </button>
            <button type="button" style={tabBtn('custom')} onClick={() => setFieldMode('custom')}>
              <i className="ti ti-pencil" />Custom fields
            </button>
          </div>

          {/* ── Template mode ── */}
          {fieldMode === 'template' && (
            <div>
              <div className="d-flex justify-content-between mb-2">
                <span style={{ fontSize: 12, color: 'var(--text-secondary)' }}>
                  {selectedKeys.size} of {templateFields.length} fields selected
                </span>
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
                <div className="text-center py-3" style={{ color: 'var(--text-secondary)' }}>
                  <span className="spinner-border spinner-border-sm me-2" />Loading template…
                </div>
              ) : (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, maxHeight: 260, overflowY: 'auto' }}>
                  {templateFields.map(field => {
                    const checked = selectedKeys.has(field.keyName)
                    return (
                      <span
                        key={field.keyName}
                        onClick={() => {
                          const next = new Set(selectedKeys)
                          checked ? next.delete(field.keyName) : next.add(field.keyName)
                          setSelectedKeys(next)
                        }}
                        style={{
                          padding: '5px 10px', borderRadius: 20, fontSize: 12, cursor: 'pointer',
                          border: `1.5px solid ${checked ? 'var(--primary)' : 'rgba(255,255,255,0.12)'}`,
                          background: checked ? 'rgba(0,167,111,0.1)' : 'rgba(255,255,255,0.02)',
                          color: checked ? 'var(--primary)' : 'var(--text-secondary)',
                        }}
                      >
                        {checked && <i className="ti ti-check me-1" />}{field.keyName}
                      </span>
                    )
                  })}
                </div>
              )}
            </div>
          )}

          {/* ── Custom mode ── */}
          {fieldMode === 'custom' && (
            <div>
              <div className="d-flex justify-content-end gap-2 mb-2">
                <label className="btn btn-sm btn-outline-secondary mb-0" style={{ cursor: 'pointer' }}>
                  <i className="ti ti-upload me-1" />Upload JSON
                  <input type="file" accept=".json,application/json" hidden onChange={handleJsonUpload} />
                </label>
                <button className="btn btn-sm btn-primary" onClick={addCustomField}>
                  <i className="ti ti-plus me-1" />Add field
                </button>
              </div>
              {customFields.length === 0 ? (
                <div className="text-center py-4" style={{ color: 'var(--text-secondary)', fontSize: 13 }}>
                  No custom fields yet
                </div>
              ) : (
                <div className="d-flex flex-column gap-2" style={{ maxHeight: 260, overflowY: 'auto' }}>
                  {customFields.map((field, idx) => (
                    <div key={field.id} className="d-flex gap-2 align-items-start">
                      <span className="badge mt-2" style={{ background: 'var(--primary)', minWidth: 24, textAlign: 'center' }}>{idx + 1}</span>
                      <div style={{ flex: 1 }}>
                        <input
                          type="text" className="form-control form-control-sm" placeholder="Field name"
                          value={field.keyName}
                          onChange={e => updateCustomField(field.id, { keyName: e.target.value })}
                          style={{ marginBottom: 4 }}
                        />
                        <input
                          type="text" className="form-control form-control-sm" placeholder="Description (optional)"
                          value={field.keyNameDescription}
                          onChange={e => updateCustomField(field.id, { keyNameDescription: e.target.value })}
                          style={{ fontSize: 12 }}
                        />
                      </div>
                      <button className="btn btn-sm btn-ghost text-danger mt-1" onClick={() => removeCustomField(field.id)}>
                        <i className="ti ti-trash" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
        <div className="card-footer d-flex justify-content-end gap-2">
          <button className="btn btn-outline-secondary btn-sm" onClick={onClose} disabled={submitting}>
            Cancel
          </button>
          <button className="btn btn-primary btn-sm" onClick={handleLaunch} disabled={submitting}>
            {submitting
              ? <><span className="spinner-border spinner-border-sm me-2" />Starting…</>
              : <><i className="ti ti-rocket me-1" />Reprocess</>
            }
          </button>
        </div>
      </div>
    </div>
  )
}
