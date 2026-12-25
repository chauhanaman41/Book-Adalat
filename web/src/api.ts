export type Locale = "en-IN" | "hi-IN";
export type Mode = "nonfiction" | "fiction" | "reflection";
export type MediaKind = "charge" | "verdict";
export type MediaStatus = "absent" | "pending" | "ready" | "unavailable" | "expired";

export interface EvidenceLine {
  id: string;
  text: string;
}

export interface Charge {
  line_id: string | null;
  quote: string | null;
  question: string;
}

export interface PassageVerdict {
  rubric: "passage_v1";
  relevance: number;
  evidence: number;
  reasoning: number;
  total: number;
  strength: string;
  missed_id: string | null;
  missed_quote: string | null;
  feedback: string;
  next_read: string;
}

export interface ReflectionVerdict {
  rubric: "reflection_v1";
  relevance: number;
  specificity: number;
  reasoning: number;
  total: number;
  strength: string;
  missed_id: null;
  missed_quote: null;
  feedback: string;
  next_read: string;
}

export type Verdict = PassageVerdict | ReflectionVerdict;

export interface CaptionEntry {
  kind: MediaKind;
  target_locale: Locale;
  romanize: boolean;
  status: "pending" | "ready" | "unavailable";
  text: string | null;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  retryable: boolean;
  request_id: string;
  retry_after_seconds: number | null;
  reset_at?: string;
}

export interface CaseSnapshot {
  id: string;
  series_id: string;
  round: number;
  version: number;
  phase:
    | "parsing"
    | "evidence_review"
    | "charging"
    | "charge_review"
    | "awaiting_defence"
    | "transcribing"
    | "transcript_review"
    | "judging"
    | "decided"
    | "failed";
  mode: Mode;
  subject: string | null;
  speech: boolean;
  scheduled: boolean;
  note: string | null;
  source: "sample" | "starter" | "note" | "photo" | "text";
  demo: boolean;
  page_locale: Locale | null;
  court_locale: Locale;
  evidence: EvidenceLine[];
  charge: Charge | null;
  transcript: string | null;
  reaction: "addressed" | "uncertain" | null;
  warnings: string[];
  auxiliary_errors: Record<string, ApiErrorBody>;
  verdict: Verdict | null;
  media: Record<MediaKind, MediaStatus>;
  captions: CaptionEntry[];
  next_due_at: string | null;
  is_due: boolean;
  error: ApiErrorBody | null;
  allowed_actions: string[];
}

export interface CaseSummary {
  id: string;
  series_id: string;
  round: number;
  phase: string;
  version: number;
  mode: Mode;
  source: string;
  next_due_at: string | null;
  is_due: boolean;
}

export interface Capabilities {
  modes: Mode[];
  locales: Locale[];
  sample_available: boolean;
  local_practice_available: boolean;
  paid_available: boolean;
  budgets_configured: boolean;
  rate_card_expired: boolean;
  rate_card_expires_at: string;
  recording_available: boolean;
  provider_mode: "fake" | "live";
  demo_clock_enabled: boolean;
  prism_enabled: boolean;
  captions_enabled: boolean;
  gemini_enabled: boolean;
  speech_voices_configured: Record<string, { prosecutor: boolean; judge: boolean }>;
}

export interface SessionInfo {
  expires_at: string;
  csrf_token: string;
  capabilities: Capabilities;
}

export interface StarterPreview {
  id: string;
  title?: string;
  locale: Locale;
  mode: "nonfiction" | "fiction";
  subject: string | null;
  text: string;
  question: string;
}

export class ApiClientError extends Error {
  status: number;
  detail: ApiErrorBody;

  constructor(status: number, detail: ApiErrorBody) {
    super(detail.message || detail.code);
    this.status = status;
    this.detail = detail;
  }
}

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");

const OFFLINE_MESSAGE =
  "The reading service isn’t connected right now. You can browse free cards and try the walkthrough — feedback unlocks as soon as the server is connected.";

function offlineError(status = 503): ApiClientError {
  return new ApiClientError(status, {
    code: "backend_offline",
    message: OFFLINE_MESSAGE,
    retryable: true,
    request_id: "",
    retry_after_seconds: null,
  });
}

