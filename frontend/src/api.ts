// Thin client for the local PulanAI API (same origin, session cookie). Errors carry the server's bilingual message.

export type Bi = { en: string; ta: string };
export type Lang = "en" | "ta";

export type User = { id: number; username: string; display_name: string; rank_title: string; station: string; role: "io" | "admin" };
export type Status = { bind: string; postgres: string; offline: boolean; audit: { entries: number; head: string | null }; planner: string };
export type Case = {
  id: number; cr_no: string; title: string; station: string; folder: string | null;
  files: number; parsed: number; questions: number; created_at: string;
};
export type Cite = { t: "cdr" | "txn"; id: number; file: string; row: number };
export type Cell = { v: string | Bi | number; cite?: Cite; mono?: boolean; tone?: string; num?: boolean };
export type Col = Bi & { mono?: boolean; num?: boolean };
export type Table = { columns: Col[]; rows: { cells: Cell[] }[] };
export type Finding = {
  kind: "fact" | "indicator" | "note" | "action" | "advisory" | "refusal";
  title: Bi; text?: Bi; table?: Table; bars?: { label: string; value: number; hot: boolean }[];
  cites?: Cite[]; priority?: number; doc?: string | null; n?: number;
};
export type Step = { tool: string; args: Record<string, string>; rows: number; ms: number };
export type Answer = {
  id?: number; intent: string; status: "answered" | "refused" | "withheld" | "advisory" | "empty"; lang: "en" | "ta" | "mixed";
  summary: Bi; findings: Finding[];
  verification: { checked: number; passed: number; ms: number; details: { label: Bi; stated: string; recomputed: string; ok: boolean }[] };
  trace: { planner: string; matched: string | null; understood: Bi | null; followup: boolean; total_ms: number; steps: Step[];
           entities: { phones?: string[]; accounts?: string[]; imeis?: string[]; hours?: number[] | null } | null };
  followups: Bi[]; headline: Bi | null; count: number | null; disclaimer: Bi | null; question: string;
};
export type FileRow = {
  id: number; rel_path: string; size_bytes: number; sha256: string; detected_type: string; confirmed_type: string | null;
  detect_reason: Bi; provider: string | null; target: string | null; holder: string | null; reg_mobile: string | null;
  status: string; summary: Summary | null; first_read: string | null;
};
export type Summary = {
  kind: "cdr" | "bank"; header_row: number; header: string[]; meta_lines: string[]; columns: Record<string, string>;
  rows_read: number; imported: number; rejected_count: number; seconds: string; date_from: string | null; date_to: string | null;
  rejected: { row: number; reason: string; reason_ta: string; raw: string }[];
  target?: string; contacts?: number; imeis?: string[];
  account?: string; holder?: string; reg_mobile?: string; opening?: string; total_debit?: string; total_credit?: string;
  balance_breaks?: { row: number; expected: string; found: string; gap: string }[];
};
export type Memory = { key: string; value: string; source: string; updated: string };
export type Output = { id: number; kind: string; version: number; file: string; sha256: string; created_at: string; preview?: string[] };
export type CaseDetail = { case: Case; files: FileRow[]; stats: { cdr: number; txn: number; rejects: number };
                           memory: Memory[]; chat: Answer[]; outputs: Output[] };
export type Card = { intent: string; severity: "high" | "medium" | "low" | "none"; count: number; headline: Bi; summary: Bi;
                     question: Bi; verified: string };
