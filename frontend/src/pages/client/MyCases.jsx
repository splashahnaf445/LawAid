import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  Briefcase,
  Building2,
  CalendarClock,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  Search,
  UserCheck,
} from "lucide-react";
import {
  CASE_STATUS_LABELS,
  CASE_STATUS_OPTIONS,
  URGENCY_LABELS,
  formatDhakaDateTime,
  listCases,
} from "../../api/cases";
import "./myCases.css";

const PAGE_SIZE = 10;

export default function MyCases() {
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
      const data = await listCases({
        q: queryParam,
        status: statusFilter,
        page: pageParam,
      });
      const rows = Array.isArray(data) ? data : data.results || [];
      setCases(rows);
      setCount(typeof data.count === "number" ? data.count : rows.length);
      setHasNext(Boolean(data.next));
      setHasPrev(Boolean(data.previous));
    } catch (err) {
      setError(
        err.response?.data?.detail ||
          err.response?.data?.status?.[0] ||
          "Could not load your cases. Please try again."
      );
    } finally {
      setLoading(false);
    }
  }, [queryParam, statusFilter, pageParam]);

  useEffect(() => {
    load();
  }, [load]);

  const handleSearchSubmit = (e) => {
    e.preventDefault();
    updateParams({ q: searchInput.trim(), page: 1 });
  };

  const clearFilters = () => {
    setSearchInput("");
    setSearchParams({});
  };

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const hasActiveFilters = Boolean(queryParam || statusFilter);

  return (
    <main className="cases-page">
      <div className="cases-header">
        <div>
          <p className="cases-eyebrow">Client Portal</p>
          <h1>My Cases</h1>
          <p className="cases-subtitle">
            Track your ongoing and past court cases, upcoming hearings, and lawyer updates.
          </p>
        </div>
        <button
          type="button"
          className="cases-btn"
          onClick={load}
          disabled={loading}
        >
          <RefreshCw size={15} /> Refresh
        </button>
      </div>

      <form className="cases-toolbar" onSubmit={handleSearchSubmit}>
        <div className="cases-search">
          <Search size={16} />
          <input
            type="search"
            className="cases-input"
            placeholder="Search by case title or case number..."
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            aria-label="Search cases"
          />
        </div>
        <select
          className="cases-select"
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
        <button type="submit" className="cases-btn cases-btn-primary">
          Search
        </button>
        {hasActiveFilters && (
          <button type="button" className="cases-btn" onClick={clearFilters}>
            Clear
          </button>
        )}
      </form>

      {error && (
        <div role="alert" className="cases-alert">
          <span>{error}</span>
          <button type="button" className="cases-btn" onClick={load}>
            Retry
          </button>
        </div>
      )}

      {loading ? (
        <div className="cases-state">
          <p style={{ margin: 0 }}>Loading your cases...</p>
        </div>
      ) : !error && cases.length === 0 ? (
        <div className="cases-state">
          <Briefcase size={32} color="#8fa1c2" />
          <h3>{hasActiveFilters ? "No matching cases" : "You have no cases yet"}</h3>
          <p>
            {hasActiveFilters
              ? "Try adjusting your search query or clearing the status filter."
              : "When a lawyer opens a case for you, it will appear here with hearings, documents, and updates."}
          </p>
          {hasActiveFilters ? (
            <button type="button" className="cases-btn" onClick={clearFilters}>
              Clear filters
            </button>
          ) : (
            <Link to="/client/find-lawyers" className="cases-btn cases-btn-primary">
              Find a lawyer
            </Link>
          )}
        </div>
      ) : (
        <>
          <div className="cases-list">
            {cases.map((item) => (
              <Link
                key={item.id}
                to={`/client/my-cases/${item.id}`}
                className="case-card"
              >
                <div className="case-card-top">
                  <div>
                    <div className="case-no">{item.case_no}</div>
                    <h2 className="case-title">{item.title}</h2>
                  </div>
                  <div className="case-badges">
                    {item.urgency && item.urgency !== "regular" && (
                      <span className={`case-badge case-badge--${item.urgency}`}>
                        {URGENCY_LABELS[item.urgency] || item.urgency}
                      </span>
                    )}
                    <span className={`case-badge case-badge--${item.status}`}>
                      {CASE_STATUS_LABELS[item.status] || item.status}
                    </span>
                  </div>
                </div>

                <div className="case-meta-grid">
                  <div className="case-meta-item">
                    <Building2 size={15} />
                    <span>
                      Court: <strong>{item.court_name || "Not assigned"}</strong>
                    </span>
                  </div>
                  <div className="case-meta-item">
                    <UserCheck size={15} />
                    <span>
                      Lawyer: <strong>{item.lawyer_name || "Assigned Counsel"}</strong>
                    </span>
                  </div>
                  <div className="case-meta-item">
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
            <div className="cases-pagination">
              <span>
                Page {pageParam} of {totalPages} ({count} case{count === 1 ? "" : "s"})
              </span>
              <div style={{ display: "flex", gap: 8 }}>
                <button
                  type="button"
                  className="cases-btn"
                  disabled={!hasPrev}
                  onClick={() => updateParams({ page: pageParam - 1 })}
                >
                  <ChevronLeft size={15} /> Previous
                </button>
                <button
                  type="button"
                  className="cases-btn"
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
