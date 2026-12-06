import { useEffect, useMemo, useState } from "react";
import { ArrowRight, ChevronRight, DatabaseZap, LayoutGrid, MessageSquareText, Scale, TriangleAlert } from "lucide-react";
import { ApiError, ig, inrPaise, paise, stream, type Bi, type CaseDetail, type FileRow, type Summary } from "../api";
import { useApp, useT } from "../ctx";
import { CountUp } from "../ui";
import { TYPE_LABEL, TypeIcon } from "./ScanStep";
import type { StepId } from "./Workspace";

type St = { status: "waiting" | "working" | "done" | "error"; started?: number; file?: FileRow; error?: Bi };
type Ev = { type: "start"; total: number } | { type: "working"; file_id: number } |
  { type: "file"; file_id: number; file?: FileRow; error?: Bi } | { type: "done" };

function Kpi({ v, l, tone, raw }: { v: number | string; l: string; tone?: string; raw?: boolean }) {
  return (
    <div className={`kpi ${tone ?? ""}`}>
      <div className="v">{typeof v === "number" && !raw ? <CountUp value={v} /> : v}</div>
      <div className="l">{l}</div>
    </div>
  );
}

function SummaryView({ s }: { s: Summary }) {
  const { t, lang } = useT();
  const money = (x?: string) => (x ? inrPaise(paise(x.replace(/,/g, ""))) : "—");
  return (
    <div className="imp-body">
      <div className="kpis">
        <Kpi v={s.rows_read} l={t("rows read", "படித்த வரிகள்")} />
        <Kpi v={s.imported} l={t("imported", "இறக்கப்பட்டவை")} tone="ok" />
        <Kpi v={s.rejected_count} l={t("set aside, with reasons", "காரணத்துடன் ஒதுக்கப்பட்டவை")} tone={s.rejected_count ? "risk" : undefined} />
        <Kpi v={`${s.seconds} s`} l={t("measured import time", "அளந்த இறக்க நேரம்")} />
        {s.kind === "cdr" ? (
          <>
            <Kpi v={s.contacts ?? 0} l={t("distinct other numbers", "தனித்த பிற எண்கள்")} />
            <Kpi v={s.imeis?.length ?? 0} l={t("handsets (IMEI)", "கைபேசிகள் (IMEI)")} />
          </>
        ) : (
          <>
            <Kpi v={money(s.total_debit)} l={t("total debits", "மொத்தப் பற்று")} raw />
            <Kpi v={money(s.total_credit)} l={t("total credits", "மொத்த வரவு")} raw />
          </>
        )}
      </div>
      <div className="row wrap" style={{ gap: 18, fontSize: 15 }}>
        <span><span className="muted">{t("Period", "காலம்")}:</span> <span className="num">{s.date_from} → {s.date_to}</span></span>
        {s.kind === "cdr" && s.target && <span><span className="muted">{t("Target number", "இலக்கு எண்")}:</span> <span className="num cyan">{s.target}</span></span>}
        {s.kind === "cdr" && s.imeis?.length ? <span><span className="muted">IMEI:</span> <span className="num">{s.imeis.join(", ")}</span></span> : null}
        {s.kind === "bank" && (
          <>
            <span><span className="muted">{t("Account", "கணக்கு")}:</span> <span className="num amber">{s.account}</span></span>
            <span><span className="muted">{t("Holder", "உரிமையாளர்")}:</span> <b style={{ fontWeight: 600 }}>{s.holder}</b></span>
            <span><span className="muted">{t("Regd. mobile", "பதிவு கைபேசி")}:</span> <span className="num cyan">{s.reg_mobile ?? "—"}</span></span>
            <span><span className="muted">{t("Opening", "தொடக்க இருப்பு")}:</span> <span className="num">{money(s.opening)}</span></span>
          </>
        )}
      </div>

      {s.balance_breaks?.map((b) => (
        <div className="callout warn" key={b.row}>
          <Scale size={20} />
          <span>
            {t(`Running balance breaks at row ${b.row}: expected ${money(b.expected)}, found ${money(b.found)}. ${money(b.gap.replace("-", ""))} is unexplained — a transaction may be missing from this copy.`,
               `வரி ${b.row} இல் இருப்புத் தொடர்ச்சி உடைகிறது: எதிர்பார்த்தது ${money(b.expected)}, கண்டது ${money(b.found)}. ${money(b.gap.replace("-", ""))} விளக்கமில்லை — இந்த நகலில் ஒரு பரிவர்த்தனை விடுபட்டிருக்கலாம்.`)}
          </span>
        </div>
      ))}
      {s.kind === "bank" && s.balance_breaks?.length === 0 && (
        <div className="faint" style={{ fontSize: 14 }}>{t("Running balance checked on every row: no breaks.", "ஒவ்வொரு வரியிலும் இருப்புத் தொடர்ச்சி சரிபார்க்கப்பட்டது: உடைவு இல்லை.")}</div>
      )}

      <details className="more">
        <summary><ChevronRight size={16} /> {t(`How the file was read: ${s.meta_lines.length} metadata line(s), header on row ${s.header_row}`,
          `கோப்பு படிக்கப்பட்ட விதம்: ${s.meta_lines.length} விவர வரி(கள்), வரி ${s.header_row} இல் தலைப்பு`)}</summary>
        <div className="metalines" style={{ marginTop: 8 }}>
          {s.meta_lines.map((m, i) => <div key={i}><span className="faint">{String(i + 1).padStart(3)}  </span>{m}</div>)}
          <div className="hdr"><span className="faint">{String(s.header_row).padStart(3)}  </span>{s.header.join(" | ")}</div>
        </div>
        <div className="row wrap" style={{ gap: 8, marginTop: 10 }}>
          {Object.entries(s.columns).map(([k, v]) => (
            <span key={k} className="pill"><span className="faint mono" style={{ fontSize: 12 }}>{k}</span> ← {v}</span>
          ))}
        </div>
      </details>

      {s.rejected_count > 0 && (
        <details className="more" open>
          <summary><ChevronRight size={16} /> <span className="coral">{t(`${s.rejected_count} row(s) set aside — not guessed, not silently dropped`, `${s.rejected_count} வரி(கள்) ஒதுக்கப்பட்டன — ஊகிக்கவில்லை, மறைக்கவில்லை`)}</span></summary>
          <div className="tbl-wrap" style={{ marginTop: 8 }}>
            <table className="tbl">
              <thead><tr><th>{t("Row", "வரி")}</th><th>{t("Reason", "காரணம்")}</th><th>{t("Original line", "மூல வரி")}</th></tr></thead>
              <tbody>
                {s.rejected.map((r) => (
                  <tr key={r.row}>
                    <td className="n">{ig(r.row)}</td>
                    <td style={{ minWidth: 260, whiteSpace: "normal" }}>{lang === "ta" ? r.reason_ta : r.reason}</td>
                    <td className="m" style={{ fontSize: 12.5, color: "var(--muted)" }}>{r.raw}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </div>
  );
}

export default function ImportStep({ d, reload, go }: { d: CaseDetail; reload: () => Promise<CaseDetail>; go: (s: StepId) => void }) {
  const { t, L } = useT();
  const { toast, refreshStatus } = useApp();
  const parseable = useMemo(() => d.files.filter((f) => f.confirmed_type === "cdr" || f.confirmed_type === "bank"), [d.files]);
  const kept = d.files.filter((f) => !(f.confirmed_type === "cdr" || f.confirmed_type === "bank"));
  const [st, setSt] = useState<Record<number, St>>(() =>
    Object.fromEntries(parseable.map((f) => [f.id, f.status === "parsed" ? { status: "done", file: f } : { status: "waiting" }])));
  const [running, setRunning] = useState(false);
  const [now, setNow] = useState(performance.now());

  useEffect(() => {
    if (!running) return;
    const iv = setInterval(() => setNow(performance.now()), 100);
    return () => clearInterval(iv);
  }, [running]);

  const run = async () => {
    setRunning(true);
    setSt(Object.fromEntries(parseable.map((f) => [f.id, { status: "waiting" }])));
    try {
      await stream<Ev>(`/cases/${d.case.id}/import`, (e) => {
        if (e.type === "working") setSt((x) => ({ ...x, [e.file_id]: { status: "working", started: performance.now() } }));
        if (e.type === "file")
          setSt((x) => ({ ...x, [e.file_id]: e.error ? { status: "error", error: e.error } : { status: "done", file: e.file } }));
      });
      await reload();
      toast({ en: "Import finished. The records are ready for questions.", ta: "இறக்கம் முடிந்தது. கேள்விகளுக்குப் பதிவுகள் தயார்." });
    } catch (x) {
      if (x instanceof ApiError) toast(x.msg, "err");
    } finally {
      setRunning(false);
      refreshStatus();
    }
  };

  const allDone = parseable.length > 0 && parseable.every((f) => st[f.id]?.status === "done");
  const totalRows = parseable.reduce((s, f) => s + (st[f.id]?.file?.summary?.imported ?? 0), 0);

  return (
    <div className="page">
      <div className="page-head">
        <h1>
          {t("Import records", "பதிவுகளை இறக்கு")}
          <small>{t("Headers are found wherever they sit; metadata lines above them are kept as facts. Bad rows are set aside with the reason.",
                    "தலைப்பு வரி எங்கிருந்தாலும் கண்டறியப்படும்; அதற்கு மேல் உள்ள விவர வரிகள் தகவலாக வைக்கப்படும். பிழையான வரிகள் காரணத்துடன் ஒதுக்கப்படும்.")}</small>
        </h1>
        <button className={`btn lg ${allDone ? "" : "primary"}`} onClick={run} disabled={running || parseable.length === 0}>
          {running ? <span className="spinner" /> : <DatabaseZap size={20} />}
          {allDone ? t("Import again", "மீண்டும் இறக்கு") : t(`Import ${parseable.length} file(s)`, `${parseable.length} கோப்பு(களை) இறக்கு`)}
        </button>
      </div>

      {parseable.map((f, i) => {
        const s = st[f.id] ?? { status: "waiting" };
        const file = s.file ?? f;
        return (
          <section className="imp" key={f.id} style={{ animationDelay: `${i * 60}ms` }}>
            <div className="imp-head">
              <span className={`ficon ${f.confirmed_type}`} style={{ width: 42, height: 42, borderRadius: 10, display: "grid", placeItems: "center", background: "var(--bg-2)", border: "1px solid var(--line)", color: f.confirmed_type === "cdr" ? "var(--cyan)" : "var(--amber)" }}>
                <TypeIcon type={f.confirmed_type ?? ""} />
              </span>
              <div className="grow">
                <div className="mono" style={{ fontWeight: 600, fontSize: 15 }}>{f.rel_path}</div>
                <div className="muted" style={{ fontSize: 14 }}>{t(...(TYPE_LABEL[f.confirmed_type ?? "unknown"]))}{file.provider ? ` · ${file.provider}` : ""}</div>
              </div>
              {s.status === "waiting" && <span className="badge plain">{t("waiting", "காத்திருக்கிறது")}</span>}
              {s.status === "working" && (
                <span className="badge medium"><span className="spinner" style={{ width: 12, height: 12 }} /> {t("reading", "படிக்கிறது")} {(((now - (s.started ?? now)) / 1000)).toFixed(1)} s</span>
              )}
              {s.status === "done" && <span className="badge ok">{t("imported", "இறக்கப்பட்டது")}</span>}
              {s.status === "error" && <span className="badge risk"><TriangleAlert size={12} /> {t("not imported", "இறக்கப்படவில்லை")}</span>}
            </div>
            {s.status === "working" && <div className="imp-body"><div className="progress"><i /></div><span className="muted" style={{ fontSize: 14.5 }}>{t("Finding the header, checking every row, writing to the local database…", "தலைப்பைக் கண்டறிந்து, ஒவ்வொரு வரியையும் சரிபார்த்து, உள்ளூர் தரவுத்தளத்தில் எழுதுகிறது…")}</span></div>}
            {s.status === "error" && <div className="imp-body"><div className="callout risk"><TriangleAlert size={20} /><span>{L(s.error)}</span></div></div>}
            {s.status === "done" && file.summary && <SummaryView s={file.summary} />}
          </section>
        );
      })}

      {kept.length > 0 && (
        <div className="panel tight">
          <div className="eyebrow" style={{ marginBottom: 10 }}>{t("Kept, fingerprinted, not parsed", "வைக்கப்பட்டவை · கைரேகையுடன் · படிக்கப்படவில்லை")}</div>
          <div className="stack" style={{ gap: 8 }}>
            {kept.map((f) => (
              <div key={f.id} className="row" style={{ alignItems: "flex-start" }}>
                <span className="muted" style={{ marginTop: 2 }}><TypeIcon type={f.confirmed_type ?? f.detected_type} size={18} /></span>
                <span className="mono" style={{ fontSize: 14, minWidth: 260 }}>{f.rel_path}</span>
                <span className="muted" style={{ fontSize: 14 }}>{L(f.detect_reason)}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {allDone && !running && (
        <div className="panel row wrap" style={{ gap: 16, borderColor: "color-mix(in srgb, var(--mint) 45%, transparent)" }}>
          <div className="grow">
            <h3>{t(`${ig(totalRows)} records are in the local database.`, `${ig(totalRows)} பதிவுகள் உள்ளூர் தரவுத்தளத்தில் உள்ளன.`)}</h3>
            <p className="muted">{t("Start with the indicator board, or ask your own question.", "சுட்டிக்காட்டி பலகையில் தொடங்குங்கள், அல்லது உங்கள் கேள்வியைக் கேளுங்கள்.")}</p>
          </div>
          <button className="btn lg" onClick={() => go("board")}><LayoutGrid size={20} /> {t("Indicator board", "சுட்டிக்காட்டி பலகை")}</button>
          <button className="btn primary lg" onClick={() => go("ask")}><MessageSquareText size={20} /> {t("Ask a question", "கேள்வி கேள்")} <ArrowRight size={18} /></button>
        </div>
      )}
    </div>
  );
}
