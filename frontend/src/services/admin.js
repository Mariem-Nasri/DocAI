import api from './api'

export async function getAdminStats() {
  const { data } = await api.get('/admin/stats')
  return data
}

export async function getAdminUsers() {
  const { data } = await api.get('/admin/users')
  return data
}

export async function getPendingUsers() {
  const { data } = await api.get('/admin/users/pending')
  return data
}

export async function createUser(payload) {
  const { data } = await api.post('/admin/users', payload)
  return data
}

export async function updateUserRole(email, role) {
  const { data } = await api.patch(`/admin/users/${encodeURIComponent(email)}/role`, { role })
  return data
}

export async function deleteUser(email) {
  const { data } = await api.delete(`/admin/users/${encodeURIComponent(email)}`)
  return data
}

export async function approveUser(email) {
  const { data } = await api.post(`/admin/users/${encodeURIComponent(email)}/approve`)
  return data
}

export async function rejectUser(email) {
  const { data } = await api.post(`/admin/users/${encodeURIComponent(email)}/reject`)
  return data
}

export async function getAdminDocuments(params = {}) {
  const { data } = await api.get('/admin/documents', { params })
  return data
}

export async function adminDeleteDocument(docId) {
  const { data } = await api.delete(`/admin/documents/${docId}`)
  return data
}

export async function getActivityLog(limit = 50) {
  const { data } = await api.get('/admin/activity', { params: { limit } })
  return data
}

export async function getEmailSettings() {
  const { data } = await api.get('/admin/settings/email')
  return data
}

export async function saveEmailSettings(payload) {
  const { data } = await api.post('/admin/settings/email', payload)
  return data
}

export async function testEmail() {
  const { data } = await api.post('/admin/settings/email/test')
  return data
}
