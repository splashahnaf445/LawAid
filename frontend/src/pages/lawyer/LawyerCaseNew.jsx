import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import {
  URGENCY_OPTIONS,
  createCase,
  listMyLawyerClients,
  listReferenceCourts,
} from "../../api/cases";
import "./lawyerCases.css";

const CATEGORY_SUGGESTIONS = [
  "Writ Petition",
  "Civil Suit",
  "Criminal Appeal",
  "Family Suit",
  "Succession Suit",
  "Arbitration",
  "Labor Dispute",
  "Banking & Finance",
];

function firstFieldError(errObj, key) {
  const val = errObj?.[key];
  if (Array.isArray(val) && val.length) return String(val[0]);
  if (typeof val === "string") return val;
  return "";
}

export default function LawyerCaseNew() {
  const navigate = useNavigate();
  const [clients, setClients] = useState([]);
  const [courts, setCourts] = useState([]);
  const [loadingOptions, setLoadingOptions] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [generalError, setGeneralError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});

  const [form, setForm] = useState({
    client_id: "",
    title: "",
    category: "",
    court_id: "",
    urgency: "regular",
    narrative: "",
  });

  useEffect(() => {
    let active = true;
    // The court is optional, so a failed court list must not block the form.
    Promise.all([listMyLawyerClients(), listReferenceCourts().catch(() => [])])
      .then(([clientList, courtList]) => {
        if (!active) return;
        setClients(clientList);
        setCourts(courtList);
      })
      .catch((err) => {
        if (!active) return;
        setGeneralError(
          err.response?.data?.detail || "Could not load your clients."
        );
      })
      .finally(() => {
        if (active) setLoadingOptions(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const setField = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }));
    if (fieldErrors[key]) {
      setFieldErrors((prev) => ({ ...prev, [key]: undefined }));
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setGeneralError("");
    setFieldErrors({});

    const payload = {
      client_id: form.client_id,
      title: form.title.trim(),
      category: form.category.trim(),
      court_id: form.court_id ? Number(form.court_id) : null,
      urgency: form.urgency,
      narrative: form.narrative.trim() || null,
    };

    try {
      const created = await createCase(payload);
      navigate(`/lawyer/cases/${created.id}`, { replace: true });
    } catch (err) {
      const data = err.response?.data;
      if (data && typeof data === "object" && !Array.isArray(data)) {
        setFieldErrors(data);
        if (data.detail) {
          setGeneralError(String(data.detail));
        } else if (data.non_field_errors?.[0]) {
          setGeneralError(String(data.non_field_errors[0]));
        } else {
          setGeneralError("Please fix the highlighted fields and try again.");
        }
      } else {
        setGeneralError("Could not create case. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <main className="lc-page">
      <Link to="/lawyer/cases" className="lc-back">
        <ArrowLeft size={16} /> Back to Cases
      </Link>

      <div className="lc-header">
        <div>
          <p className="lc-eyebrow">Lawyer Portal</p>
          <h1>Open a New Case</h1>
          <p className="lc-subtitle">
            The case number is generated automatically. You can only open a case for a client you have an appointment with.
          </p>
        </div>
      </div>

      {generalError && (
        <div role="alert" className="lc-alert">
          <span>{generalError}</span>
        </div>
      )}

      <section className="lc-panel">
        {loadingOptions ? (
          <p style={{ margin: 0, color: "var(--mut)" }}>Loading clients and courts...</p>
        ) : (
          <form onSubmit={handleSubmit}>
            <div className="lc-form-grid">
              <div className="lc-field">
                <label className="lc-label" htmlFor="case-client">Client *</label>
                <select
                  id="case-client"
                  className="lc-select"
                  value={form.client_id}
                  onChange={(e) => setField("client_id", e.target.value)}
                  required
                >
                  <option value="">
                    {clients.length ? "Select a client" : "No clients with appointments yet"}
                  </option>
                  {clients.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
                {firstFieldError(fieldErrors, "client_id") && (
                  <span className="lc-field-error">
                    {firstFieldError(fieldErrors, "client_id")}
                  </span>
                )}
              </div>

              <div className="lc-field">
                <label className="lc-label" htmlFor="case-urgency">Urgency</label>
                <select
                  id="case-urgency"
                  className="lc-select"
                  value={form.urgency}
                  onChange={(e) => setField("urgency", e.target.value)}
                >
                  {URGENCY_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
                {firstFieldError(fieldErrors, "urgency") && (
                  <span className="lc-field-error">
                    {firstFieldError(fieldErrors, "urgency")}
                  </span>
                )}
              </div>

              <div className="lc-field lc-field--full">
                <label className="lc-label" htmlFor="case-title">Case Title *</label>
                <input
                  id="case-title"
                  type="text"
                  className="lc-input"
                  placeholder="e.g. Rahman vs. Metro Developers Ltd."
                  value={form.title}
                  onChange={(e) => setField("title", e.target.value)}
                  required
                />
                {firstFieldError(fieldErrors, "title") && (
                  <span className="lc-field-error">
                    {firstFieldError(fieldErrors, "title")}
                  </span>
                )}
              </div>

              <div className="lc-field">
                <label className="lc-label" htmlFor="case-category">Category *</label>
                <input
                  id="case-category"
                  type="text"
                  list="case-category-list"
                  className="lc-input"
                  placeholder="e.g. Writ Petition"
                  value={form.category}
                  onChange={(e) => setField("category", e.target.value)}
                  required
                />
                <datalist id="case-category-list">
                  {CATEGORY_SUGGESTIONS.map((cat) => (
                    <option key={cat} value={cat} />
                  ))}
                </datalist>
                {firstFieldError(fieldErrors, "category") && (
                  <span className="lc-field-error">
                    {firstFieldError(fieldErrors, "category")}
                  </span>
                )}
              </div>

              <div className="lc-field">
                <label className="lc-label" htmlFor="case-court">Court</label>
                <select
                  id="case-court"
                  className="lc-select"
                  value={form.court_id}
                  onChange={(e) => setField("court_id", e.target.value)}
                >
                  <option value="">Select court (optional)</option>
                  {courts.map((ct) => (
                    <option key={ct.id} value={ct.id}>
                      {ct.name}
                    </option>
                  ))}
                </select>
                {firstFieldError(fieldErrors, "court_id") && (
                  <span className="lc-field-error">
                    {firstFieldError(fieldErrors, "court_id")}
                  </span>
                )}
              </div>

              <div className="lc-field lc-field--full">
                <label className="lc-label" htmlFor="case-narrative">Case Narrative</label>
                <textarea
                  id="case-narrative"
                  className="lc-textarea"
                  placeholder="Brief summary of facts, prayers, and key issues..."
                  value={form.narrative}
                  onChange={(e) => setField("narrative", e.target.value)}
                />
                {firstFieldError(fieldErrors, "narrative") && (
                  <span className="lc-field-error">
                    {firstFieldError(fieldErrors, "narrative")}
                  </span>
                )}
              </div>
            </div>

            <div className="lc-actions">
              <Link to="/lawyer/cases" className="lc-btn">
                Cancel
              </Link>
              <button
                type="submit"
                className="lc-btn lc-btn-primary"
                disabled={submitting || clients.length === 0}
              >
                {submitting ? "Creating..." : "Create case"}
              </button>
            </div>
          </form>
        )}
      </section>
    </main>
  );
}
