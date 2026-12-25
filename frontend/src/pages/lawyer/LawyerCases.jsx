import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  Briefcase,
  Building2,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  Plus,
  Search,
  User,
} from "lucide-react";
import {
  CASE_STATUS_LABELS,
  CASE_STATUS_OPTIONS,
  URGENCY_LABELS,
  formatDhakaDateTime,
  listCases,
} from "../../api/cases";
import "./lawyerCases.css";

const PAGE_SIZE = 10;

export default function LawyerCases() {
  const [searchParams, setSearchParams] = useSearchParams();
  const statusFilter = searchParams.get("status") || "";
  const queryParam = searchParams.get("q") || "";
  const pageParam = Math.max(1, parseInt(searchParams.get("page") || "1", 10) || 1);

  const [searchInput, setSearchInput] = useState(queryParam);
  const [cases, setCases] = useState([]);
  const [count, setCount] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [hasPrev, setHasPrev] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    setSearchInput(queryParam);
  }, [queryParam]);

  const updateParams = useCallback(
    (patch) => {
      const next = new URLSearchParams(searchParams);
      Object.entries(patch).forEach(([k, v]) => {
        if (v === "" || v === null || v === undefined || (k === "page" && Number(v) <= 1)) {
          next.delete(k);
        } else {
          next.set(k, String(v));
        }
      });
      setSearchParams(next);
    },
    [searchParams, setSearchParams]
  );

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await listCases({ q: queryParam, status: statusFilter, page: pageParam });
      const rows = Array.isArray(data) ? data : data.results || [];
      setCases(rows);
      setCount(typeof data.count === "number" ? data.count : rows.length);
      setHasNext(Boolean(data.next));
      setHasPrev(Boolean(data.previous));
    } catch (err) {
      setError(
        err.response?.data?.detail ||
          err.response?.data?.status?.[0] ||
          "Could not load cases. Please try again."
      );
    } finally {
      setLoading(false);
    }
  }, [queryParam, statusFilter, pageParam]);

  useEffect(() => {
    load();
  }, [load]);

  const handleSearch = (e) => {
    e.preventDefault();
    updateParams({ q: searchInput.trim(), page: 1 });
  };

  const clearFilters = () => {
    setSearchInput("");
    setSearchParams({});
  };

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const hasFilters = Boolean(queryParam || statusFilter);

  return (
    <main className="lc-page">
      <Link to="/lawyer/dashboard" className="lc-back">
        <ArrowLeft size={16} /> Back to Dashboard
      </Link>

      <div className="lc-header">
        <div>
          <p className="lc-eyebrow">Lawyer Portal</p>
          <h1>Cases</h1>
          <p className="lc-subtitle">
            Manage matters you handle, open new cases for clients, and track upcoming hearings.
          </p>
        </div>
        <Link to="/lawyer/cases/new" className="lc-btn lc-btn-primary">
          <Plus size={16} /> New case
        </Link>
      </div>

      <form className="lc-toolbar" onSubmit={handleSearch}>
        <div className="lc-search">
          <Search size={16} />
          <input
            type="search"
            className="lc-input"
            placeholder="Search by title or case number..."
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            aria-label="Search cases"
          />
        </div>
        <select
          className="lc-select"
          value={statusFilter}
          onChange={(e) => updateParams({ status: e.target.value, page: 1 })}
          aria-label="Filter by status"
        >
          {CASE_STATUS_OPTIONS.map((opt) => (
            <option key={opt.value || "all"} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <button type="submit" className="lc-btn lc-btn-primary">
          Search
        </button>
        {hasFilters && (
          <button type="button" className="lc-btn" onClick={clearFilters}>
            Clear
          </button>
        )}
      </form>

      {error && (
        <div role="alert" className="lc-alert">
          <span>{error}</span>
          <button type="button" className="lc-btn" onClick={load}>
            Retry
          </button>
        </div>
      )}

      {loading ? (
        <div className="lc-state">
          <p style={{ margin: 0 }}>Loading cases...</p>
        </div>
      ) : !error && cases.length === 0 ? (
        <div className="lc-state">
          <Briefcase size={32} color="#8fa1c2" />
          <h3>{hasFilters ? "No matching cases" : "No cases yet"}</h3>
          <p>
            {hasFilters
              ? "Try a different search query or clear the status filter."
              : "Open your first case for a client who has booked an appointment with you."}
          </p>
          {hasFilters ? (
            <button type="button" className="lc-btn" onClick={clearFilters}>
              Clear filters
            </button>
          ) : (
            <Link to="/lawyer/cases/new" className="lc-btn lc-btn-primary">
              <Plus size={16} /> New case
            </Link>
          )}
        </div>
      ) : (
        <>
          <div className="lc-list">
            {cases.map((item) => (
              <Link key={item.id} to={`/lawyer/cases/${item.id}`} className="lc-card">
                <div className="lc-card-top">
                  <div>
                    <div className="lc-case-no">{item.case_no}</div>
                    <h2 className="lc-title">{item.title}</h2>
                  </div>
                  <div className="lc-badges">
                    {item.urgency && item.urgency !== "regular" && (
                      <span className={`lc-badge lc-badge--${item.urgency}`}>
                        {URGENCY_LABELS[item.urgency] || item.urgency}
                      </span>
                    )}
                    <span className={`lc-badge lc-badge--${item.status}`}>
                      {CASE_STATUS_LABELS[item.status] || item.status}
                    </span>
                  </div>
                </div>

                <div className="lc-meta-grid">
                  <div className="lc-meta-item">
                    <User size={15} />
                    <span>
                      Client: <strong>{item.client_name || "—"}</strong>
                    </span>
                  </div>
                  <div className="lc-meta-item">
                    <Building2 size={15} />
                    <span>
                      Court: <strong>{item.court_name || "Not assigned"}</strong>
                    </span>
                  </div>
                  <div className="lc-meta-item">
                    <CalendarClock size={15} />
                    <span>
                      Next hearing:{" "}
                      <strong>
                        {item.next_hearing_at
                          ? `${formatDhakaDateTime(item.next_hearing_at)} (BST)`
                          : "Not scheduled"}
                      </strong>
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>

          {(hasNext || hasPrev || count > PAGE_SIZE) && (
            <div className="lc-pagination">
              <span>
                Page {pageParam} of {totalPages} ({count} case{count === 1 ? "" : "s"})
              </span>
              <div style={{ display: "flex", gap: 8 }}>
                <button
                  type="button"
                  className="lc-btn"
                  disabled={!hasPrev}
                  onClick={() => updateParams({ page: pageParam - 1 })}
                >
                  <ChevronLeft size={15} /> Previous
                </button>
                <button
                  type="button"
                  className="lc-btn"
                  disabled={!hasNext}
                  onClick={() => updateParams({ page: pageParam + 1 })}
                >
                  Next <ChevronRight size={15} />
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </main>
  );
}
