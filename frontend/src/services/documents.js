/**
 * documents.js
 * ──────────────────────────────────────────────────────────────────────────────
 * All document-related API calls mapped to FastAPI endpoints.
 *
 * Endpoints:
 *   POST   /documents/upload          → upload PDF + JSON
 *   POST   /documents/:id/analyze     → trigger pipeline
 *   GET    /documents                 → list (filter + search)
 *   GET    /documents/:id             → document detail
 *   GET    /documents/:id/status      → pipeline status (polling)
 *   GET    /documents/:id/results     → extraction results
 *   DELETE /documents/:id             → delete
 *   GET    /documents/:id/export      → download JSON or CSV
 *   GET    /stats                     → dashboard statistics
 */

import api from './api'

// ── Upload ────────────────────────────────────────────────────────────────────
/**
 * Upload a document (PDF + JSON keys file).
 * @param {FormData} formData  — contains pdf_file, json_file, document_type
 * @returns {{ id, name, status, created_at }}
 */
export async function uploadDocument(formData) {
  const { data } = await api.post('/documents/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return data
}

// ── Analyze ───────────────────────────────────────────────────────────────────
/**
 * Trigger the full OCR + multi-agent pipeline.
 * @param {string} docId
 */
export async function analyzeDocument(docId, notifyEmail = false) {
  const { data } = await api.post(`/documents/${docId}/analyze`, { notify_email: notifyEmail })
  return data
}

/**
 * Re-trigger analysis on a failed document.
 * @param {string} docId
 */
export async function reanalyzeDocument(docId) {
  const { data } = await api.post(`/documents/${docId}/reanalyze`)
  return data
}

/**
 * Re-run extraction on an already-processed document with a different key set.
 * Reuses the cached OCR text — only the agent extraction phase re-runs.
 * @param {string} docId
 * @param {{ docSubtype?: string, extraKeys?: object[], backend?: string, notifyEmail?: boolean }} opts
 */
export async function reprocessDocument(docId, { docSubtype, extraKeys, backend, notifyEmail = false } = {}) {
  const { data } = await api.post(`/documents/${docId}/reprocess`, {
    doc_subtype:  docSubtype  ?? null,
    extra_keys:   extraKeys   ?? null,
    backend:      backend     ?? null,
    notify_email: notifyEmail,
  })
  return data
}

// ── List ──────────────────────────────────────────────────────────────────────
/**
 * Fetch all documents with optional filters.
 * @param {{ search?, filter?, limit? }} params
 * @returns {{ documents: [] }} or []
 */
export async function getDocuments(params = {}) {
  const { data } = await api.get('/documents', { params })
  return data
}

// ── Detail ────────────────────────────────────────────────────────────────────
export async function getDocument(docId) {
  const { data } = await api.get(`/documents/${docId}`)
  return data
}

// ── Status (polling) ──────────────────────────────────────────────────────────
/**
 * Get the current pipeline processing status.
 * @param {string} docId
 * @returns {{ status: 'pending'|'processing'|'completed'|'error', pipeline_step: string, progress: number }}
 */
export async function getDocumentStatus(docId) {
  const { data } = await api.get(`/documents/${docId}/status`)
  return data
}

// ── Results ───────────────────────────────────────────────────────────────────
/**
 * Get extraction results for a completed document.
 * @param {string} docId
 * @returns {{ fields: [{ keyName, value, score, page }], ocr_text, avg_confidence }}
 */
export async function getDocumentResults(docId) {
  const { data } = await api.get(`/documents/${docId}/results`)
  return data
}

// ── Export ────────────────────────────────────────────────────────────────────
/**
 * Export extraction results as JSON or CSV.
 * @param {string} docId
 * @param {'json'|'csv'} format
 * @returns {Blob}
 */
export async function exportResults(docId, format = 'json') {
  const response = await api.get(`/documents/${docId}/export`, {
    params:       { format },
    responseType: 'blob',
  })
  return response.data
}

// ── Delete ────────────────────────────────────────────────────────────────────
export async function deleteDocument(docId) {
  const { data } = await api.delete(`/documents/${docId}`)
  return data
}

// ── Terms & Rules ─────────────────────────────────────────────────────────────
/**
 * Extract all terms and rules from a completed document.
 * @param {string} docId
 * @param {boolean} refresh  force re-extraction even if cached
 */
export async function getTermsRules(docId, refresh = false) {
  const { data } = await api.get(`/documents/${docId}/terms-rules`, { params: { refresh } })
  return data
}

export async function cancelTermsRules(docId) {
  const { data } = await api.delete(`/documents/${docId}/terms-rules`)
  return data
}

// ── Templates (role-aware) ────────────────────────────────────────────────────
/**
 * Get document subtypes allowed for the current user's role.
 * @returns {{ role: string, subtypes: [{ subtype, display_name }] }}
 */
export async function getTemplates() {
  const { data } = await api.get('/templates')
  return data
}

/**
 * Get the full field list for a given document subtype.
 * @param {string} subtype  e.g. "loan", "isda"
 * @returns {{ subtype: string, fields: [{ keyName, keyNameDescription, expectedFormat }] }}
 */
export async function getTemplateFields(subtype) {
  const { data } = await api.get(`/templates/${subtype}/fields`)
  return data
}

// ── PDF viewer URL ────────────────────────────────────────────────────────────
export function getDocumentPdfUrl(docId) {
  return `${api.defaults.baseURL}/documents/${docId}/pdf`
}

// ── Save edited results ───────────────────────────────────────────────────────
export async function updateResults(docId, fields) {
  const { data } = await api.patch(`/documents/${docId}/results`, { fields })
  return data
}

// ── Stats (Dashboard) ─────────────────────────────────────────────────────────
/**
 * Get global platform statistics.
 * @returns {{ total_documents, success_rate, avg_processing_time, processing_count, by_type }}
 */
export async function getStats() {
  const { data } = await api.get('/stats')
  return data
}
