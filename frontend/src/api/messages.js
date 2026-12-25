/**
 * Client-lawyer messaging API (SYS-85). The pages poll; real-time delivery is SYS-32.
 * Uses Saker's authenticated axios client (baseURL defaults to /api).
 */
import { api } from './client';

export async function listConversations() {
  const { data } = await api.get('/v1/conversations/');
  return data;
}

/** Oldest first. With `after` (a message id), only newer messages are returned. */
export async function listMessages(conversationId, after) {
  const { data } = await api.get(`/v1/conversations/${conversationId}/messages/`, {
    params: after ? { after } : {},
  });
  return data;
}

export async function sendMessage(conversationId, body) {
  const { data } = await api.post(`/v1/conversations/${conversationId}/messages/`, { body });
  return data;
}
