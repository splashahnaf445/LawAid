import { useCallback, useEffect, useRef, useState } from 'react';
import { useAuth } from '../../auth/AuthContext';
import {
  connectConversation,
  downloadAttachment,
  listConversations,
  listMessages,
  sendMessage,
} from '../../api/messages';
import { extractApiError } from '../../api/slots';

const POLL_MS = 4000;
const LIVE_SYNC_MS = 30000; // safety net while the socket is live
const MAX_LENGTH = 4000; // same limits as the API
const FILE_TYPES = ['.pdf', '.jpg', '.jpeg', '.png', '.docx'];
const MAX_FILE_MB = 10;
const FILE_HINT = `PDF, JPG, PNG or DOCX, up to ${MAX_FILE_MB} MB`;

const timeFormatter = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Dhaka',
  day: '2-digit',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
  hour12: true,
});
const formatTime = (iso) => (iso ? timeFormatter.format(new Date(iso)) : '');

const previewOf = (message) =>
  message ? message.body || message.attachment_name || 'Attachment' : 'No messages yet';

/** Add new messages, dropping duplicates (a sent message also comes back from the socket and polling). */
function mergeMessages(current, incoming) {
  if (incoming.length === 0) return current;
  const byId = new Map(current.map((m) => [m.id, m]));
  incoming.forEach((m) => byId.set(m.id, m));
  return [...byId.values()].sort(
    (a, b) => new Date(a.sent_at) - new Date(b.sent_at) || a.id.localeCompare(b.id)
  );
}