function makeUuid(): string {
  if (typeof crypto !== "undefined" && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

let csrfToken = "";

function isJsonResponse(resp: Response): boolean {
  const ct = (resp.headers.get("content-type") ?? "").toLowerCase();
  return ct.includes("application/json");
}

function friendlyStatusMessage(status: number): string {
  if (status === 401) return "Your reading session expired. Please refresh the page to start fresh.";
  if (status === 403) return "We couldn’t verify this request. Please refresh the page and try again.";
  if (status === 404) return "We couldn’t find that reading note anymore.";
  if (status === 409) return "That step already finished or isn’t available right now.";
  if (status === 410) return "That audio clip has expired. Click play again to generate a fresh one.";
  if (status === 412) return "This page updated in another tab. Refresh to load the latest version.";
  if (status === 413) return "That file is too large. Please try a smaller photo or shorter clip.";
  if (status === 415) return "Please upload a JPEG/PNG photo or a short voice recording.";
  if (status === 422) return "Please double-check what you entered and try again.";
  if (status === 429) return "Daily practice limit reached for now. Please try again a little later.";
  return "Something went wrong while reaching the reading service. Please try again in a moment.";
}

async function parseError(resp: Response): Promise<ApiClientError> {
  if (isJsonResponse(resp)) {
    try {
      const data = await resp.json();
      if (data && data.error) {
        return new ApiClientError(resp.status, data.error as ApiErrorBody);
      }
    } catch {
      // Fall through to calm human message.
    }
  } else {
    // HTML fallback page returned instead of a backend API response.
    return offlineError(resp.status);
  }
  return new ApiClientError(resp.status, {
    code: "http_error",
    message: friendlyStatusMessage(resp.status),
    retryable: resp.status >= 500,
    request_id: "",
    retry_after_seconds: null,
  });
}

async function parseSuccessJson<T>(resp: Response): Promise<T> {
  if (!isJsonResponse(resp)) {
    throw offlineError(resp.status);
  }
  try {
    return (await resp.json()) as T;
  } catch {
    throw offlineError(resp.status);
  }
}

// Retain only a digest and UUID for ambiguous writes. A successful identical
// submission later is a new intent. Never store passages or files in browser storage.
const uncertain = new Map<string, {key: string; until: number}>();

async function digest(bytes: BufferSource): Promise<string> {
  return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes))).join("-");
}

async function fingerprint(path: string, init: RequestInit, headers: Record<string, string>) {
  const fields: unknown[] = [csrfToken, path, init.method, headers["If-Match"]];
  if (init.body instanceof FormData) {
    for (const [name, value] of init.body.entries()) {
      fields.push([name, typeof value === "string" ? value : [value.type, await digest(await value.arrayBuffer())]]);
    }
  } else fields.push(init.body);
  return digest(new TextEncoder().encode(JSON.stringify(fields)));
}

async function send<T>(path: string, init: RequestInit, headers: Record<string, string>): Promise<T> {
  const id = headers["Idempotency-Key"] ? await fingerprint(path, init, headers) : "";
  if (id) {
    const now = Date.now();
    for (const [key, entry] of uncertain) if (entry.until <= now) uncertain.delete(key);
    const pending = uncertain.get(id);
    if (pending) headers["Idempotency-Key"] = pending.key;
    else uncertain.set(id, {key: headers["Idempotency-Key"], until: now + 23 * 3600000});
  }
  for (let attempt = 0; ; attempt++) {
    let resp: Response;
    try {
      resp = await fetch(API_BASE + path, { ...init, headers, credentials: "include", signal: AbortSignal.timeout(30000) });
    } catch {
      if (id && attempt === 0) continue;
      throw offlineError(0);
    }
    if (!resp.ok) {
      if (resp.status < 500 && resp.status !== 408) uncertain.delete(id);
      throw await parseError(resp);
    }
    const data = resp.status === 204 ? undefined as T : await parseSuccessJson<T>(resp);
    uncertain.delete(id);
    if (init.method === "DELETE") uncertain.clear();
    return data;
  }
}

