/** Typed client for the techdoc API. Types are generated from the backend OpenAPI spec
 *  (src/types/api.gen.ts, `npm run gen:api`) — never hand-written copies of the schema. */
import type { components } from "@/types/api.gen";

type S = components["schemas"];
export type UploadResponse = S["UploadResponse"];
export type StatusResponse = S["StatusResponse"];
export type ResultResponse = S["ResultResponse"];
export type ReadyResponse = S["ReadyResponse"];
export type TaskSummary = S["TaskSummary"];
export type DocumentResult = S["DocumentResult"];
export type TextBlock = S["TextBlock"];
export type EquationBlock = S["EquationBlock"];
export type GraphBlock = S["GraphBlock"];
export type Block = TextBlock | EquationBlock | GraphBlock;
export type TaskState = StatusResponse["status"];
export type PdfUploadResponse = S["PdfUploadResponse"];
export type PdfJobResponse = S["PdfJobResponse"];
export type LayoutResponse = S["LayoutResponse"];
export type LayoutBox = S["LayoutBox"];
export type BlockEditResponse = S["BlockEditResponse"];
export const MAX_EDIT_CHARS = 5000;

export const TERMINAL: TaskState[] = ["completed", "partial", "failed", "cancelled"];
export const HAS_RESULT: TaskState[] = ["completed", "partial"];

export const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;
export const PDF_TYPE = "application/pdf";
export const ACCEPTED_TYPES = [...IMAGE_TYPES, PDF_TYPE] as const;
export const MAX_UPLOAD_MB = 15;
/** Same as the API's TECHDOC_MAX_PDF_MB / TECHDOC_MAX_PDF_PAGES defaults. */
export const MAX_PDF_MB = 50;
export const MAX_PDF_PAGES = 20;

export const isPdf = (f: File) => f.type === PDF_TYPE || f.name.toLowerCase().endsWith(".pdf");

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { ...init, headers: { Accept: "application/json", ...(init?.headers ?? {}) } });
  } catch {
    throw new ApiError(0, "The server could not be reached. Check that the API is running.");
  }
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  upload(file: File): Promise<UploadResponse> {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/v1/translate-image", { method: "POST", body: fd });
  },
  status: (id: string) => request<StatusResponse>(`/api/v1/status/${id}`),
  result: (id: string) => request<ResultResponse>(`/api/v1/results/${id}`),
  cancel: (id: string) => request<{ task_id: string; result?: string | null }>(`/api/v1/tasks/${id}/cancel`, { method: "POST" }),
  remove: (id: string) => request<void>(`/api/v1/tasks/${id}`, { method: "DELETE" }),
  tasks: (ids: string[]) => request<{ tasks: TaskSummary[] }>(`/api/v1/tasks?ids=${ids.join(",")}`),
  ready: () => request<ReadyResponse>("/backend/ready"),
  downloadUrl: (id: string, format: "zip" | "json" | "md" | "html") => `/api/v1/results/${id}/download?format=${format}`,
  uploadPdf(file: File): Promise<PdfUploadResponse> {
    const fd = new FormData();
    fd.append("file", file);
    return request("/api/v1/translate-pdf", { method: "POST", body: fd });
  },
  pdfJob: (id: string) => request<PdfJobResponse>(`/api/v1/pdf-jobs/${id}`),
  pdfDownloadUrl: (id: string) => `/api/v1/pdf-jobs/${id}/download`,
  layout: (id: string) => request<LayoutResponse>(`/api/v1/results/${id}/layout`),
  /** `null` drops the correction (back to the machine translation). */
  editBlock: (id: string, blockId: string, text: string | null) =>
    request<BlockEditResponse>(`/api/v1/results/${id}/blocks/${encodeURIComponent(blockId)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ translated_text: text }),
    }),
};

/** Client-side pre-checks mirroring the server's (the server remains authoritative). */
export function precheckFile(f: File): string | null {
  if (isPdf(f)) {
    if (f.size > MAX_PDF_MB * 1024 * 1024) return `“${f.name}” is larger than ${MAX_PDF_MB} MB.`;
    if (f.size === 0) return `“${f.name}” is empty.`;
    return null;
  }
  if (!(IMAGE_TYPES as readonly string[]).includes(f.type)) {
    return `“${f.name}” is not a PDF or a PNG, JPEG or WEBP image.`;
  }
  if (f.size > MAX_UPLOAD_MB * 1024 * 1024) return `“${f.name}” is larger than ${MAX_UPLOAD_MB} MB.`;
  if (f.size === 0) return `“${f.name}” is empty.`;
  return null;
}