/** Run `task` now and then every `interval` ms, never overlapping; paused while the page is hidden. */
function usePolling(task, interval = POLL_MS) {
  useEffect(() => {
    let stopped = false;
    let running = false;
    let timer = null;

    const tick = async () => {
      window.clearTimeout(timer);
      if (stopped || running || document.hidden) return;
      running = true;
      await task();
      running = false;
      if (!stopped && !document.hidden) timer = window.setTimeout(tick, interval);
    };
    const onVisibility = () => (document.hidden ? window.clearTimeout(timer) : tick());

    tick();
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [task, interval]);
}

function ErrorBox({ children }) {
  return (
    <div
      role="alert"
      className="portal-card"
      style={{ borderColor: 'var(--r)', color: 'var(--r)', padding: 12, marginBottom: 12, fontWeight: 500 }}
    >
      {children}
    </div>
  );
}

/** Mounted with key={conversation.id}, so all state here belongs to one conversation. */
function ChatWindow({ conversation, userId, onActivity }) {
  const [messages, setMessages] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [pollError, setPollError] = useState('');
  const [sendError, setSendError] = useState('');
  const [live, setLive] = useState(false);
  const [file, setFile] = useState(null);
  const fileInput = useRef(null);
  // Last message received over REST. Messages we sent or got from the socket must not move
  // it: something slightly earlier may exist that we have not fetched yet.
  const cursor = useRef(null);
  const scrollBox = useRef(null);

  const poll = useCallback(async () => {
    try {
      const incoming = await listMessages(conversation.id, cursor.current);
      if (incoming.length) {
        cursor.current = incoming[incoming.length - 1].id;
        setMessages((current) => mergeMessages(current, incoming));
        onActivity();
      }
      setLoaded(true);
      setPollError('');
    } catch (err) {
      setPollError(extractApiError(err, 'Could not load messages.'));
    }
  }, [conversation.id, onActivity]);
  // Also runs at once whenever `live` changes, which fetches what was missed while offline.
  usePolling(poll, live ? LIVE_SYNC_MS : POLL_MS);

  useEffect(
    () =>
      connectConversation(conversation.id, {
        onLive: setLive,
        onMessage: (message) => {
          setMessages((current) => mergeMessages(current, [message]));
          // Fetching it marks it as read, so only do that while the page is visible.
          if (!document.hidden) poll();
        },
      }),
    [conversation.id, poll]
  );

  useEffect(() => {
    const box = scrollBox.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [messages.length]);

  async function handleSend(event) {
    event.preventDefault();
    const body = draft.trim();
    if ((!body && !file) || sending) return;
    setSending(true);
    setSendError('');
    try {
      const sent = await sendMessage(conversation.id, body, file);
      setMessages((current) => mergeMessages(current, [sent]));
      setDraft('');
      setFile(null);
      onActivity();
    } catch (err) {
      setSendError(extractApiError(err, 'Your message was not sent. Please try again.'));
    } finally {
      setSending(false);
    }
  }

  function handleFile(event) {
    const [picked] = event.target.files;
    event.target.value = ''; // so the same file can be picked again
    if (!picked) return;
    const allowed = FILE_TYPES.some((type) => picked.name.toLowerCase().endsWith(type));
    if (!allowed || picked.size > MAX_FILE_MB * 1024 * 1024) {
      setSendError(`This file cannot be sent. Allowed: ${FILE_HINT}.`);
      return;
    }
    setSendError('');
    setFile(picked);
  }

  async function handleDownload(message) {
    setSendError('');
    try {
      await downloadAttachment(message);
    } catch (err) {
      setSendError(extractApiError(err, 'Could not download the file.'));
    }
  }

  function handleKeyDown(event) {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) handleSend(event);
  }

  return (
    <section className="portal-card" style={chatStyle} aria-label={`Chat with ${conversation.other_person.full_name}`}>
      <div style={headerStyle}>
        <span>{conversation.other_person.full_name}</span>
        <small role="status" style={{ color: live ? 'var(--ok)' : 'var(--mut)', whiteSpace: 'nowrap' }}>
          {live ? '● Live' : '○ Reconnecting...'}
        </small>
      </div>

      <div ref={scrollBox} style={messagesStyle} aria-live="polite">
        {!loaded && !pollError && <p>Loading messages...</p>}
        {loaded && messages.length === 0 && <p>No messages yet. Write the first one below.</p>}
        {messages.map((message) => {
          const mine = message.sender_id === userId;
          return (
            <div key={message.id} style={{ ...bubbleStyle, ...(mine ? mineStyle : theirsStyle) }}>
              {message.body && <div>{message.body}</div>}
              {message.attachment_url && (
                <button
                  type="button"
                  style={chipStyle}
                  title="Download"
                  onClick={() => handleDownload(message)}
                >
                  📎 {message.attachment_name || 'Attachment'}
                </button>
              )}
              <small style={{ color: mine ? '#fff' : 'var(--mut)' }}>{formatTime(message.sent_at)}</small>
            </div>
          );
        })}
      </div>

      {pollError && <ErrorBox>{pollError}</ErrorBox>}
      {sendError && <ErrorBox>{sendError}</ErrorBox>}
      <div style={attachRowStyle}>
        <input
          ref={fileInput}
          type="file"
          hidden
          aria-label="Attach a file"
          accept={FILE_TYPES.join(',')}
          onChange={handleFile}
        />
        <button
          type="button"
          className="btn ghost sm"
          disabled={sending}
          onClick={() => fileInput.current.click()}
        >
          Attach
        </button>
        <small style={fileNameStyle}>{file ? file.name : FILE_HINT}</small>
        {file && (
          <button
            type="button"
            className="btn ghost sm"
            aria-label="Remove file"
            disabled={sending}
            onClick={() => setFile(null)}
          >
            ✕
          </button>
        )}
      </div>
      <form onSubmit={handleSend} style={{ display: 'flex', gap: 8, alignItems: 'flex-end' }}>
        <textarea
          aria-label="Message"
          rows={2}
          maxLength={MAX_LENGTH}
          placeholder="Write a message..."
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={handleKeyDown}
          style={{ resize: 'none' }}
        />
        <button type="submit" className="btn" disabled={sending || (!draft.trim() && !file)}>
          {sending ? 'Sending...' : 'Send'}
        </button>
      </form>
    </section>
  );
}

/** Conversation list + chat window, shared by the client and lawyer pages. */
export function MessagesView({ emptyText }) {
  const { user } = useAuth();
  const [conversations, setConversations] = useState(null); // null = not loaded yet
  const [activeId, setActiveId] = useState(null);
  const [error, setError] = useState('');

  const refresh = useCallback(async () => {
    try {
      setConversations(await listConversations());
      setError('');
    } catch (err) {
      setError(extractApiError(err, 'Could not load your conversations.'));
    }
  }, []);
  usePolling(refresh);

  const active = conversations?.find((c) => c.id === activeId);

  return (
    <>
      {error && <ErrorBox>{error}</ErrorBox>}
      {conversations === null && !error && <p>Loading conversations...</p>}
      {conversations?.length === 0 && (
        <div className="portal-card" style={{ fontWeight: 400, color: 'var(--mut)' }}>{emptyText}</div>
      )}
      {conversations?.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16, alignItems: 'flex-start' }}>
          <nav aria-label="Conversations" style={{ flex: '1 1 240px', display: 'grid', gap: 8 }}>
            {conversations.map((c) => (
              <button
                key={c.id}
                type="button"
                className="portal-card"
                aria-current={c.id === activeId ? 'true' : undefined}
                onClick={() => setActiveId(c.id)}
                style={{ ...itemStyle, ...(c.id === activeId ? { borderColor: 'var(--amber)' } : {}) }}
              >
                <span style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}>
                  <span>{c.other_person.full_name}</span>
                  {c.unread_count > 0 && c.id !== activeId && (
                    <span className="pill" aria-label={`${c.unread_count} unread`}>{c.unread_count}</span>
                  )}
                </span>
                <small style={previewStyle}>{previewOf(c.last_message)}</small>
                <small style={{ fontWeight: 400 }}>{formatTime(c.last_message_at)}</small>
              </button>
            ))}
          </nav>
          {active ? (
            <ChatWindow key={active.id} conversation={active} userId={user.id} onActivity={refresh} />
          ) : (
            <div className="portal-card" style={{ ...chatStyle, justifyContent: 'center', textAlign: 'center' }}>
              <p>Select a conversation to read and send messages.</p>
            </div>
          )}
        </div>
      )}
    </>
  );
}

