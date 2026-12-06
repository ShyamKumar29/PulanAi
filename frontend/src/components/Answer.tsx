import { useState } from "react";
import { Ban, ChevronRight, CornerDownRight, FilePenLine, Gavel, Repeat2, SearchX, ShieldAlert, ShieldCheck } from "lucide-react";
import type { Answer, Bi, Cell, Finding, Table } from "../api";
import { Ctx, useApp, useT } from "../ctx";
import { CiteTag, RichText, Seal } from "../ui";

const KIND: Record<string, [string, string]> = {
  fact: ["Fact", "தகவல்"], indicator: ["Indicator", "சுட்டிக்காட்டல்"], note: ["Note", "குறிப்பு"],
  advisory: ["Advisory", "ஆலோசனை"], refusal: ["Not answered", "பதில் இல்லை"], action: ["Action", "நடவடிக்கை"],
};

function CellView({ c, caseId }: { c: Cell; caseId: number }) {
  const { L } = useT();
  const v = typeof c.v === "object" ? L(c.v as Bi) : String(c.v);
  if (c.cite)
    return (
      <span className="cellcite">
        <span className={c.mono ? "mono" : ""}>{v}</span>
        <CiteTag caseId={caseId} cite={c.cite} label={`#${c.cite.row}`} />
      </span>
    );
  return <>{v}</>;
}

