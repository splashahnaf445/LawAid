import { apiFetch } from './http'

export const getDashboard = () => apiFetch('/api/admin/dashboard/')
export const getClients = (params) => apiFetch(`/api/admin/clients/?${new URLSearchParams(params)}`)
export const getClient = (id) => apiFetch(`/api/admin/clients/${id}/`)
export const clientAction = (id, action, reason) =>
  apiFetch(`/api/admin/clients/${id}/${action}/`, { method: 'POST', body: { reason } })
export const getVerificationStats = () => apiFetch('/api/admin/verification-stats/')
export const getVerificationQueue = (status) =>
  apiFetch(`/api/lawyers/verification/queue/?status=${status}`)