async function reqJson<T>(
  path: string,
  opts: {
    method?: string;
    body?: unknown;
    version?: number;
    useCsrf?: boolean;
    idempotent?: boolean;
  } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (opts.useCsrf !== false && csrfToken) {
    headers["X-CSRF-Token"] = csrfToken;
  }
  if (opts.idempotent) {
    headers["Idempotency-Key"] = makeUuid();
  }
  if (opts.version !== undefined) {
    headers["If-Match"] = `"${opts.version}"`;
  }
  return send<T>(path, {
    method: opts.method ?? "GET",
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  }, headers);
}

async function reqForm<T>(
  path: string,
  form: FormData,
  opts: { version?: number } = {},
): Promise<T> {
  const headers: Record<string, string> = {
    "Idempotency-Key": makeUuid(),
  };
  if (csrfToken) {
    headers["X-CSRF-Token"] = csrfToken;
  }
  if (opts.version !== undefined) {
    headers["If-Match"] = `"${opts.version}"`;
  }
  return send<T>(path, { method: "POST", body: form }, headers);
}

let pendingSession: Promise<SessionInfo> | undefined;

export const api = {
  async bootstrap(): Promise<SessionInfo> {
    const info = await (pendingSession ??= reqJson<SessionInfo>("/api/v1/session", {
      method: "POST",
      useCsrf: false,
      idempotent: false,
    }).finally(() => { pendingSession = undefined; }));
    csrfToken = info.csrf_token;
    return info;
  },

  async deleteSession(): Promise<void> {
    await reqJson<void>("/api/v1/session", { method: "DELETE" });
    csrfToken = "";
  },

  async listStarters(): Promise<StarterPreview[]> {
    const res = await reqJson<{ items: StarterPreview[] }>("/api/v1/starters", {
      useCsrf: false,
    });
    return res.items;
  },

  async listCases(due = false): Promise<CaseSummary[]> {
    const qs = due ? "?due=true&limit=50" : "?limit=50";
    const res = await reqJson<{ items: CaseSummary[]; next_cursor: string | null }>(
      `/api/v1/cases${qs}`,
      { useCsrf: false },
    );
    return res.items;
  },

  async getCase(caseId: string): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}`, { useCsrf: false });
  },

  async createSample(
    opts: { demo?: boolean; scheduled?: boolean; speech?: boolean } = {},
  ): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>("/api/v1/cases/sample", {
      method: "POST",
      body: {
        demo: Boolean(opts.demo),
        scheduled: Boolean(opts.scheduled),
        speech: Boolean(opts.speech),
      },
      idempotent: true,
    });
  },

  async createQuick(opts: {
    starter_id?: string;
    note?: string;
    court_locale?: Locale;
    speech?: boolean;
    scheduled?: boolean;
  }): Promise<CaseSnapshot> {
    const body: Record<string, unknown> = {
      court_locale: opts.court_locale ?? "en-IN",
      speech: Boolean(opts.speech),
      scheduled: Boolean(opts.scheduled),
    };
    if (opts.starter_id !== undefined) body.starter_id = opts.starter_id;
    if (opts.note !== undefined) {
      body.note = opts.note;
    }
    return reqJson<CaseSnapshot>("/api/v1/cases/quick", {
      method: "POST",
      body,
      idempotent: true,
    });
  },

  async createTextCase(opts: {
    text: string;
    mode: "nonfiction" | "fiction";
    page_locale: Locale;
    court_locale: Locale;
    subject?: string;
    speech?: boolean;
    scheduled?: boolean;
  }): Promise<CaseSnapshot> {
    const body: Record<string, unknown> = {
      text: opts.text,
      mode: opts.mode,
      page_locale: opts.page_locale,
      court_locale: opts.court_locale,
      speech: Boolean(opts.speech),
      scheduled: Boolean(opts.scheduled),
    };
    if (opts.mode === "fiction" && opts.subject) {
      body.subject = opts.subject;
    }
    return reqJson<CaseSnapshot>("/api/v1/cases", {
      method: "POST",
      body,
      idempotent: true,
    });
  },

  async createPhotoCase(opts: {
    file: File;
    parse: boolean;
    mode: "nonfiction" | "fiction";
    page_locale: Locale;
    court_locale: Locale;
    subject?: string;
    scheduled?: boolean;
  }): Promise<CaseSnapshot> {
    const form = new FormData();
    form.append("file", opts.file);
    form.append("parse", opts.parse ? "true" : "false");
    form.append("mode", opts.mode);
    form.append("page_locale", opts.page_locale);
    form.append("court_locale", opts.court_locale);
    form.append("scheduled", opts.scheduled ? "true" : "false");
    if (opts.mode === "fiction" && opts.subject) {
      form.append("subject", opts.subject);
    }
    return reqForm<CaseSnapshot>("/api/v1/cases", form);
  },

  async replaceEvidence(caseId: string, version: number, text: string): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/evidence`, {
      method: "POST",
      body: { text },
      version,
      idempotent: true,
    });
  },

  async editCharge(
    caseId: string,
    version: number,
    question: string,
    lineId: string | null,
  ): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/charge`, {
      method: "PATCH",
      body: { question, line_id: lineId },
      version,
      idempotent: true,
    });
  },

  async lockCharge(caseId: string, version: number): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/lock`, {
      method: "POST",
      body: {},
      version,
      idempotent: true,
    });
  },

  async submitAnswer(
    caseId: string,
    version: number,
    text: string,
    reactionRequested = false,
  ): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/answer`, {
      method: "POST",
      body: { text, reaction_requested: reactionRequested },
      version,
      idempotent: true,
    });
  },

  async submitTextDefence(caseId: string, version: number, text: string): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/defences`, {
      method: "POST",
      body: { text },
      version,
      idempotent: true,
    });
  },

  async submitAudioDefence(caseId: string, version: number, blob: Blob): Promise<CaseSnapshot> {
    const form = new FormData();
    form.append("file", blob, "defence.webm");
    return reqForm<CaseSnapshot>(`/api/v1/cases/${caseId}/defences`, form, { version });
  },

  async confirmTranscript(
    caseId: string,
    version: number,
    text: string,
    reactionRequested = false,
  ): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/confirm`, {
      method: "POST",
      body: { text, reaction_requested: reactionRequested },
      version,
      idempotent: true,
    });
  },

  async requestMedia(caseId: string, version: number, kind: MediaKind): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/media/${kind}`, {
      method: "POST",
      body: {},
      version,
      idempotent: true,
    });
  },

  async fetchMediaObjectUrl(caseId: string, kind: MediaKind): Promise<string> {
    const resp = await fetch(`${API_BASE}/api/v1/cases/${caseId}/media/${kind}`, {
      credentials: "include",
    });
    if (!resp.ok) {
      throw await parseError(resp);
    }
    const ct = (resp.headers.get("content-type") ?? "").toLowerCase();
    if (!ct.includes("audio")) {
      throw offlineError(resp.status);
    }
    const blob = await resp.blob();
    return URL.createObjectURL(blob);
  },

  async requestCaptions(
    caseId: string,
    version: number,
    kind: MediaKind,
    targetLocale: Locale,
    romanize: boolean,
  ): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/captions`, {
      method: "POST",
      body: { kind, target_locale: targetLocale, romanize },
      version,
      idempotent: true,
    });
  },

  async retryCase(caseId: string, version: number): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/retry`, {
      method: "POST",
      body: {},
      version,
      idempotent: true,
    });
  },

  async createAppeal(caseId: string, version: number, text?: string): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/appeals`, {
      method: "POST",
      body: text ? { text } : {},
      version,
      idempotent: true,
    });
  },

  async advanceDemo(caseId: string, version: number): Promise<CaseSnapshot> {
    return reqJson<CaseSnapshot>(`/api/v1/cases/${caseId}/advance`, {
      method: "POST",
      body: {},
      version,
      idempotent: true,
    });
  },

  async deleteSeries(seriesId: string): Promise<void> {
    await reqJson<void>(`/api/v1/series/${seriesId}`, { method: "DELETE" });
  },
};
