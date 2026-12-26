/**
 * Client-lawyer messaging API (SYS-85; live socket and attachments SYS-32).
 * Uses Saker's authenticated axios client (baseURL defaults to /api).
 */
import { api, refreshSession } from './client';
import { getAccessToken } from '../auth/tokenStore';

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

/** Send text, a file, or both. */
export async function sendMessage(conversationId, body, file) {
  let payload = { body };
  if (file) {
    payload = new FormData();
    payload.append('file', file);
    if (body) payload.append('body', body);
  }
  const { data } = await api.post(`/v1/conversations/${conversationId}/messages/`, payload);
  return data;
}

/** Fetch an attachment with the user's token and hand it to the browser as a download. */
export async function downloadAttachment(message) {
  let blob;
  try {
    const { data } = await api.get(
      `/v1/conversations/${message.conversation_id}/messages/${message.id}/attachment/`,
      { responseType: 'blob' }
    );
    blob = data;
  } catch (err) {
    // The error body arrives as a blob too; turn it back into JSON for extractApiError.
    if (err.response?.data instanceof Blob) {
      err.response.data = await err.response.data.text().then(JSON.parse).catch(() => null);
    }
    throw err;
  }
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = message.attachment_name;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

const RETRY_MIN_MS = 1000;
const RETRY_MAX_MS = 15000;
const CLOSE_UNAUTHENTICATED = 4401;
const CLOSE_FORBIDDEN = 4403;

/**
 * Keep a WebSocket open for one conversation, reconnecting until the returned function is
 * called. `onLive(true)` means every message saved from now on will be pushed; anything
 * older has to be fetched with listMessages.
 */
export function connectConversation(conversationId, { onLive, onMessage }) {
  // Same host as the API: the page's own host in development (Vite proxies /ws).
  const url = new URL(`/ws/conversations/${conversationId}/`, new URL(api.defaults.baseURL, window.location.href));
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';

  let socket;
  let timer;
  let failures = 0;
  let stopped = false;

  function open() {
    if (stopped) return;
    socket = new WebSocket(url);
    socket.onopen = () => socket.send(JSON.stringify({ type: 'auth', token: getAccessToken() }));
    socket.onmessage = (event) => {
      if (stopped) return;
      const data = JSON.parse(event.data);
      if (data.type === 'ready') {
        failures = 0;
        onLive(true);
      } else if (data.type === 'message') {
        onMessage(data.message);
      }
    };
    socket.onclose = async ({ code }) => {
      if (stopped) return;
      onLive(false);
      if (code === CLOSE_FORBIDDEN) return;
      const delay = Math.min(RETRY_MIN_MS * 2 ** failures, RETRY_MAX_MS);
      failures += 1;
      // The access token lives 15 minutes, and the server closes the socket when it expires.
      if (code === CLOSE_UNAUTHENTICATED) await refreshSession().catch(() => {});
      timer = window.setTimeout(open, delay);
    };
  }

  open();
  return () => {
    stopped = true;
    window.clearTimeout(timer);
    socket.close();
  };
}
