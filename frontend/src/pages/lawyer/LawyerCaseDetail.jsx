import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Building2,
  CalendarClock,
  FileText,
  Gavel,
  MessageSquareText,
  Pencil,
  Scale,
  User,
} from "lucide-react";
import {
  CASE_STATUS_LABELS,
  DOCUMENT_STATUS_LABELS,
  HEARING_STATUS_LABELS,
  URGENCY_LABELS,
  URGENCY_OPTIONS,
  formatDhakaDate,
  formatDhakaDateTime,
  formatFileSize,
  getCase,
  getCaseDocuments,
  getCaseHearings,
  getCaseUpdates,
  listReferenceCourts,
  updateCase,
} from "../../api/cases";
import { useAuth } from "../../auth/AuthContext";
import "./lawyerCases.css";

const TABS = [
  { key: "hearings", label: "Hearings", Icon: Gavel },
  { key: "documents", label: "Documents", Icon: FileText },
  { key: "updates", label: "Updates", Icon: MessageSquareText },
];

function firstFieldError(errObj, key) {
  const val = errObj?.[key];
  if (Array.isArray(val) && val.length) return String(val[0]);
  if (typeof val === "string") return val;
  return "";
}

export default function LawyerCaseDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const [tab, setTab] = useState("hearings");
  const [caseData, setCaseData] = useState(null);
  const [courts, setCourts] = useState([]);
  const [hearings, setHearings] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [updates, setUpdates] = useState([]);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [fieldErrors, setFieldErrors] = useState({});
  const [form, setForm] = useState({
    title: "",
    category: "",
    court_id: "",
    urgency: "regular",
    narrative: "",
  });

  const syncForm = (c) => {
    setForm({
      title: c.title || "",
      category: c.category || "",
      court_id: c.court_id ? String(c.court_id) : "",
      urgency: c.urgency || "regular",
      narrative: c.narrative || "",
    });
  };

  const load = useCallback(async () => {
    setLoading(true);
    setNotFound(false);
    setError("");
    try {
      const [detail, h, d, u, courtList] = await Promise.all([
        getCase(id),
        getCaseHearings(id),
        getCaseDocuments(id),
        getCaseUpdates(id),
        listReferenceCourts().catch(() => []),
      ]);
      setCaseData(detail);
      syncForm(detail);
      setHearings(h);
      setDocuments(d);
      setUpdates(u);
      setCourts(courtList);
    } catch (err) {
      if (err.response?.status === 404) {
        setNotFound(true);
      } else {
        setError(err.response?.data?.detail || "Could not load case details.");
      }
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    setSuccess("");
    setFieldErrors({});
    try {
      const updated = await updateCase(id, {
        title: form.title.trim(),
        category: form.category.trim(),
        court_id: form.court_id ? Number(form.court_id) : null,
        urgency: form.urgency,
        narrative: form.narrative.trim() || null,
      });
      setCaseData(updated);
      syncForm(updated);
      setEditing(false);
      setSuccess("Case details updated.");
    } catch (err) {
      const data = err.response?.data;
      if (data && typeof data === "object" && !Array.isArray(data)) {
        setFieldErrors(data);
        setError(data.detail ? String(data.detail) : "Please review the highlighted fields.");
      } else {
        setError("Could not update case. Please try again.");
      }
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return (
      <main className="lc-page">
        <Link to="/lawyer/cases" className="lc-back">
          <ArrowLeft size={16} /> Back to Cases
        </Link>
        <div className="lc-state">
          <p style={{ margin: 0 }}>Loading case...</p>
        </div>
      </main>
    );
  }

  if (notFound) {
    return (
      <main className="lc-page">
        <div className="lc-state">
          <Scale size={36} color="#f59e0b" />
          <h2>Case not found</h2>
          <p>This case does not exist or you do not have access to it.</p>
          <Link to="/lawyer/cases" className="lc-btn lc-btn-primary">
            <ArrowLeft size={16} /> Back to Cases
          </Link>
        </div>
      </main>
    );
  }

  const now = Date.now();
  const counts = {
    hearings: hearings.length,
    documents: documents.length,
    updates: updates.length,
  };

  return (
    <main className="lc-page">
      <Link to="/lawyer/cases" className="lc-back">
        <ArrowLeft size={16} /> Back to Cases
      </Link>

      {error && (
        <div role="alert" className="lc-alert">
          <span>{error}</span>
        </div>
      )}
      {success && (
        <div role="status" className="lc-success">
          {success}
        </div>
      )}

      {caseData && (
        <>
          <section className="lc-panel">
            <div className="lc-card-top">
              <div>
                <div className="lc-case-no">{caseData.case_no}</div>
                <h1>{caseData.title}</h1>
              </div>
              <div className="lc-badges">
                {caseData.urgency && caseData.urgency !== "regular" && (
                  <span className={`lc-badge lc-badge--${caseData.urgency}`}>
                    {URGENCY_LABELS[caseData.urgency] || caseData.urgency}
                  </span>
                )}
                <span className={`lc-badge lc-badge--${caseData.status}`}>
                  {CASE_STATUS_LABELS[caseData.status] || caseData.status}
                </span>
                {/* Lawyers who are only team members can view the case but not edit it. */}
                {!editing && user?.id === caseData.lawyer_id && (
                  <button
                    type="button"
                    className="lc-btn"
                    onClick={() => {
                      setSuccess("");
                      setError("");
                      setFieldErrors({});
                      syncForm(caseData);
                      setEditing(true);
                    }}
                  >
                    <Pencil size={14} /> Edit details
                  </button>
                )}
              </div>
            </div>

            <div className="lc-meta-grid">
              <div className="lc-meta-item">
                <User size={15} />
                <span>
                  Client: <strong>{caseData.client_name || "—"}</strong>
                </span>
              </div>
              <div className="lc-meta-item">
                <Building2 size={15} />
                <span>
                  Court: <strong>{caseData.court_name || "Not assigned"}</strong>
                </span>
              </div>
              <div className="lc-meta-item">
                <CalendarClock size={15} />
                <span>
                  Next hearing:{" "}
                  <strong>
                    {caseData.next_hearing_at
                      ? `${formatDhakaDateTime(caseData.next_hearing_at)} (BST)`
                      : "Not scheduled"}
                  </strong>
                </span>
              </div>
              <div className="lc-meta-item">
                <Scale size={15} />
                <span>
                  Category: <strong>{caseData.category || "—"}</strong>
                </span>
              </div>
            </div>

            {!editing && caseData.narrative && (
              <p style={{ margin: "16px 0 0", color: "#cbd5e1", fontSize: 14, lineHeight: 1.65 }}>
                {caseData.narrative}
              </p>
            )}

            {editing && (
              <form
                onSubmit={handleSave}
                style={{ marginTop: 18, paddingTop: 18, borderTop: "1px solid var(--line)" }}
              >
                <div className="lc-form-grid">
                  <div className="lc-field lc-field--full">
                    <label className="lc-label" htmlFor="edit-title">Title</label>
                    <input
                      id="edit-title"
                      type="text"
                      className="lc-input"
                      value={form.title}
                      onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
                      required
                    />
                    {firstFieldError(fieldErrors, "title") && (
                      <span className="lc-field-error">{firstFieldError(fieldErrors, "title")}</span>
                    )}
                  </div>

                  <div className="lc-field">
                    <label className="lc-label" htmlFor="edit-category">Category</label>
                    <input
                      id="edit-category"
                      type="text"
                      className="lc-input"
                      value={form.category}
                      onChange={(e) => setForm((p) => ({ ...p, category: e.target.value }))}
                      required
                    />
                    {firstFieldError(fieldErrors, "category") && (
                      <span className="lc-field-error">{firstFieldError(fieldErrors, "category")}</span>
                    )}
                  </div>

                  <div className="lc-field">
                    <label className="lc-label" htmlFor="edit-urgency">Urgency</label>
                    <select
                      id="edit-urgency"
                      className="lc-select"
                      value={form.urgency}
                      onChange={(e) => setForm((p) => ({ ...p, urgency: e.target.value }))}
                    >
                      {URGENCY_OPTIONS.map((opt) => (
                        <option key={opt.value} value={opt.value}>
                          {opt.label}
                        </option>
                      ))}
                    </select>
                    {firstFieldError(fieldErrors, "urgency") && (
                      <span className="lc-field-error">{firstFieldError(fieldErrors, "urgency")}</span>
                    )}
                  </div>

                  <div className="lc-field lc-field--full">
                    <label className="lc-label" htmlFor="edit-court">Court</label>
                    <select
                      id="edit-court"
                      className="lc-select"
                      value={form.court_id}
                      onChange={(e) => setForm((p) => ({ ...p, court_id: e.target.value }))}
                    >
                      <option value="">Not assigned</option>
                      {courts.map((ct) => (
                        <option key={ct.id} value={ct.id}>
                          {ct.name}
                        </option>
                      ))}
                    </select>
                    {firstFieldError(fieldErrors, "court_id") && (
                      <span className="lc-field-error">{firstFieldError(fieldErrors, "court_id")}</span>
                    )}
                  </div>

                  <div className="lc-field lc-field--full">
                    <label className="lc-label" htmlFor="edit-narrative">Narrative</label>
                    <textarea
                      id="edit-narrative"
                      className="lc-textarea"
                      value={form.narrative}
                      onChange={(e) => setForm((p) => ({ ...p, narrative: e.target.value }))}
                    />
                    {firstFieldError(fieldErrors, "narrative") && (
                      <span className="lc-field-error">{firstFieldError(fieldErrors, "narrative")}</span>
                    )}
                  </div>
                </div>

                <div className="lc-actions">
                  <button
                    type="button"
                    className="lc-btn"
                    onClick={() => {
                      syncForm(caseData);
                      setError("");
                      setFieldErrors({});
                      setEditing(false);
                    }}
                    disabled={saving}
                  >
                    Cancel
                  </button>
                  <button type="submit" className="lc-btn lc-btn-primary" disabled={saving}>
                    {saving ? "Saving..." : "Save changes"}
                  </button>
                </div>
              </form>
            )}
          </section>

          <div className="lc-tabs" role="tablist" aria-label="Case sections">
            {TABS.map(({ key, label, Icon }) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                className={`lc-tab ${tab === key ? "lc-tab--active" : ""}`}
                onClick={() => setTab(key)}
              >
                <Icon size={16} />
                {label}
                <span className="lc-tab-count">{counts[key]}</span>
              </button>
            ))}
          </div>

          {tab === "hearings" && (
            <section role="tabpanel" aria-label="Hearings">
              {hearings.length === 0 ? (
                <div className="lc-state">
                  <Gavel size={28} color="#8fa1c2" />
                  <h3>No hearings scheduled</h3>
                  <p>No hearings have been added to this case yet.</p>
                </div>
              ) : (
                <div className="lc-timeline">
                  {hearings.map((h) => {
                    const upcoming =
                      h.status === "scheduled" && new Date(h.hearing_at).getTime() >= now;
                    return (
                      <article
                        key={h.id}
                        className={`lc-timeline-item ${upcoming ? "lc-timeline-item--upcoming" : ""}`}
                      >
                        <div className="lc-card-top">
                          <strong style={{ color: "var(--tx)" }}>
                            {formatDhakaDateTime(h.hearing_at)} (BST)
                          </strong>
                          <div className="lc-badges">
                            {upcoming && (
                              <span className="lc-badge lc-badge--in_progress">Upcoming</span>
                            )}
                            <span className={`lc-badge lc-badge--${h.status}`}>
                              {HEARING_STATUS_LABELS[h.status] || h.status}
                            </span>
                          </div>
                        </div>
                        <p style={{ margin: "8px 0 0", color: "#cbd5e1", fontSize: 14 }}>
                          {h.purpose || "Court hearing"}
                        </p>
                        {h.outcome && (
                          <p style={{ margin: "8px 0 0", color: "#93c5fd", fontSize: 13 }}>
                            <strong>Outcome:</strong> {h.outcome}
                          </p>
                        )}
                      </article>
                    );
                  })}
                </div>
              )}
            </section>
          )}

          {tab === "documents" && (
            <section role="tabpanel" aria-label="Documents">
              {documents.length === 0 ? (
                <div className="lc-state">
                  <FileText size={28} color="#8fa1c2" />
                  <h3>No documents uploaded</h3>
                  <p>No documents have been added to this case yet.</p>
                </div>
              ) : (
                <div className="lc-table-wrap">
                  <table className="lc-table">
                    <thead>
                      <tr>
                        <th>Document</th>
                        <th>Type</th>
                        <th>Status</th>
                        <th>Uploaded</th>
                      </tr>
                    </thead>
                    <tbody>
                      {documents.map((doc) => (
                        <tr key={doc.id}>
                          <td>
                            <strong style={{ color: "var(--tx)" }}>{doc.title}</strong>
                            <div style={{ fontSize: 12, color: "var(--mut)" }}>
                              {formatFileSize(doc.size_bytes)}
                              {doc.page_count ? ` · ${doc.page_count} pages` : ""}
                            </div>
                          </td>
                          <td>{doc.category || "—"}</td>
                          <td>
                            <span className={`lc-badge lc-badge--${doc.status}`}>
                              {DOCUMENT_STATUS_LABELS[doc.status] || doc.status}
                            </span>
                          </td>
                          <td style={{ whiteSpace: "nowrap" }}>
                            {formatDhakaDate(doc.uploaded_at)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {tab === "updates" && (
            <section role="tabpanel" aria-label="Updates">
              {updates.length === 0 ? (
                <div className="lc-state">
                  <MessageSquareText size={28} color="#8fa1c2" />
                  <h3>No timeline updates</h3>
                  <p>No updates have been posted to this case yet.</p>
                </div>
              ) : (
                <div className="lc-timeline">
                  {updates.map((upd) => (
                    <article key={upd.id} className="lc-timeline-item">
                      <div className="lc-card-top">
                        <small style={{ color: "var(--mut)" }}>
                          {formatDhakaDateTime(upd.created_at)} (BST)
                        </small>
                        <span className="lc-badge">
                          {upd.is_client_visible ? "Client-visible" : "Internal"}
                        </span>
                      </div>
                      <p style={{ margin: "8px 0 0", color: "var(--tx)", fontSize: 14 }}>
                        {upd.message}
                      </p>
                    </article>
                  ))}
                </div>
              )}
            </section>
          )}
        </>
      )}
    </main>
  );
}
