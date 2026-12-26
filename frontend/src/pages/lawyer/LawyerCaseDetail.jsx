import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Building2,
  Check,
  CalendarClock,
  FileText,
  Gavel,
  MessageSquareText,
  Pencil,
  Plus,
  RefreshCw,
  Scale,
  Upload,
  User,
  X,
} from "lucide-react";
import {
  CASE_STATUS_LABELS,
  CASE_STATUS_OPTIONS,
  DOCUMENT_STATUS_LABELS,
  HEARING_STATUS_LABELS,
  URGENCY_LABELS,
  URGENCY_OPTIONS,
  changeCaseStatus,
  createCaseUpdate,
  createHearing,
  formatDhakaDate,
  formatDhakaDateTime,
  formatFileSize,
  fromDhakaInputValue,
  getCase,
  getCaseDocuments,
  getCaseHearings,
  getCaseUpdates,
  listReferenceCourts,
  reviewCaseDocument,
  toDhakaInputValue,
  updateCase,
  updateHearing,
} from "../../api/cases";
import { useAuth } from "../../auth/AuthContext";
import { DocumentDownloadButton, DocumentUploadForm } from "../client/CaseDetail";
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

const HEARING_TEXT_FIELDS = ["courtroom", "bench", "purpose", "outcome"];