export function DataTable({ table, caseId }: { table: Table; caseId: number }) {
  const { L, lang } = useT();
  const other = lang === "ta" ? "en" : "ta";
  return (
    <div className={`tbl-wrap ${table.rows.length > 12 ? "tall" : ""}`}>
      <table className="tbl">
        <thead>
          <tr>
            {table.columns.map((c, i) => (
              <th key={i} className={c.num ? "n" : ""}>{L(c)}<small>{c[other]}</small></th>
            ))}
          </tr>
        </thead>
        <tbody>
          {table.rows.map((r, i) => (
            <tr key={i}>
              {r.cells.map((c, j) => {
                const col = table.columns[j] ?? {};
                const num = c.num || col.num, mono = (c.mono || col.mono) && !c.cite;
                const text = !num && !mono && !c.cite ? (typeof c.v === "object" ? L(c.v as Bi) : String(c.v)) : "";
                // short text stays on one line; long text wraps, but not into a narrow 4-line column
                const cls = [num ? "n" : "", mono ? "m" : "", text ? (text.length > 18 ? "t wide" : "t") : "", c.tone === "risk" ? "risk" : c.tone === "ok" ? "ok" : ""];
                return <td key={j} className={cls.join(" ")}><CellView c={c} caseId={caseId} /></td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Bars({ bars }: { bars: NonNullable<Finding["bars"]> }) {
  const max = Math.max(...bars.map((b) => b.value), 1);
  return (
    <div>
      <div className="bars" role="img" aria-label={bars.filter((b) => b.hot).map((b) => `${b.label}: ${b.value}`).join(", ")}>
        {bars.map((b, i) => (
          <div key={b.label} className={`b ${b.hot ? "hot" : ""}`} data-l={`${b.label} · ${b.value}`}
            title={`${b.label}: ${b.value}`} style={{ height: `${(b.value / max) * 100}%`, animationDelay: `${i * 12}ms` }} />
        ))}
      </div>
      <div className="bars-axis"><span>{bars[0]?.label}</span><span>{bars[Math.floor(bars.length / 2)]?.label}</span><span>{bars[bars.length - 1]?.label}</span></div>
    </div>
  );
}

function FindingView({ f, caseId }: { f: Finding; caseId: number }) {
  const { L, t } = useT();
  const icon = f.kind === "advisory" ? <Gavel size={18} className="amber" /> : f.kind === "refusal" ? <Ban size={18} className="coral" /> : null;
  return (
    <section className={`finding ${f.kind}`}>
      <div className="fh">
        {icon}
        <span className="kind">{t(...KIND[f.kind])}</span>
        <h4>{L(f.title)}</h4>
      </div>
      {f.text && <p className={f.kind === "advisory" || f.kind === "refusal" ? "" : "ftext"} style={f.kind === "advisory" || f.kind === "refusal" ? { fontSize: 16.5 } : undefined}>{L(f.text)}</p>}
      {f.bars && <Bars bars={f.bars} />}
      {f.table && <DataTable table={f.table} caseId={caseId} />}
    </section>
  );
}

function Actions({ items, caseId, onDoc }: { items: Finding[]; caseId: number; onDoc: (k: string) => void }) {
  const { L, t } = useT();
  return (
    <div className="actions">
      {items.map((a, i) => (
        <div key={i} className={`action p${a.priority}`} style={{ animationDelay: `${i * 50}ms` }}>
          <span className="nn">{a.n ?? i + 1}</span>
          <div className="stack" style={{ gap: 8 }}>
            <div>
              <h4>{L(a.title)}</h4>
              {a.text && <p>{L(a.text)}</p>}
            </div>
            {(a.cites?.length || a.doc) ? (
              <div className="row wrap" style={{ gap: 8 }}>
                {a.cites?.map((c) => <CiteTag key={`${c.t}${c.id}`} caseId={caseId} cite={c} />)}
                {a.doc === "bank_request" && (
                  <button className="btn sm primary" onClick={() => onDoc("bank_request")}><FilePenLine size={16} /> {t("Draft this notice", "இந்த அறிவிப்பை வரை")}</button>
                )}
              </div>
            ) : null}
          </div>
        </div>
      ))}
    </div>
  );
}

function Trace({ a }: { a: Answer }) {
  const { L, t } = useT();
  const v = a.verification;
  return (
    <div className="metro" aria-label={t("How this answer was made", "இந்தப் பதில் உருவான விதம்")}>
      <div className="stop plan">
        <b>{a.trace.planner === "rules" ? t("planner · rules", "திட்டம் · விதிகள்") : `${t("planner", "திட்டம்")} · ${a.trace.planner}`}</b>
        <span>{L(a.trace.understood) || a.intent}</span>
      </div>
      {a.trace.steps.map((s, i) => (
        <div className="stop" key={i} title={Object.entries(s.args).map(([k, x]) => `${k}=${x}`).join(" ")}>
          <b>{s.tool.replace(/([._])/g, "$1​")}</b>
          <span>{s.rows} {t("rows", "வரிகள்")} · {s.ms} ms</span>
        </div>
      ))}
      <div className="stop ver">
        <b>{t("verifier", "சரிபார்ப்பி")}</b>
        <span>{v.passed}/{v.checked} · {v.ms} ms</span>
      </div>
      <div className="stop ver">
        <b>{t("total", "மொத்தம்")}</b>
        <span>{a.trace.total_ms} ms</span>
      </div>
    </div>
  );
}

export function PendingCard({ q }: { q: string }) {
  const { t } = useT();
  return (
    <article className="answer">
      <div className="qline"><span className="q grow">{q}</span><span className="spinner amber" /></div>
      <div className="body">
        <div className="metro">
          {[t("understanding the question", "கேள்வியைப் புரிந்துகொள்கிறது"), t("running vetted queries", "சரிபார்த்த வினவல்கள்"), t("re-computing every figure", "ஒவ்வொரு எண்ணும் மீண்டும் கணக்கீடு")].map((s, i) => (
            <div key={s} className={`stop ${i === 0 ? "plan" : i === 2 ? "ver" : ""}`} style={{ opacity: 0.5 + i * 0.15 }}><b>{s}</b><span>…</span></div>
          ))}
        </div>
      </div>
    </article>
  );
}

type CardProps = { a: Answer; caseId: number; onAsk: (q: string) => void; onDoc: (k: string) => void };

/** Each card keeps its own language: the language of the question, switchable on the card. */
export default function AnswerCard(props: CardProps) {
  const app = useApp();
  const [lang, setLang] = useState<"en" | "ta">(props.a.lang === "mixed" ? app.lang : props.a.lang);
  return (
    <Ctx.Provider value={{ ...app, lang }}>
      <AnswerBody {...props} lang={lang} setLang={setLang} />
    </Ctx.Provider>
  );
}

function AnswerBody({ a, caseId, onAsk, onDoc, lang, setLang }: CardProps & { lang: "en" | "ta"; setLang: (l: "en" | "ta") => void }) {
    const { L, t } = useT();
    const v = a.verification;
    const actions = a.findings.filter((f) => f.kind === "action");
    const rest = a.findings.filter((f) => f.kind !== "action");
    const remembered = a.trace.followup ? a.trace.entities?.phones?.[0] : undefined;
    const tone = a.status === "answered" ? (a.findings.some((f) => f.kind === "advisory") ? "advisory" : "") : a.status;
    // a refusal or an advisory repeats its message as its only finding: show it once, with its title
    const dup = rest.length === 1 && rest[0].text?.en === a.summary.en;
    const [Icon, colour] = a.status === "answered" ? [ShieldCheck, "var(--cyan)"] : a.status === "advisory" ? [Gavel, "var(--amber)"]
      : a.status === "empty" ? [SearchX, "var(--muted)"] : [Ban, "var(--coral)"];
    return (
      <article className={`answer ${tone}`}>
        <div className="qline">
          <span className="q grow">{a.question}</span>
          <span className="badge plain" title={t("Language of the question", "கேள்வியின் மொழி")}>
            {a.lang === "mixed" ? t("asked in Tanglish", "தங்கிலீஷில் கேட்டது")
              : a.lang === "ta" ? t("asked in Tamil", "தமிழில் கேட்டது") : t("asked in English", "ஆங்கிலத்தில் கேட்டது")}
          </span>
          <div className="seg" role="group" aria-label={t("Answer language", "பதில் மொழி")} style={{ height: 34 }}>
            <button className={lang === "en" ? "on" : ""} onClick={() => setLang("en")}>EN</button>
            <button className={lang === "ta" ? "on" : ""} onClick={() => setLang("ta")}>தமிழ்</button>
          </div>
        </div>
        <div className="body">
          <div className="understood">
            <span>{t("Understood as", "புரிந்தது")}</span>
            <span className="pill">{L(a.trace.understood) || a.intent}</span>
            {a.trace.followup && (
              <span className="pill cyan"><Repeat2 size={14} /> {remembered
                ? t(`follow-up · kept ${remembered} from your last question`, `தொடர் கேள்வி · முந்தைய கேள்வியின் ${remembered} பயன்படுத்தப்பட்டது`)
                : t("follow-up · same topic as your last question", "தொடர் கேள்வி · முந்தைய கேள்வியின் தலைப்பு")}</span>
            )}
            {a.status === "withheld" && <span className="badge risk"><ShieldAlert size={13} /> {t("withheld", "நிறுத்தப்பட்டது")}</span>}
          </div>
          {!dup && <p className="summary"><RichText text={L(a.summary)} /></p>}
          {actions.length > 0 && <Actions items={actions} caseId={caseId} onDoc={onDoc} />}
          {rest.map((f, i) => (
            <FindingView key={i} f={f} caseId={caseId} />
          ))}
          {a.followups.length > 0 && (
            <div className="chips">
              {a.followups.map((f) => (
                <button key={f.en} className="qchip follow" onClick={() => onAsk(L(f))}>
                  <span><CornerDownRight size={14} style={{ verticalAlign: -2, marginRight: 6 }} />{L(f)}</span>
                </button>
              ))}
            </div>
          )}
          <div className="ansfoot">
            {v.checked > 0 ? <Seal passed={v.passed} checked={v.checked} /> : (
              <div className="seal" style={{ color: colour, display: "grid", placeItems: "center" }}>
                <Icon size={46} />
              </div>
            )}
            <div className="stack" style={{ gap: 10, minWidth: 0 }}>
              <Trace a={a} />
              {v.checked > 0 && (
                <details className="more">
                  <summary><ChevronRight size={16} />{t(`The ${v.checked} figures in this answer, each recounted from the rows`, `இந்தப் பதிலில் உள்ள ${v.checked} எண்ணிக்கைகள் — ஒவ்வொன்றும் வரிகளிலிருந்து மீண்டும் எண்ணப்பட்டது`)}</summary>
                  <div className="tbl-wrap tall" style={{ marginTop: 8 }}>
                    <table className="tbl">
                      <thead><tr><th>{t("Figure", "எண்ணிக்கை")}</th><th className="n">{t("Stated", "கூறியது")}</th><th className="n">{t("Recounted", "மீண்டும் எண்ணியது")}</th><th /></tr></thead>
                      <tbody>
                        {v.details.map((x, i) => (
                          <tr key={i}>
                            <td>{L(x.label)}</td>
                            <td className="n">{x.stated}</td>
                            <td className="n">{x.recomputed}</td>
                            <td className={x.ok ? "ok" : "risk"}>{x.ok ? "✓" : "✗"}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </details>
              )}
              {v.checked === 0 && a.status === "answered" && (
                <span className="muted" style={{ fontSize: 14 }}>{t("No computed totals here: each step links to the records it is based on.", "இங்கே கணக்கிட்ட மொத்தங்கள் இல்லை: ஒவ்வொரு படியும் அதன் பதிவுகளுடன் இணைக்கப்பட்டுள்ளது.")}</span>
              )}
              {a.disclaimer && <div className="disclaimer"><ShieldAlert size={16} /> {L(a.disclaimer)}</div>}
            </div>
          </div>
        </div>
      </article>
    );
}
