import { apiFetch } from './http'

export const getDashboard = () => apiFetch('/api/admin/dashboard/')