/** Add form when `hearing` is null, otherwise edit form. All times are Asia/Dhaka. */
function HearingForm({ caseId, hearing, onSaved, onCancel }) {
  const initial = {
    hearing_at: toDhakaInputValue(hearing?.hearing_at),
    status: hearing?.status || "scheduled",
    courtroom: hearing?.courtroom || "",
    bench: hearing?.bench || "",
    cause_list_item: hearing?.cause_list_item != null ? String(hearing.cause_list_item) : "",
    purpose: hearing?.purpose || "",
    outcome: hearing?.outcome || "",
  };
  const [form, setForm] = useState(initial);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const prefix = hearing ? `hearing-${hearing.id}` : "hearing-new";

  const setField = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    setFieldErrors((prev) => ({ ...prev, [key]: undefined }));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    setFieldErrors({});

    const payload = {
      hearing_at: fromDhakaInputValue(form.hearing_at),
      status: form.status,
      cause_list_item: form.cause_list_item === "" ? null : Number(form.cause_list_item),
    };
    HEARING_TEXT_FIELDS.forEach((key) => {
      payload[key] = form[key].trim() || null;
    });
    // The input has no seconds, so an untouched date must not be sent back as a change.
    if (hearing && form.hearing_at === initial.hearing_at) delete payload.hearing_at;

    try {
      if (hearing) await updateHearing(caseId, hearing.id, payload);
      else await createHearing(caseId, payload);
    } catch (err) {
      const data = err.response?.data;
      if (data && typeof data === "object" && !Array.isArray(data)) {
        setFieldErrors(data);
        setError(data.detail ? String(data.detail) : "Please review the highlighted fields.");
      } else {
        setError("Could not save the hearing. Please try again.");
      }
      setSaving(false);
      return;
    }
    await onSaved(hearing ? "Hearing updated." : "Hearing added.");
  };

  const fieldError = (key) => {
    const message = firstFieldError(fieldErrors, key);
    return message ? <span className="lc-field-error">{message}</span> : null;
  };

  const textInput = (key, label, props = {}) => (
    <div className="lc-field">
      <label className="lc-label" htmlFor={`${prefix}-${key}`}>{label}</label>
      <input
        id={`${prefix}-${key}`}
        type="text"
        className="lc-input"
        value={form[key]}
        onChange={(e) => setField(key, e.target.value)}
        {...props}
      />
      {fieldError(key)}
    </div>
  );

  return (
    <form onSubmit={handleSubmit} aria-label={hearing ? "Edit hearing" : "Add hearing"}>
      {error && (
        <div role="alert" className="lc-alert">
          <span>{error}</span>
        </div>
      )}
      <div className="lc-form-grid">
        {textInput("hearing_at", "Date and time (Bangladesh time) *", {
          type: "datetime-local",
          required: true,
        })}
        <div className="lc-field">
          <label className="lc-label" htmlFor={`${prefix}-status`}>Status</label>
          <select
            id={`${prefix}-status`}
            className="lc-select"
            value={form.status}
            onChange={(e) => setField("status", e.target.value)}
          >
            {Object.entries(HEARING_STATUS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
          {fieldError("status")}
        </div>
        {textInput("courtroom", "Courtroom", { placeholder: "e.g. Courtroom 7" })}
        {textInput("bench", "Bench", { placeholder: "e.g. Bench 07" })}
        {textInput("cause_list_item", "Cause list item", { type: "number", min: 1, step: 1 })}
        <div className="lc-field lc-field--full">
          <label className="lc-label" htmlFor={`${prefix}-purpose`}>Purpose / notes</label>
          <textarea
            id={`${prefix}-purpose`}
            className="lc-textarea lc-textarea--short"
            value={form.purpose}
            onChange={(e) => setField("purpose", e.target.value)}
          />
          {fieldError("purpose")}
        </div>
        {(form.status !== "scheduled" || form.outcome) && (
          <div className="lc-field lc-field--full">
            <label className="lc-label" htmlFor={`${prefix}-outcome`}>Outcome</label>
            <textarea
              id={`${prefix}-outcome`}
              className="lc-textarea lc-textarea--short"
              value={form.outcome}
              onChange={(e) => setField("outcome", e.target.value)}
            />
            {fieldError("outcome")}
          </div>
        )}
      </div>
      <p className="lc-form-note">Your client can see all of these details.</p>
      <div className="lc-actions">
        <button type="button" className="lc-btn" onClick={onCancel} disabled={saving}>
          Cancel
        </button>
        <button type="submit" className="lc-btn lc-btn-primary" disabled={saving}>
          {saving ? "Saving..." : hearing ? "Save hearing" : "Add hearing"}
        </button>
      </div>
    </form>
  );
}

/** Shared form for a status change (`currentStatus` set) or a plain timeline update. */
function TimelineForm({ caseId, currentStatus, onSaved, onCancel }) {
  const isStatus = Boolean(currentStatus);
  const textKey = isStatus ? "note" : "message";
  const prefix = isStatus ? "status-change" : "case-update";
  const [status, setStatus] = useState("");
  const [text, setText] = useState("");
  const [visible, setVisible] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSaving(true);
    setError("");
    setFieldErrors({});
    try {
      if (isStatus) {
        await changeCaseStatus(caseId, { status, note: text.trim(), is_client_visible: visible });
      } else {
        await createCaseUpdate(caseId, { message: text.trim(), is_client_visible: visible });
      }
    } catch (err) {
      const data = err.response?.data;
      if (data && typeof data === "object" && !Array.isArray(data)) {
        setFieldErrors(data);
        setError(data.detail ? String(data.detail) : "Please review the highlighted fields.");
      } else {
        setError("Could not save. Please try again.");
      }
      setSaving(false);
      return;
    }
    await onSaved(isStatus ? "Case status changed." : "Update posted.");
  };

  const fieldError = (key) => {
    const message = firstFieldError(fieldErrors, key);
    return message ? <span className="lc-field-error">{message}</span> : null;
  };

  let hint = "Your client will see this and get a notification.";
  if (!visible) {
    hint = isStatus
      ? "The note stays internal, but your client still sees the new status on the case."
      : "Only you and your case team will see this.";
  }

  return (
    <form onSubmit={handleSubmit} aria-label={isStatus ? "Change status" : "Add update"}>
      {error && (
        <div role="alert" className="lc-alert">
          <span>{error}</span>
        </div>
      )}
      <div className="lc-form-grid">
        {isStatus && (
          <div className="lc-field">
            <label className="lc-label" htmlFor={`${prefix}-status`}>New status *</label>
            <select
              id={`${prefix}-status`}
              className="lc-select"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              required
            >
              <option value="">Select a status</option>
              {CASE_STATUS_OPTIONS.filter((o) => o.value && o.value !== currentStatus).map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
            {fieldError("status")}
          </div>
        )}
        <div className="lc-field lc-field--full">
          <label className="lc-label" htmlFor={`${prefix}-text`}>
            {isStatus ? "Note (optional)" : "Update *"}
          </label>
          <textarea
            id={`${prefix}-text`}
            className="lc-textarea lc-textarea--short"
            value={text}
            onChange={(e) => setText(e.target.value)}
            required={!isStatus}
          />
          {fieldError(textKey)}
        </div>
      </div>
      <label className="lc-check">
        <input type="checkbox" checked={visible} onChange={(e) => setVisible(e.target.checked)} />
        Visible to client
      </label>
      {fieldError("is_client_visible")}
      <p className="lc-form-note">{hint}</p>
      <div className="lc-actions">
        <button type="button" className="lc-btn" onClick={onCancel} disabled={saving}>
          Cancel
        </button>
        <button type="submit" className="lc-btn lc-btn-primary" disabled={saving}>
          {saving ? "Saving..." : isStatus ? "Save status" : "Post update"}
        </button>
      </div>
    </form>
  );
}

/** Verify / Reject buttons for a pending document; rejecting asks for an optional reason. */
function DocumentReview({ caseId, doc, onReviewed, onError }) {
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const review = async (status) => {
    setBusy(true);
    onError("");
    try {
      const updated = await reviewCaseDocument(caseId, doc.id, {
        status,
        note: status === "rejected" ? note.trim() : "",
      });
      onReviewed(updated);
    } catch (err) {
      const data = err.response?.data;
      onError(
        firstFieldError(data, "detail") ||
          firstFieldError(data, "status") ||
          firstFieldError(data, "note") ||
          "Could not save the review. Please try again."
      );
      setBusy(false);
    }
  };

  if (rejecting) {
    return (
      <div className="lc-reject">
        <label className="lc-label" htmlFor={`reject-${doc.id}`}>
          Reason (your client will see this)
        </label>
        <textarea
          id={`reject-${doc.id}`}
          className="lc-textarea lc-textarea--short"
          maxLength={2000}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
        <div className="lc-row-actions">
          <button
            type="button"
            className="lc-btn lc-btn-small lc-btn-danger"
            onClick={() => review("rejected")}
            disabled={busy}
          >
            {busy ? "Saving..." : "Reject document"}
          </button>
          <button
            type="button"
            className="lc-btn lc-btn-small"
            onClick={() => setRejecting(false)}
            disabled={busy}
          >
            Cancel
          </button>
        </div>
      </div>
    );
  }

  return (
    <>
      <button
        type="button"
        className="lc-btn lc-btn-small"
        onClick={() => review("verified")}
        disabled={busy}
        aria-label={`Verify ${doc.title}`}
      >
        <Check size={14} /> Verify
      </button>
      <button
        type="button"
        className="lc-btn lc-btn-small"
        onClick={() => setRejecting(true)}
        disabled={busy}
        aria-label={`Reject ${doc.title}`}
      >
        <X size={14} /> Reject
      </button>
    </>
  );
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
  // null, "new", or the id of the hearing being edited
  const [hearingForm, setHearingForm] = useState(null);
  // null, "status", or "update"
  const [timelineForm, setTimelineForm] = useState(null);
  const [uploadOpen, setUploadOpen] = useState(false);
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

  const openHearingForm = (target) => {
    setError("");
    setSuccess("");
    setHearingForm(target);
  };

  // Reload the case too: PostgreSQL recalculates next_hearing_at on every hearing change.
  const handleHearingSaved = async (message) => {
    try {
      const [detail, h] = await Promise.all([getCase(id), getCaseHearings(id)]);
      setCaseData(detail);
      setHearings(h);
      setSuccess(message);
    } catch {
      setError(`${message} The page could not be refreshed, so please reload it.`);
    }
    setHearingForm(null);
  };

  const openTimelineForm = (target) => {
    setError("");
    setSuccess("");
    setTimelineForm(target);
  };

  const handleTimelineSaved = async (message) => {
    try {
      const [detail, u] = await Promise.all([getCase(id), getCaseUpdates(id)]);
      setCaseData(detail);
      setUpdates(u);
      setSuccess(message);
    } catch {
      setError(`${message} The page could not be refreshed, so please reload it.`);
    }
    setTimelineForm(null);
  };

  const handleUploaded = async () => {
    try {
      setDocuments(await getCaseDocuments(id));
      setSuccess("Document uploaded. Your client has been notified.");
    } catch {
      setError("Document uploaded, but the list could not be refreshed. Please reload the page.");
    }
    setUploadOpen(false);
  };

  const showDocumentError = (message) => {
    setSuccess("");
    setError(message);
  };

  const handleReviewed = (updated) => {
    setDocuments((docs) => docs.map((d) => (d.id === updated.id ? updated : d)));
    setSuccess(updated.status === "verified" ? "Document verified." : "Document rejected.");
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
  // Lawyers who are only team members can view the case but not edit it.
  const canEdit = Boolean(caseData) && user?.id === caseData.lawyer_id;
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
                {!editing && canEdit && timelineForm !== "status" && (
                  <button
                    type="button"
                    className="lc-btn"
                    onClick={() => openTimelineForm("status")}
                  >
                    <RefreshCw size={14} /> Change status
                  </button>
                )}
                {!editing && canEdit && timelineForm !== "status" && (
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

            {canEdit && timelineForm === "status" && (
              <div className="lc-inline-form">
                <h3 className="lc-form-title">Change status</h3>
                <TimelineForm
                  caseId={id}
                  currentStatus={caseData.status}
                  onSaved={handleTimelineSaved}
                  onCancel={() => setTimelineForm(null)}
                />
              </div>
            )}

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
              {canEdit && hearingForm !== "new" && (
                <div className="lc-section-actions">
                  <button
                    type="button"
                    className="lc-btn lc-btn-primary"
                    onClick={() => openHearingForm("new")}
                  >
                    <Plus size={16} /> Add hearing
                  </button>
                </div>
              )}
              {canEdit && hearingForm === "new" && (
                <div className="lc-panel">
                  <h3 className="lc-form-title">Add hearing</h3>
                  <HearingForm
                    caseId={id}
                    hearing={null}
                    onSaved={handleHearingSaved}
                    onCancel={() => setHearingForm(null)}
                  />
                </div>
              )}
              {hearings.length === 0 ? (
                <div className="lc-state">
                  <Gavel size={28} color="#8fa1c2" />
                  <h3>No hearings scheduled</h3>
                  <p>No hearings have been added to this case yet.</p>
                </div>
              ) : (
                <div className="lc-timeline">
                  {hearings.map((h) => {
                    if (canEdit && hearingForm === h.id) {
                      return (
                        <article key={h.id} className="lc-timeline-item">
                          <h3 className="lc-form-title">Edit hearing</h3>
                          <HearingForm
                            caseId={id}
                            hearing={h}
                            onSaved={handleHearingSaved}
                            onCancel={() => setHearingForm(null)}
                          />
                        </article>
                      );
                    }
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
                            {canEdit && (
                              <button
                                type="button"
                                className="lc-btn lc-btn-small"
                                onClick={() => openHearingForm(h.id)}
                              >
                                <Pencil size={13} /> Edit
                              </button>
                            )}
                          </div>
                        </div>
                        <p style={{ margin: "8px 0 0", color: "#cbd5e1", fontSize: 14 }}>
                          {h.purpose || "Court hearing"}
                        </p>
                        {(h.courtroom || h.bench || h.cause_list_item != null) && (
                          <div className="lc-timeline-sub">
                            {h.courtroom && <span>Courtroom: {h.courtroom}</span>}
                            {h.bench && <span>Bench: {h.bench}</span>}
                            {h.cause_list_item != null && (
                              <span>Cause list item: #{h.cause_list_item}</span>
                            )}
                          </div>
                        )}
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
              {canEdit && !uploadOpen && (
                <div className="lc-section-actions">
                  <button
                    type="button"
                    className="lc-btn lc-btn-primary"
                    onClick={() => {
                      setError("");
                      setSuccess("");
                      setUploadOpen(true);
                    }}
                  >
                    <Upload size={16} /> Upload document
                  </button>
                </div>
              )}
              {canEdit && uploadOpen && (
                <DocumentUploadForm
                  caseId={id}
                  onUploaded={handleUploaded}
                  onCancel={() => setUploadOpen(false)}
                />
              )}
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
                        <th>Actions</th>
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
                            <div style={{ fontSize: 12, color: "var(--mut)" }}>
                              Uploaded by {doc.uploaded_by_name}
                            </div>
                          </td>
                          <td>{doc.category || "—"}</td>
                          <td>
                            <span className={`lc-badge lc-badge--${doc.status}`}>
                              {DOCUMENT_STATUS_LABELS[doc.status] || doc.status}
                            </span>
                            {doc.review_note && (
                              <div className="case-doc-note">{doc.review_note}</div>
                            )}
                          </td>
                          <td style={{ whiteSpace: "nowrap" }}>
                            {formatDhakaDate(doc.uploaded_at)}
                          </td>
                          <td>
                            <div className="lc-row-actions">
                              <DocumentDownloadButton
                                caseId={id}
                                doc={doc}
                                onError={showDocumentError}
                              />
                              {canEdit && doc.status === "pending_review" && (
                                <DocumentReview
                                  caseId={id}
                                  doc={doc}
                                  onReviewed={handleReviewed}
                                  onError={showDocumentError}
                                />
                              )}
                            </div>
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
              {canEdit && timelineForm !== "update" && (
                <div className="lc-section-actions">
                  <button
                    type="button"
                    className="lc-btn lc-btn-primary"
                    onClick={() => openTimelineForm("update")}
                  >
                    <Plus size={16} /> Add update
                  </button>
                </div>
              )}
              {canEdit && timelineForm === "update" && (
                <div className="lc-panel">
                  <h3 className="lc-form-title">Add update</h3>
                  <TimelineForm
                    caseId={id}
                    onSaved={handleTimelineSaved}
                    onCancel={() => setTimelineForm(null)}
                  />
                </div>
              )}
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
                        <span
                          className={`lc-badge ${upd.is_client_visible ? "lc-badge--verified" : ""}`}
                        >
                          {upd.is_client_visible ? "Client-visible" : "Internal"}
                        </span>
                      </div>
                      <p
                        style={{
                          margin: "8px 0 0",
                          color: "var(--tx)",
                          fontSize: 14,
                          whiteSpace: "pre-line",
                        }}
                      >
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
