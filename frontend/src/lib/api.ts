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

export const TERMINAL: TaskState[] = ["completed", "partial", "failed", "cancelled"];
export const HAS_RESULT: TaskState[] = ["completed", "partial"];

export const ACCEPTED_TYPES = ["image/png", "image/jpeg", "image/webp"] as const;
export const MAX_UPLOAD_MB = 15;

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
};

/** Client-side pre-checks mirroring the server's (the server remains authoritative). */
export function precheckFile(f: File): string | null {
  if (!(ACCEPTED_TYPES as readonly string[]).includes(f.type)) {
    return `“${f.name}” is not a PNG, JPEG or WEBP image.`;
  }
  if (f.size > MAX_UPLOAD_MB * 1024 * 1024) return `“${f.name}” is larger than ${MAX_UPLOAD_MB} MB.`;
  if (f.size === 0) return `“${f.name}” is empty.`;
  return null;
}
