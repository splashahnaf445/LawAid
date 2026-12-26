/**
 * Client & shared Cases API helper (SYS-84, backed by SYS-91).
 * Uses the shared authenticated axios instance (baseURL defaults to /api).
 */
import { api } from "./client";

export const CASE_STATUS_OPTIONS = [
  { value: "", label: "All statuses" },
  { value: "open", label: "Open" },
  { value: "in_progress", label: "In Progress" },
  { value: "pending_review", label: "Pending Review" },
  { value: "disposed", label: "Disposed" },
  { value: "closed", label: "Closed" },
];

export const CASE_STATUS_LABELS = {
  open: "Open",
  in_progress: "In Progress",
  pending_review: "Pending Review",
  disposed: "Disposed",
  closed: "Closed",
};

export const URGENCY_OPTIONS = [
  { value: "regular", label: "Regular" },
  { value: "urgent", label: "Urgent" },
  { value: "vacation_bench", label: "Vacation Bench" },
];

export const URGENCY_LABELS = {
  regular: "Regular",
  urgent: "Urgent",
  vacation_bench: "Vacation Bench",
};

export const HEARING_STATUS_LABELS = {
  scheduled: "Scheduled",
  held: "Held",
  adjourned: "Adjourned",
  cancelled: "Cancelled",
};

export const DOCUMENT_STATUS_LABELS = {
  pending_review: "Pending Review",
  verified: "Verified",
  action_required: "Action Required",
  rejected: "Rejected",
};

export function formatDhakaDateTime(value) {
  if (!value) return "Not scheduled";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleString("en-GB", {
    timeZone: "Asia/Dhaka",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
  });
}

export function formatDhakaDate(value) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  return d.toLocaleDateString("en-GB", {
    timeZone: "Asia/Dhaka",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

export function formatFileSize(bytes) {
  if (bytes === null || bytes === undefined) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export async function listCases(params = {}) {
  const clean = {};
  if (params.q) clean.q = params.q;
  if (params.status) clean.status = params.status;
  if (params.page && params.page > 1) clean.page = params.page;
  const { data } = await api.get("/v1/cases/", { params: clean });
  return data;
}

export async function getCase(caseId) {
  const { data } = await api.get(`/v1/cases/${caseId}/`);
  return data;
}

export async function getCaseHearings(caseId) {
  const { data } = await api.get(`/v1/cases/${caseId}/hearings/`);
  return Array.isArray(data) ? data : data.results || [];
}

export async function getCaseDocuments(caseId) {
  const { data } = await api.get(`/v1/cases/${caseId}/documents/`);
  return Array.isArray(data) ? data : data.results || [];
}

export async function getCaseUpdates(caseId) {
  const { data } = await api.get(`/v1/cases/${caseId}/updates/`);
  return Array.isArray(data) ? data : data.results || [];
}

export async function createCase(payload) {
  const { data } = await api.post("/v1/cases/", payload);
  return data;
}

export async function updateCase(caseId, payload) {
  const { data } = await api.patch(`/v1/cases/${caseId}/`, payload);
  return data;
}

export async function listMyLawyerClients() {
  const { data } = await api.get("/v1/lawyers/me/clients/");
  return Array.isArray(data) ? data : data.results || [];
}

export async function listReferenceCourts() {
  const { data } = await api.get("/reference/courts/");
  return Array.isArray(data) ? data : data.results || [];
}

export async function createHearing(caseId, payload) {
  const { data } = await api.post(`/v1/cases/${caseId}/hearings/`, payload);
  return data;
}

export async function updateHearing(caseId, hearingId, payload) {
  const { data } = await api.patch(`/v1/cases/${caseId}/hearings/${hearingId}/`, payload);
  return data;
}

export async function changeCaseStatus(caseId, payload) {
  const { data } = await api.post(`/v1/cases/${caseId}/status/`, payload);
  return data;
}

export async function createCaseUpdate(caseId, payload) {
  const { data } = await api.post(`/v1/cases/${caseId}/updates/`, payload);
  return data;
}

export const DOCUMENT_ACCEPT = ".pdf,.jpg,.jpeg,.png,.docx";
export const DOCUMENT_MAX_MB = 10;

export async function uploadCaseDocument(caseId, { file, title, category }) {
  const body = new FormData();
  body.append("file", file);
  body.append("title", title);
  body.append("category", category);
  const { data } = await api.post(`/v1/cases/${caseId}/documents/`, body);
  return data;
}

export async function reviewCaseDocument(caseId, documentId, payload) {
  const { data } = await api.post(`/v1/cases/${caseId}/documents/${documentId}/verify/`, payload);
  return data;
}

/** The endpoint needs the access token, so fetch the file and save it instead of linking to it. */
export async function downloadCaseDocument(caseId, doc) {
  let data;
  try {
    ({ data } = await api.get(`/v1/cases/${caseId}/documents/${doc.id}/download/`, {
      responseType: "blob",
    }));
  } catch (err) {
    // With responseType "blob" the JSON error body arrives as a Blob too.
    let detail = "";
    try {
      detail = JSON.parse(await err.response.data.text()).detail;
    } catch {
      // no readable error body
    }
    throw new Error(detail || "Could not download the document. Please try again.");
  }
  const url = URL.createObjectURL(data);
  const link = document.createElement("a");
  link.href = url;
  link.download = doc.file_name || doc.title;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** ISO datetime -> "YYYY-MM-DDTHH:mm" in Asia/Dhaka, for <input type="datetime-local">. */
export function toDhakaInputValue(value) {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "";
  // Bangladesh is UTC+6 all year (no daylight saving time).
  return new Date(d.getTime() + 6 * 60 * 60 * 1000).toISOString().slice(0, 16);
}

/** "YYYY-MM-DDTHH:mm" typed as Asia/Dhaka time -> ISO datetime with offset. */
export function fromDhakaInputValue(value) {
  return value ? `${value}:00+06:00` : null;
}
