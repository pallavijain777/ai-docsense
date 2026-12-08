// Thin client for the DocSense API (proxied same-origin under /api).

/** A passage in a document. */
export type Place = { page: number; page_end: number; quote: string; char_start: number; char_end: number };

export type Citation = {
  n: number;
  document_id: string;
  document_title: string;
  page: number;
  page_end: number;
  quote: string;
  char_start: number;
  char_end: number;
  places?: Place[]; // one per [S#] in the answer, in order (answers saved before December 2026 have none)
  score: number;
};

export type Workspace = {
  slug: string;
  name: string;
  doc_type: string;
  description: string;
  is_public_demo: boolean;
  role: string;
  can_edit: boolean;
  documents: number;
  persona: string | null;
  personas: { key: string; label: string }[];
  agents: string[];
};

export type FieldDef = { id: string; key: string; label: string; type: string; instructions?: string };

export type ExtractedValue = {
  id: string;
  value: unknown;
  confidence: number;
  page: number | null;
  quote: string | null;
  char_start: number | null;
  char_end: number | null;
  status: "auto_accepted" | "needs_review" | "approved" | "corrected" | "rejected" | "not_found";
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function handle<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      // FastAPI validation errors arrive as a list of {msg}; everything else as a string
      msg = Array.isArray(body.detail)
        ? body.detail.map((d: { msg?: string }) => (d.msg ?? "").replace(/^Value error, /, "")).join("; ")
        : body.detail ?? msg;
    } catch {}
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T>(path: string) => fetch(`/api/v1${path}`, { cache: "no-store" }).then((r) => handle<T>(r)),
  post: <T>(path: string, body?: unknown) =>
    fetch(`/api/v1${path}`, {
      method: "POST",
      headers: body ? { "Content-Type": "application/json" } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    }).then((r) => handle<T>(r)),
  put: <T>(path: string, body: unknown) =>
    fetch(`/api/v1${path}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then((r) => handle<T>(r)),
  upload: <T>(path: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return fetch(`/api/v1${path}`, { method: "POST", body: fd }).then((r) => handle<T>(r));
  },
};

export type Me = { id: string; display_name: string; is_demo: boolean; email: string | null };

export type WorkspaceSummary = {
  slug: string; name: string; doc_type: string; description: string; is_public_demo: boolean; role: string;
  created_at: string; template: string | null;
};

/** Make sure the visitor has a session: an existing account/guest, or a new anonymous guest. */
export async function ensureSession(): Promise<Me> {
  const me = await api.get<{ user: Me | null }>("/me");
  if (me.user) return me.user;
  return (await api.post<{ user: Me }>("/auth/demo-login")).user;
}

export const auth = {
  register: (email: string, password: string, display_name: string) =>
    api.post<{ user: Me & { upgraded_guest: boolean } }>("/auth/register", { email, password, display_name }),
  login: (email: string, password: string) => api.post<{ user: Me }>("/auth/login", { email, password }),
  logout: () => api.post("/auth/logout"),
};

export type AskEvent = { event: string; data: any };

/** POST a question and yield server-sent events as they arrive. */
export async function* askStream(slug: string, question: string): AsyncGenerator<AskEvent> {
  const res = await fetch(`/api/v1/w/${slug}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify({ question }),
  });
  if (!res.ok || !res.body) {
    let msg = res.statusText;
    try {
      msg = (await res.json()).detail ?? msg;
    } catch {}
    throw new ApiError(res.status, msg);
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
    let idx;
    while ((idx = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, idx);
      buf = buf.slice(idx + 2);
      let event = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) event = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
      }
      if (data.length) yield { event, data: JSON.parse(data.join("\n")) };
    }
  }
}

export const fmtUsd = (n: number | string | null | undefined, digits = 4) =>
  n == null ? "–" : `$${Number(n).toFixed(digits)}`;