export type TrailNode = { ts: string; cite: Cite };
export type Trail = {
  src?: Bi; src_mobile?: string | null; dst?: Bi[]; total?: string; onward_total?: string;
  episodes: {
    call: (TrailNode & { from: string; to: string; dur: Bi; gap_min: string }) | null;
    pay: TrailNode & { amount: string; raw: string; mode: string; ref: string };
    credit: TrailNode & { delay_s: number };
    onward: (TrailNode & { amount: string; raw: string; kind: "transfer" | "cash" | "back"; label: Bi; mode: string; after_min: string })[];
  }[];
  calls?: { ts: string; what: Bi; cite: Cite; linked: boolean }[];
};
export type Evidence = {
  file: string; provider: string | null; type: string; row: number; header_row: number | null;
  fields: { col: string; val: string }[]; lines: { n: number; text: string; hit: boolean }[];
  sha_first: string; first_read: string; sha_now: string; intact: boolean; hash_ms: number;
};
export type Browse = { path: string; parent: string | null; dirs: { name: string; path: string }[]; files: number };
export type Demo = { cr_no: string; title: string; station: string; complainant_name: string; complainant_mobile: string;
                     folder: string; demo_root: string };
export type AuditEntry = { seq: number; ts: string; user: string; role: string; action: string; case_id: number | null;
                           detail: Record<string, unknown>; hash: string; prev: string };

export class ApiError extends Error {
  status: number;
  code: string;
  msg: Bi;
  constructor(status: number, code: string, msg: Bi) {
    super(msg.en);
    this.status = status;
    this.code = code;
    this.msg = msg;
  }
}

// App registers these: a 423 shows the lock screen, a 401 returns to sign-in.
export const hooks: { onLocked: () => void; onSignedOut: () => void } = { onLocked: () => {}, onSignedOut: () => {} };

async function fail(r: Response, path: string): Promise<never> {
  let d: { code?: string; en?: string; ta?: string } = {};
  try {
    const j = await r.json();
    d = typeof j.detail === "object" && j.detail ? j.detail : { en: String(j.detail ?? r.statusText) };
  } catch {
    /* not JSON */
  }
  const err = new ApiError(r.status, d.code ?? `http_${r.status}`, {
    en: d.en ?? `Request failed (${r.status}).`,
    ta: d.ta ?? d.en ?? `கோரிக்கை தோல்வி (${r.status}).`,
  });
  if (r.status === 423) hooks.onLocked();
  if (r.status === 401 && !["/login", "/unlock"].includes(path)) hooks.onSignedOut();
  throw err;
}

export async function api<T>(path: string, body?: unknown, method?: string): Promise<T> {
  const r = await fetch(`/api${path}`, {
    method: method ?? (body === undefined ? "GET" : "POST"),
    headers: body === undefined ? {} : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "same-origin",
  });
  if (!r.ok) return fail(r, path);
  return r.json() as Promise<T>;
}

/** POST to a streaming endpoint and hand each NDJSON event to `onEvent` as it arrives. */
export async function stream<E>(path: string, onEvent: (e: E) => void): Promise<void> {
  const r = await fetch(`/api${path}`, { method: "POST", credentials: "same-origin" });
  if (!r.ok || !r.body) return fail(r, path);
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim();
      buf = buf.slice(i + 1);
      if (line) onEvent(JSON.parse(line) as E);
    }
  }
  if (buf.trim()) onEvent(JSON.parse(buf) as E);
}

// ---------------------------------------------------------------- formatting helpers
/** Indian digit grouping: 100000 -> 1,00,000 */
export function ig(n: number): string {
  const s = Math.abs(Math.trunc(n)).toString();
  if (s.length <= 3) return (n < 0 ? "-" : "") + s;
  const tail = s.slice(-3);
  let head = s.slice(0, -3);
  const parts: string[] = [];
  while (head.length > 2) {
    parts.unshift(head.slice(-2));
    head = head.slice(0, -2);
  }
  if (head) parts.unshift(head);
  return (n < 0 ? "-" : "") + parts.join(",") + "," + tail;
}

/** Rupees from a decimal string, using whole paise so sums stay exact. */
export function paise(raw: string): number {
  const [r, p = ""] = raw.split(".");
  return Number(r) * 100 + Number((p + "00").slice(0, 2)) * (raw.startsWith("-") ? -1 : 1);
}
export function inrPaise(p: number): string {
  const rupees = Math.trunc(p / 100);
  const rest = Math.abs(p % 100);
  return "₹" + ig(rupees) + (rest ? "." + String(rest).padStart(2, "0") : "");
}
export function bytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}
