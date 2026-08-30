import { EngineError, type DocumentRecord, type EngineEvent, type ReadyInfo } from "./types";

const BASE = "/engine";

async function engine<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, init);
  } catch {
    throw new EngineError(
      0,
      "unavailable",
      "The local engine is not reachable. Start denPDF so files stay on this machine.",
    );
  }
  const contentType = res.headers.get("content-type") || "";
  if (contentType.includes("application/pdf") || contentType.includes("application/zip") || contentType.includes("image/")) {
    if (!res.ok) {
      throw new EngineError(res.status, "download_failed", "Download failed.");
    }
    return (await res.blob()) as T;
  }
  const json = (await res.json().catch(() => ({}))) as {
    ok?: boolean;
    message?: string;
    code?: string;
    details?: unknown;
  } & T;
  if (!res.ok) {
    throw new EngineError(
      res.status,
      json.code || "error",
      json.message || `Request failed (${res.status})`,
      json.details,
    );
  }
  return json as T;
}

export const api = {
  ready: () => engine<ReadyInfo>("/ready"),
  list: (includeDeleted = false) =>
    engine<{ documents: DocumentRecord[] }>(`/documents?include_deleted=${includeDeleted}`),
  get: (id: string) => engine<{ document: DocumentRecord }>(`/documents/${id}`),
  events: (id?: string) =>
    engine<{ events: EngineEvent[] }>(id ? `/documents/${id}/events` : "/events"),
  inspect: (id: string, versionId?: string) =>
    engine<{ inspect: DocumentRecord["inspect"] }>(
      `/documents/${id}/inspect${versionId ? `?version_id=${versionId}` : ""}`,
    ),
  upload: async (file: File, expiryDays?: number) => {
    const body = new FormData();
    body.append("file", file, file.name);
    if (expiryDays != null) body.append("expiry_days", String(expiryDays));
    return engine<{ document: DocumentRecord }>("/documents", { method: "POST", body });
  },
  convert: async (file: File) => {
    const body = new FormData();
    body.append("file", file, file.name);
    return engine<{ document: DocumentRecord }>("/convert", { method: "POST", body });
  },
  blank: (title: string) =>
    engine<{ document: DocumentRecord }>(`/documents/blank?title=${encodeURIComponent(title)}`, {
      method: "POST",
    }),
  merge: (ids: string[]) =>
    engine<{ document: DocumentRecord }>("/merge", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ document_ids: ids }),
    }),
  split: (id: string, ranges: string) =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/split`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ ranges }),
    }),
  reorder: (id: string, order: number[]) =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/reorder`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ order }),
    }),
  rotate: (id: string, degrees: number, pages?: number[]) =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/rotate`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ degrees, pages }),
    }),
  compress: (id: string) =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/compress`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({}),
    }),
  watermark: (id: string, text: string, position = "diagonal") =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/watermark`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ text, position }),
    }),
  redact: (id: string, rects: unknown[]) =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/redact`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ rects }),
    }),
  annotate: (id: string, notes: unknown[]) =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/annotate`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ notes }),
    }),
  ocr: (id: string) =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/ocr`, { method: "POST" }),
  remove: (id: string, purge = false) =>
    engine<{ ok: boolean }>(`/documents/${id}?purge=${purge}`, { method: "DELETE" }),
  restore: (id: string) =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/restore`, { method: "POST" }),
  pageUrl: (id: string, page: number, versionId?: string) => {
    const params = new URLSearchParams();
    if (versionId) params.set("version_id", versionId);
    params.set("t", versionId || "orig");
    return `${BASE}/documents/${id}/pages/${page}?${params.toString()}`;
  },
  downloadUrl: (id: string, versionId?: string, original = false) => {
    const params = new URLSearchParams();
    if (versionId) params.set("version_id", versionId);
    if (original) params.set("original", "true");
    const q = params.toString();
    return `${BASE}/documents/${id}/download${q ? `?${q}` : ""}`;
  },
  invite: (id: string, name: string, email?: string) =>
    engine<{ invite: { token: string; invite_path: string; notice: string; name: string } }>(
      `/documents/${id}/sign/invite`,
      {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ name, email }),
      },
    ),
  addField: (id: string, field: Record<string, unknown>) =>
    engine<{ signers: unknown; fields: unknown }>(`/documents/${id}/sign/fields`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(field),
    }),
  signState: (id: string) => engine<{ signers: unknown[]; fields: unknown[] }>(`/documents/${id}/sign`),
  getInvite: (token: string) => engine<{ invite: Record<string, unknown> }>(`/sign/${token}`),
  consent: (token: string, typedName: string) =>
    engine(`/sign/${token}/consent`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ typed_name: typedName, agreed: true }),
    }),
  seal: (id: string) =>
    engine<{ document: DocumentRecord }>(`/documents/${id}/sign/seal`, { method: "POST" }),
  backup: () => engine<{ backup: { id: string; path: string; sha256: string; byte_size: number } }>("/backup", {
    method: "POST",
  }),
  backups: () => engine<{ backups: { id: string; created_at: string; sha256: string; byte_size: number }[] }>("/backups"),
  backupUrl: (id: string) => `${BASE}/backups/${id}/download`,
  exportUrl: () => `${BASE}/export`,
};
