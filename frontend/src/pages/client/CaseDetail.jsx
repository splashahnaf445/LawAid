import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  Building2,
  CalendarClock,
  Clock,
  Download,
  FileText,
  Gavel,
  MessageSquareText,
  Scale,
  Upload,
  UserCheck,
} from "lucide-react";
import {
  CASE_STATUS_LABELS,
  DOCUMENT_ACCEPT,
  DOCUMENT_MAX_MB,
  DOCUMENT_STATUS_LABELS,
  HEARING_STATUS_LABELS,
  URGENCY_LABELS,
  downloadCaseDocument,
  formatDhakaDate,
  formatDhakaDateTime,
  formatFileSize,
  getCase,
  getCaseDocuments,
  getCaseHearings,
  getCaseUpdates,
  uploadCaseDocument,
} from "../../api/cases";
import "./myCases.css";

const TABS = [
  { key: "hearings", label: "Hearings", Icon: Gavel },
  { key: "documents", label: "Documents", Icon: FileText },
  { key: "updates", label: "Updates", Icon: MessageSquareText },
];

const DOCUMENT_CATEGORIES = [
  "Plaint",
  "Written Statement",
  "Affidavit",
  "Exhibit",
  "Court Order",
  "Identity Document",
  "Miscellaneous",
];

/** Upload form for the Documents tab, shared with the lawyer's case page (SYS-36). */
export function DocumentUploadForm({ caseId, onUploaded, onCancel }) {
  const [file, setFile] = useState(null);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setFieldErrors({});
    if (file.size > DOCUMENT_MAX_MB * 1024 * 1024) {
      setFieldErrors({ file: `The file is too large. The maximum size is ${DOCUMENT_MAX_MB} MB.` });
      return;
    }
    setUploading(true);
    try {
      await uploadCaseDocument(caseId, { file, title: title.trim(), category: category.trim() });
    } catch (err) {
      const data = err.response?.data;
      if (data && typeof data === "object" && !Array.isArray(data)) {
        setFieldErrors(data);
        setError(data.detail ? String(data.detail) : "Please review the highlighted fields.");
      } else {
        setError("Could not upload the document. Please try again.");
      }
      setUploading(false);
      return;
    }
    await onUploaded();
  };

  const fieldError = (key) => {
    const value = fieldErrors[key];
    const message = Array.isArray(value) ? value[0] : value;
    return message ? <span className="case-upload-error">{message}</span> : null;
  };

  return (
    <form className="case-upload" onSubmit={handleSubmit} aria-label="Upload document">
      <h3>Upload document</h3>
      {error && (
        <div role="alert" className="cases-alert">
          <span>{error}</span>
        </div>
      )}
      <div className="case-upload-grid">
        <div className="case-upload-field case-upload-field--full">
          <label htmlFor="doc-file">File *</label>
          <input
            id="doc-file"
            type="file"
            accept={DOCUMENT_ACCEPT}
            onChange={(e) => {
              setFile(e.target.files[0] || null);
              setFieldErrors((prev) => ({ ...prev, file: undefined }));
            }}
            required
          />
          <small>PDF, JPG, PNG or DOCX, up to {DOCUMENT_MAX_MB} MB. Files are stored encrypted.</small>
          {fieldError("file")}
        </div>
        <div className="case-upload-field">
          <label htmlFor="doc-category">Document type *</label>
          <input
            id="doc-category"
            type="text"
            list="doc-category-list"
            placeholder="e.g. Affidavit"
            maxLength={100}
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            required
          />
          <datalist id="doc-category-list">
            {DOCUMENT_CATEGORIES.map((c) => (
              <option key={c} value={c} />
            ))}
          </datalist>
          {fieldError("category")}
        </div>
        <div className="case-upload-field">
          <label htmlFor="doc-title">Title (optional)</label>
          <input
            id="doc-title"
            type="text"
            placeholder="Uses the file name if left empty"
            maxLength={255}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
          />
          {fieldError("title")}
        </div>
      </div>
      <div className="case-upload-actions">
        <button type="button" className="cases-btn" onClick={onCancel} disabled={uploading}>
          Cancel
        </button>
        <button type="submit" className="cases-btn cases-btn-primary" disabled={uploading}>
          <Upload size={15} /> {uploading ? "Uploading..." : "Upload"}
        </button>
      </div>
    </form>
  );
}

