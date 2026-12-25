import { useCallback, useEffect, useMemo, useState } from "react";
import { Bell, CalendarDays, CreditCard, Gavel, CheckCheck, RefreshCw } from "lucide-react";
import { getNotifications, markAllNotificationsRead, markNotificationRead } from "../../api/notifications";

const FILTERS = ["all", "unread", "appointments", "hearings", "payments"];
const categoryFor = (item) => {
  const kind = (item.kind || "").toLowerCase();
  if (kind.includes("hearing")) return "hearings";
  if (kind.includes("payment")) return "payments";
  return "appointments";
};
const IconFor = ({ item }) => {
  const category = categoryFor(item);
  if (category === "hearings") return <Gavel size={19} />;
  if (category === "payments") return <CreditCard size={19} />;
  return <CalendarDays size={19} />;
};
const dateLabel = (value) => value ? new Date(value).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "";

export default function Notifications() {
  const [items, setItems] = useState([]);
  const [filter, setFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");
  const [nextPage, setNextPage] = useState(null);

  const load = useCallback(async () => {
    setError("");
    try {
      const data = await getNotifications();
      setItems(data.results);
      setNextPage(data.next ? 2 : null);
    } catch (err) {
      setError(err.response?.data?.detail || "Could not load notifications. Please try again.");
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const loadMore = async () => {
    setBusy("more");
    try {
      const data = await getNotifications({ page: nextPage });
      // new arrivals shift pages, so skip rows already shown
      setItems((current) => [...current, ...data.results.filter((n) => !current.some((c) => c.id === n.id))]);
      setNextPage(data.next ? nextPage + 1 : null);
    } catch { setError("Could not load more notifications."); }
    finally { setBusy(""); }
  };

  const visible = useMemo(() => items.filter((item) => {
    if (filter === "unread") return !item.is_read && !item.read_at && item.status !== "read";
    return filter === "all" || categoryFor(item) === filter;
  }), [items, filter]);
  const unread = items.filter((item) => !item.is_read && !item.read_at && item.status !== "read").length;

  const markRead = async (item) => {
    setBusy(item.id);
    try {
      const updated = await markNotificationRead(item.id);
      setItems((current) => current.map((n) => n.id === item.id ? updated : n));
      window.dispatchEvent(new Event("lawAid:notifications-updated"));
    } catch (err) { setError(err.response?.data?.detail || "Could not update this notification."); }
    finally { setBusy(""); }
  };

  const markAllRead = async () => {
    setBusy("all");
    try {
      await markAllNotificationsRead();
      setItems((current) => current.map((n) => ({ ...n, is_read: true, status: n.status === "failed" ? n.status : "read", read_at: n.read_at || new Date().toISOString() })));
      window.dispatchEvent(new Event("lawAid:notifications-updated"));
    } catch (err) { setError(err.response?.data?.detail || "Could not mark notifications as read."); }
    finally { setBusy(""); }
  };

  return <main style={{ maxWidth: 1050, margin: "0 auto", padding: "42px 22px", minHeight: 520 }}>
    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 16, flexWrap: "wrap" }}>
      <div><p style={{ color: "#64748b", margin: 0 }}>CLIENT PORTAL</p><h1 style={{ margin: "5px 0", color: "#14213d" }}>Notifications</h1><p style={{ color: "#64748b", marginTop: 4 }}>Appointment, court hearing and payment reminders.</p></div>
      <div style={{ display: "flex", gap: 10 }}>
        <button onClick={load} disabled={loading} style={buttonStyle}><RefreshCw size={15} /> Refresh</button>
        <button onClick={markAllRead} disabled={!unread || busy !== ""} style={{ ...buttonStyle, background: "#14213d", color: "#fff" }}><CheckCheck size={15} /> Mark all read</button>
      </div>
    </div>

    <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "24px 0 16px" }}>
      {FILTERS.map((value) => <button key={value} onClick={() => setFilter(value)} style={{ ...filterStyle, ...(filter === value ? activeFilterStyle : {}) }}>{value[0].toUpperCase() + value.slice(1)}{value === "unread" ? ` (${unread})` : ""}</button>)}
    </div>
    {error && <div role="alert" style={{ padding: 12, borderRadius: 9, background: "#fee2e2", color: "#991b1b", marginBottom: 14 }}>{error}</div>}
    {loading ? <p style={{ color: "#64748b" }}>Loading notifications…</p> : visible.length === 0 ? <div style={{ textAlign: "center", background: "#fff", border: "1px solid #e2e8f0", borderRadius: 14, padding: "54px 20px" }}><Bell size={30} color="#94a3b8" /><h3 style={{ color: "#14213d" }}>You're all caught up</h3><p style={{ color: "#64748b" }}>There are no notifications in this view.</p></div> : <div style={{ display: "grid", gap: 12 }}>
      {visible.map((item) => {
        const isRead = Boolean(item.is_read || item.read_at || item.status === "read");
        return <article key={item.id} style={{ display: "flex", alignItems: "flex-start", gap: 14, padding: 18, border: "1px solid #e2e8f0", borderRadius: 13, background: isRead ? "#fff" : "#fffbeb", boxShadow: "0 2px 8px #0f172a08" }}>
          <div style={{ width: 40, height: 40, flexShrink: 0, display: "grid", placeItems: "center", borderRadius: 11, background: "#e2e8f0", color: "#14213d" }}><IconFor item={item} /></div>
          <div style={{ flex: 1, minWidth: 0 }}><div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}><strong style={{ color: "#14213d" }}>{item.title}</strong>{!isRead && <span style={{ width: 8, height: 8, borderRadius: 10, background: "#d97706" }} />}</div>
            {item.body && <p style={{ color: "#475569", margin: "6px 0" }}>{item.body}</p>}
            <small>{dateLabel(item.created_at || item.scheduled_for)}</small>
          </div>
          {!isRead && <button disabled={busy !== ""} onClick={() => markRead(item)} style={buttonStyle}>{busy === item.id ? "Saving…" : "Mark read"}</button>}
        </article>;
      })}
    </div>}
    {!loading && nextPage && <button onClick={loadMore} disabled={busy !== ""} style={{ ...buttonStyle, marginTop: 16 }}>{busy === "more" ? "Loading…" : "Load more"}</button>}
  </main>;
}

const buttonStyle = { display: "inline-flex", alignItems: "center", gap: 7, border: "1px solid #cbd5e1", borderRadius: 8, padding: "8px 12px", background: "#fff", color: "#14213d", cursor: "pointer", font: "inherit", fontSize: 13 };
const filterStyle = { ...buttonStyle, borderRadius: 99, textTransform: "capitalize" };
const activeFilterStyle = { background: "#14213d", color: "#fff", borderColor: "#14213d" };
