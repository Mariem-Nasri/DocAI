import api from './api'

export async function getNotifications() {
  const { data } = await api.get('/notifications')
  return data
}

export async function getUnreadCount() {
  const { data } = await api.get('/notifications/unread')
  return data
}

export async function markRead(id) {
  const { data } = await api.post(`/notifications/${id}/read`)
  return data
}

export async function markAllRead() {
  const { data } = await api.post('/notifications/read-all')
  return data
}