/** Download button for one document row, shared with the lawyer's case page (SYS-36). */
export function DocumentDownloadButton({ caseId, doc, onError }) {
  const [busy, setBusy] = useState(false);

  const handleClick = async () => {
    setBusy(true);
    onError("");
    try {
      await downloadCaseDocument(caseId, doc);
    } catch (err) {
      onError(`${doc.title}: ${err.message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <button
      type="button"
      className="cases-btn case-doc-btn"
      onClick={handleClick}
      disabled={busy}
      aria-label={`Download ${doc.title}`}
    >
      <Download size={14} /> {busy ? "Downloading..." : "Download"}
    </button>
  );
}

export default function CaseDetail() {
  const { id } = useParams();
  const [tab, setTab] = useState("hearings");
  const [caseData, setCaseData] = useState(null);
  const [hearings, setHearings] = useState([]);
  const [documents, setDocuments] = useState([]);
  const [updates, setUpdates] = useState([]);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState("");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [docError, setDocError] = useState("");
  const [docSuccess, setDocSuccess] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setNotFound(false);
    setError("");
    try {
      const [detail, h, d, u] = await Promise.all([
        getCase(id),
        getCaseHearings(id),
        getCaseDocuments(id),
        getCaseUpdates(id),
      ]);
      setCaseData(detail);
      setHearings(h);
      setDocuments(d);
      setUpdates(u);
    } catch (err) {
      if (err.response?.status === 404) {
        setNotFound(true);
      } else {
        setError(
          err.response?.data?.detail || "Could not load case details. Please try again."
        );
      }
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);

  const handleUploaded = async () => {
    try {
      setDocuments(await getCaseDocuments(id));
      setDocSuccess("Document uploaded. Your lawyer has been notified.");
    } catch {
      setDocError("Document uploaded, but the list could not be refreshed. Please reload the page.");
    }
    setUploadOpen(false);
  };

  if (loading) {
    return (
      <main className="cases-page">
        <Link to="/client/my-cases" className="case-back-link">
          <ArrowLeft size={16} /> Back to My Cases
        </Link>
        <div className="cases-state">
          <p style={{ margin: 0 }}>Loading case details...</p>
        </div>
      </main>
    );
  }

  if (notFound) {
    return (
      <main className="cases-page">
        <div className="cases-state">
          <Scale size={36} color="#f59e0b" />
          <h2>Case not found</h2>
          <p>
            This case does not exist or you do not have permission to view it.
          </p>
          <Link to="/client/my-cases" className="cases-btn cases-btn-primary">
            <ArrowLeft size={16} /> Back to My Cases
          </Link>
        </div>
      </main>
    );
  }

  if (error || !caseData) {
    return (
      <main className="cases-page">
        <Link to="/client/my-cases" className="case-back-link">
          <ArrowLeft size={16} /> Back to My Cases
        </Link>
        <div role="alert" className="cases-alert">
          <span>{error || "Unable to load this case."}</span>
          <button type="button" className="cases-btn" onClick={load}>
            Retry
          </button>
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
    <main className="cases-page">
      <Link to="/client/my-cases" className="case-back-link">
        <ArrowLeft size={16} /> Back to My Cases
      </Link>

      <section className="case-detail-hero">
        <div className="case-card-top">
          <div>
            <div className="case-no">{caseData.case_no}</div>
            <h1>{caseData.title}</h1>
          </div>
          <div className="case-badges">
            {caseData.urgency && caseData.urgency !== "regular" && (
              <span className={`case-badge case-badge--${caseData.urgency}`}>
                {URGENCY_LABELS[caseData.urgency] || caseData.urgency}
              </span>
            )}
            <span className={`case-badge case-badge--${caseData.status}`}>
              {CASE_STATUS_LABELS[caseData.status] || caseData.status}
            </span>
          </div>
        </div>

        <div className="case-meta-grid">
          <div className="case-meta-item">
            <Building2 size={15} />
            <span>
              Court: <strong>{caseData.court_name || "Not assigned"}</strong>
            </span>
          </div>
          <div className="case-meta-item">
            <UserCheck size={15} />
            <span>
              Lawyer: <strong>{caseData.lawyer_name || "Assigned Counsel"}</strong>
            </span>
          </div>
          <div className="case-meta-item">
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
          <div className="case-meta-item">
            <Scale size={15} />
            <span>
              Category: <strong>{caseData.category || "—"}</strong>
            </span>
          </div>
          {caseData.bench && (
            <div className="case-meta-item">
              <Gavel size={15} />
              <span>
                Bench: <strong>{caseData.bench}</strong>
              </span>
            </div>
          )}
          {caseData.filed_at && (
            <div className="case-meta-item">
              <Clock size={15} />
              <span>
                Filed: <strong>{formatDhakaDate(caseData.filed_at)}</strong>
              </span>
            </div>
          )}
        </div>

        {caseData.narrative && (
          <p className="case-narrative">{caseData.narrative}</p>
        )}
      </section>

      <div className="case-tabs" role="tablist" aria-label="Case sections">
        {TABS.map(({ key, label, Icon }) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            className={`case-tab ${tab === key ? "case-tab--active" : ""}`}
            onClick={() => setTab(key)}
          >
            <Icon size={16} />
            {label}
            <span className="case-tab-count">{counts[key]}</span>
          </button>
        ))}
      </div>

      {tab === "hearings" && (
        <section role="tabpanel" aria-label="Hearings">
          {hearings.length === 0 ? (
            <div className="cases-state">
              <Gavel size={28} color="#8fa1c2" />
              <h3>No hearings recorded</h3>
              <p>Hearing dates scheduled by your lawyer will appear here.</p>
            </div>
          ) : (
            <div className="case-timeline">
              {hearings.map((h) => {
                const isUpcoming =
                  h.status === "scheduled" && new Date(h.hearing_at).getTime() >= now;
                return (
                  <article
                    key={h.id}
                    className={`case-timeline-item ${
                      isUpcoming ? "case-timeline-item--upcoming" : ""
                    }`}
                  >
                    <div className="case-timeline-head">
                      <span className="case-timeline-date">
                        {formatDhakaDateTime(h.hearing_at)} (BST)
                      </span>
                      <div className="case-badges">
                        {isUpcoming && (
                          <span className="case-badge case-badge--in_progress">
                            Upcoming
                          </span>
                        )}
                        <span className={`case-badge case-badge--${h.status}`}>
                          {HEARING_STATUS_LABELS[h.status] || h.status}
                        </span>
                      </div>
                    </div>
                    <p className="case-timeline-body">
                      {h.purpose || "Court hearing"}
                    </p>
                    <div className="case-timeline-sub">
                      {h.bench && <span>Bench: {h.bench}</span>}
                      {h.courtroom && <span>Courtroom: {h.courtroom}</span>}
                      {h.cause_list_item != null && (
                        <span>Cause List Item: #{h.cause_list_item}</span>
                      )}
                    </div>
                    {h.outcome && (
                      <p
                        className="case-timeline-body"
                        style={{ marginTop: 10, color: "#93c5fd" }}
                      >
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
          {docError && (
            <div role="alert" className="cases-alert">
              <span>{docError}</span>
            </div>
          )}
          {docSuccess && (
            <div role="status" className="case-doc-success">
              {docSuccess}
            </div>
          )}
          {uploadOpen ? (
            <DocumentUploadForm
              caseId={id}
              onUploaded={handleUploaded}
              onCancel={() => setUploadOpen(false)}
            />
          ) : (
            <div className="case-doc-actions">
              <button
                type="button"
                className="cases-btn cases-btn-primary"
                onClick={() => {
                  setDocError("");
                  setDocSuccess("");
                  setUploadOpen(true);
                }}
              >
                <Upload size={15} /> Upload document
              </button>
            </div>
          )}
          {documents.length === 0 ? (
            <div className="cases-state">
              <FileText size={28} color="#8fa1c2" />
              <h3>No documents yet</h3>
              <p>Case documents uploaded by you or your lawyer will be listed here.</p>
            </div>
          ) : (
            <div className="case-doc-table-wrap">
              <table className="case-doc-table">
                <thead>
                  <tr>
                    <th>Document</th>
                    <th>Type</th>
                    <th>Status</th>
                    <th>Uploaded</th>
                    <th>File</th>
                  </tr>
                </thead>
                <tbody>
                  {documents.map((doc) => (
                    <tr key={doc.id}>
                      <td>
                        <strong style={{ color: "var(--tx)" }}>{doc.title}</strong>
                        <div style={{ fontSize: 12, color: "var(--mut)", marginTop: 2 }}>
                          {formatFileSize(doc.size_bytes)}
                          {doc.page_count ? ` · ${doc.page_count} pages` : ""}
                          {doc.filed_by_party ? ` · ${doc.filed_by_party}` : ""}
                        </div>
                        <div style={{ fontSize: 12, color: "var(--mut)", marginTop: 2 }}>
                          Uploaded by {doc.uploaded_by_name}
                        </div>
                      </td>
                      <td>{doc.category || "—"}</td>
                      <td>
                        <span className={`case-badge case-badge--${doc.status}`}>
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
                        <DocumentDownloadButton caseId={id} doc={doc} onError={setDocError} />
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
            <div className="cases-state">
              <MessageSquareText size={28} color="#8fa1c2" />
              <h3>No updates yet</h3>
              <p>Client-visible updates posted by your lawyer will appear here.</p>
            </div>
          ) : (
            <div className="case-timeline">
              {updates.map((upd) => (
                <article key={upd.id} className="case-update-card">
                  <p style={{ whiteSpace: "pre-line" }}>{upd.message}</p>
                  <small>{formatDhakaDateTime(upd.created_at)} (BST)</small>
                </article>
              ))}
            </div>
          )}
        </section>
      )}
    </main>
  );
}