export default function Messages() {
  return (
    <main className="portal">
      <h1 style={{ margin: 0 }}>Messages</h1>
      <p style={{ marginTop: 6, marginBottom: 20 }}>Chat with the lawyers of your confirmed appointments.</p>
      <MessagesView emptyText="No conversations yet. A chat opens here once a lawyer has confirmed your appointment." />
    </main>
  );
}

const chatStyle = { flex: '3 1 340px', minWidth: 0, display: 'flex', flexDirection: 'column', height: 540, padding: 16 };
const headerStyle = { display: 'flex', justifyContent: 'space-between', gap: 8, paddingBottom: 12, borderBottom: '1px solid var(--line)' };
const attachRowStyle = { display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 };
const fileNameStyle = { minWidth: 0, fontWeight: 400, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' };
const chipStyle = { display: 'block', maxWidth: '100%', margin: '4px 0', padding: '6px 10px', border: '1px solid currentColor', borderRadius: 999, background: 'transparent', color: 'inherit', font: 'inherit', textAlign: 'left', overflowWrap: 'anywhere', cursor: 'pointer' };
const messagesStyle = { flex: 1, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 8, padding: '12px 0' };
const bubbleStyle = { maxWidth: '75%', padding: '8px 12px', borderRadius: 12, fontWeight: 400, whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' };
const mineStyle = { alignSelf: 'flex-end', background: 'var(--amb2)', color: '#fff' };
const theirsStyle = { alignSelf: 'flex-start', background: 'var(--bg)', border: '1px solid var(--line)' };
const itemStyle = { display: 'block', width: '100%', minWidth: 0, padding: 14, textAlign: 'left', font: 'inherit', fontWeight: 600, color: 'inherit', cursor: 'pointer' };
const previewStyle = { display: 'block', marginTop: 4, fontWeight: 400, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' };
