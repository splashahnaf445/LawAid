import { api } from "./client";

const BASE = "/v1/notifications/";

export async function getNotifications(params = {}) {
  const response = await api.get(BASE, { params });
  return response.data;
}

export async function getUnreadCount() {
  const response = await api.get(`${BASE}unread-count/`);
  return response.data.unread_count ?? 0;
}

export async function markNotificationRead(id) {
  const response = await api.post(`${BASE}${id}/read/`);
  return response.data;
}

export async function markAllNotificationsRead() {
  const response = await api.post(`${BASE}read-all/`);
  return response.data;
}
