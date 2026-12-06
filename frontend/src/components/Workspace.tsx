import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Brain, Check } from "lucide-react";
import { api, ig, type CaseDetail } from "../api";
import { useApp, useT } from "../ctx";
import FolderStep from "./FolderStep";
import ScanStep from "./ScanStep";
import ImportStep from "./ImportStep";
import AskStep from "./AskStep";
import Board from "./Board";
import Trail from "./Trail";
import Documents from "./Documents";
import MemoryStep from "./MemoryStep";

export type StepId = "folder" | "scan" | "import" | "ask" | "board" | "trail" | "docs" | "memory";

export default function Workspace(p: {
  caseId: number; step: StepId; setStep: (s: StepId, replace?: boolean) => void;
  onTitle: (x: { cr: string; title: string }) => void; onMissing: () => void; chrome: ReactNode;
}) {
  const { t } = useT();
  const { refreshStatus } = useApp();
  const { caseId, onTitle } = p;
  const onMissing = useRef(p.onMissing);
  onMissing.current = p.onMissing;
  const [d, setD] = useState<CaseDetail | null>(null);
  const [pendingQ, setPendingQ] = useState<string | null>(null);
  const [pendingDoc, setPendingDoc] = useState<string | null>(null);

  const reload = useCallback(async () => {
    const x = await api<CaseDetail>(`/cases/${caseId}`);
    setD(x);
    onTitle({ cr: x.case.cr_no, title: x.case.title });
    refreshStatus();                      // the action that led here (create, link, note...) added an audit entry
    return x;
  }, [caseId, onTitle, refreshStatus]);

  useEffect(() => {
    reload().catch((e) => e.status === 404 && onMissing.current());
  }, [reload]);

  useEffect(() => {
    document.querySelector(".main")?.scrollTo({ top: 0, behavior: "instant" });   // each step starts at its top
  }, [p.step]);

  const files = d?.files ?? [];
  const confirmed = files.length > 0 && files.every((f) => f.confirmed_type);
  const parseable = files.filter((f) => f.confirmed_type === "cdr" || f.confirmed_type === "bank");
  const imported = parseable.length > 0 && parseable.every((f) => f.status === "parsed");
  const anyParsed = files.some((f) => f.status === "parsed");

  const steps: { id: StepId; en: string; ta: string; done?: boolean; on: boolean }[] = [
    { id: "folder", en: "Case folder", ta: "வழக்குக் கோப்புறை", done: !!d?.case.folder, on: true },
    { id: "scan", en: "Scan & confirm", ta: "ஸ்கேன் & உறுதிசெய்", done: confirmed, on: !!d?.case.folder },
    { id: "import", en: "Import records", ta: "பதிவுகளை இறக்கு", done: imported, on: confirmed },
    { id: "ask", en: "Ask", ta: "கேள்வி கேள்", done: (d?.chat.length ?? 0) > 0, on: anyParsed },
    { id: "board", en: "Indicators", ta: "சுட்டிக்காட்டிகள்", on: anyParsed },
    { id: "trail", en: "Money trail", ta: "பணப் பாதை", on: anyParsed },
    { id: "docs", en: "Documents", ta: "ஆவணங்கள்", done: (d?.outputs.length ?? 0) > 0, on: anyParsed },
  ];
  const cur = steps.find((s) => s.id === p.step);

  // a step that is not open yet (say, from an old link) falls back to the first unfinished one
  useEffect(() => {
    if (d && cur && !cur.on) p.setStep((steps.find((s) => s.on && !s.done) ?? steps[0]).id, true);
  });

  const go = (s: StepId) => p.setStep(s);
  const ask = (q: string) => {
    setPendingQ(q);
    go("ask");
  };

  let pane: ReactNode = null;
  if (d) {
    if (p.step === "folder") pane = <FolderStep d={d} reload={reload} onDone={() => go("scan")} />;
    else if (p.step === "scan") pane = <ScanStep d={d} reload={reload} onDone={() => go("import")} />;
    else if (p.step === "import") pane = <ImportStep d={d} reload={reload} go={go} />;
    else if (p.step === "ask")
      pane = <AskStep d={d} reload={reload} pendingQ={pendingQ} clearPending={() => setPendingQ(null)}
        onDoc={(k) => { setPendingDoc(k); go("docs"); }} />;
    else if (p.step === "board") pane = <Board d={d} onAsk={ask} />;
    else if (p.step === "trail") pane = <Trail d={d} onAsk={ask} />;
    else if (p.step === "docs") pane = <Documents d={d} reload={reload} pending={pendingDoc} clearPending={() => setPendingDoc(null)} />;
    else if (p.step === "memory") pane = <MemoryStep d={d} reload={reload} />;
  }

  return (
    <div className="shell">
      {p.chrome}
      <nav className="rail" aria-label={t("Case steps", "வழக்குப் படிகள்")}>
        <div className="eyebrow">{t("Case steps", "வழக்குப் படிகள்")}</div>
        {steps.map((s, i) => (
          <button key={s.id} className={`step ${s.done ? "done" : ""} ${p.step === s.id ? "active" : ""}`} disabled={!s.on}
            onClick={() => go(s.id)} aria-current={p.step === s.id ? "step" : undefined}>
            <span className="dot">{s.done && p.step !== s.id ? <Check size={17} strokeWidth={3} /> : i + 1}</span>
            <span className="lbl">{t(s.en, s.ta)}<small>{t(s.ta, s.en)}</small></span>
          </button>
        ))}
        <div className="sep" />
        <button className={`step ${p.step === "memory" ? "active" : ""}`} onClick={() => go("memory")}>
          <span className="dot"><Brain size={17} /></span>
          <span className="lbl">{t("Case memory", "வழக்கு நினைவகம்")}<small>{t("வழக்கு நினைவகம்", "Case memory")}</small></span>
        </button>
        {d && d.stats.cdr + d.stats.txn > 0 && (
          <div className="foot">
            <div className="eyebrow" style={{ padding: 0, marginBottom: 6 }}>{t("In this case", "இந்த வழக்கில்")}</div>
            <div className="num" style={{ color: "var(--cyan)" }}>{ig(d.stats.cdr)} <span className="faint">{t("call records", "அழைப்புப் பதிவுகள்")}</span></div>
            <div className="num" style={{ color: "var(--amber)" }}>{ig(d.stats.txn)} <span className="faint">{t("transactions", "பரிவர்த்தனைகள்")}</span></div>
            <div className="num" style={{ color: "var(--coral)" }}>{ig(d.stats.rejects)} <span className="faint">{t("rows set aside", "ஒதுக்கிய வரிகள்")}</span></div>
          </div>
        )}
      </nav>
      <main className="main" id="main">{pane ?? <div className="page"><span className="spinner" /></div>}</main>
    </div>
  );
}
