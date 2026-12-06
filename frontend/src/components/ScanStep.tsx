import { useState } from "react";
import { ArrowRight, FileArchive, FileImage, FileQuestion, FileText, Landmark, PhoneCall, ScanLine, ShieldCheck, TriangleAlert } from "lucide-react";
import { api, ApiError, bytes, stream, type CaseDetail, type FileRow } from "../api";
import { useApp, useT } from "../ctx";
import { HashText } from "../ui";

export const TYPE_LABEL: Record<string, [string, string]> = {
  cdr: ["Call records (CDR)", "அழைப்புப் பதிவு (CDR)"],
  bank: ["Bank statement", "வங்கி அறிக்கை"],
  image: ["Picture", "படம்"],
  pdf: ["PDF document", "PDF ஆவணம்"],
  archive: ["ZIP archive", "ZIP காப்பகம்"],
  unknown: ["Unknown", "தெரியாதது"],
  skip: ["Skip — do not use", "தவிர் — பயன்படுத்த வேண்டாம்"],
};

export function TypeIcon({ type, size = 22 }: { type: string; size?: number }) {
  const I = { cdr: PhoneCall, bank: Landmark, image: FileImage, pdf: FileText, archive: FileArchive }[type] ?? FileQuestion;
  return <I size={size} />;
}

type Row = { file: FileRow; state: string; hash_ms?: number; fresh: boolean };
type Ev = { type: "start"; total: number } | { type: "file"; state: string; hash_ms: number; file: FileRow } | { type: "done"; total: number; changed: string[] };

export default function ScanStep({ d, reload, onDone }: { d: CaseDetail; reload: () => Promise<CaseDetail>; onDone: () => void }) {
  const { t, L } = useT();
  const { toast, refreshStatus } = useApp();
  const [rows, setRows] = useState<Row[]>(() => d.files.map((f) => ({ file: f, state: "recorded", fresh: false })));
  const [types, setTypes] = useState<Record<number, string>>(() =>
    Object.fromEntries(d.files.map((f) => [f.id, f.confirmed_type ?? f.detected_type])));
  const [scanning, setScanning] = useState(false);
  const [total, setTotal] = useState(0);
  const [busy, setBusy] = useState(false);

  const scan = async () => {
    setScanning(true);
    setRows([]);
    try {
      await stream<Ev>(`/cases/${d.case.id}/scan`, (e) => {
        if (e.type === "start") setTotal(e.total);
        if (e.type === "file") {
          setRows((r) => [...r, { file: e.file, state: e.state, hash_ms: e.hash_ms, fresh: true }]);
          setTypes((x) => ({ [e.file.id]: e.file.confirmed_type ?? e.file.detected_type, ...x }));
        }
        if (e.type === "done" && e.changed.length)
          toast({ en: `${e.changed.length} file(s) changed since first read. Logged.`, ta: `${e.changed.length} கோப்பு(கள்) முதல் வாசிப்புக்குப் பின் மாறியுள்ளன. பதிவு செய்யப்பட்டது.` }, "err");
      });
    } catch (x) {
      if (x instanceof ApiError) toast(x.msg, "err");
    } finally {
      setScanning(false);
      refreshStatus();
    }
  };

  const confirm = async () => {
    setBusy(true);
    try {
      await api(`/cases/${d.case.id}/confirm`, { types: Object.fromEntries(Object.entries(types).map(([k, v]) => [k, v])) });
      await reload();
      refreshStatus();
      onDone();
    } catch (x) {
      if (x instanceof ApiError) toast(x.msg, "err");
    } finally {
      setBusy(false);
    }
  };

  const hashed = rows.reduce((s, r) => s + (r.hash_ms ?? 0), 0);
  const size = rows.reduce((s, r) => s + r.file.size_bytes, 0);
  const parse = rows.filter((r) => ["cdr", "bank"].includes(types[r.file.id])).length;

  return (
    <div className="page">
      <div className="page-head">
        <h1>
          {t("Scan and confirm", "ஸ்கேன் செய்து உறுதிசெய்")}
          <small>{t("PulanAI fingerprints every file and guesses its type. You confirm before anything is parsed.",
                    "PulanAI ஒவ்வொரு கோப்பையும் கைரேகையிட்டு அதன் வகையை ஊகிக்கும். எதுவும் படிக்கப்படும் முன் நீங்கள் உறுதிசெய்வீர்கள்.")}</small>
        </h1>
        <button className="btn lg" onClick={scan} disabled={scanning}>
          {scanning ? <span className="spinner" /> : <ScanLine size={20} />}
          {rows.length ? t("Scan again", "மீண்டும் ஸ்கேன்") : t("Scan folder", "ஸ்கேன் செய்")}
        </button>
      </div>

      <div className="callout info">
        <ShieldCheck size={20} />
        <span>
          {t("Read-only. Files are never changed. The SHA-256 below is recorded at first read; a later scan that finds a different value marks the file CHANGED and writes it to the audit log.",
             "படிக்க மட்டும். கோப்புகள் ஒருபோதும் மாற்றப்படாது. கீழே உள்ள SHA-256 முதல் வாசிப்பில் பதிவாகிறது; பின்னர் வேறு மதிப்பு கண்டால் அந்தக் கோப்பு 'மாறியது' எனக் குறிக்கப்பட்டு தணிக்கைப் பதிவில் சேரும்.")}
        </span>
      </div>

      {rows.length > 0 && (
        <div className="row wrap" style={{ gap: 22 }}>
          <span className="eyebrow">{scanning ? `${t("Scanning", "ஸ்கேன் நடக்கிறது")} ${rows.length}/${total}` : `${rows.length} ${t("files", "கோப்புகள்")}`}</span>
          <span className="num muted">{bytes(size)}</span>
          {hashed > 0 && <span className="num muted">SHA-256 {t("in", "நேரம்")} {hashed.toFixed(1)} ms</span>}
          <span className="num muted">{parse} {t("to parse", "படிக்க வேண்டியவை")}</span>
        </div>
      )}

      <div className="files">
        {rows.map((r, i) => {
          const f = r.file;
          const ty = types[f.id] ?? f.detected_type;
          const corrected = ty !== f.detected_type;
          return (
            <div key={f.id} className={`frow ${r.fresh ? "scanning" : ""} ${r.state === "changed" ? "changed" : ""}`} style={{ animationDelay: `${r.fresh ? 0 : i * 40}ms` }}>
              <span className={`ficon ${ty}`}><TypeIcon type={ty} /></span>
              <div>
                <div className="fname">{f.rel_path}</div>
                <div className="fmeta">
                  {bytes(f.size_bytes)} · {t("first read", "முதல் வாசிப்பு")} {f.first_read}
                  {r.state === "new" && <span className="badge low" style={{ marginLeft: 10, height: 22 }}>{t("new", "புதியது")}</span>}
                  {r.state === "unchanged" && <span className="badge ok" style={{ marginLeft: 10, height: 22 }}>{t("unchanged", "மாறவில்லை")}</span>}
                  {r.state === "changed" && <span className="badge risk" style={{ marginLeft: 10, height: 22 }}><TriangleAlert size={12} /> {t("changed", "மாறியது")}</span>}
                </div>
              </div>
              <div className="stack" style={{ gap: 6 }}>
                <div className="sha">
                  <span className="lbl">SHA-256</span>
                  {r.fresh ? <HashText value={f.sha256} /> : f.sha256}
                  {r.hash_ms !== undefined && <span className="faint"> · {r.hash_ms} ms</span>}
                </div>
                <div className="why">{L(f.detect_reason)}</div>
              </div>
              <div className="stack" style={{ gap: 6 }}>
                <select className="input" value={ty} aria-label={t("Confirm the file type", "கோப்பு வகையை உறுதிசெய்")}
                  onChange={(e) => setTypes({ ...types, [f.id]: e.target.value })} disabled={scanning}>
                  {Object.entries(TYPE_LABEL).map(([k, [en, ta]]) => <option key={k} value={k}>{t(en, ta)}</option>)}
                </select>
                {corrected ? (
                  <span className="badge medium" style={{ alignSelf: "flex-start" }}>{t("changed by you", "நீங்கள் மாற்றியது")}</span>
                ) : (
                  <span className="faint" style={{ fontSize: 12.5 }}>{t("as detected", "கண்டறிந்தபடி")}</span>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {rows.length === 0 && !scanning && (
        <div className="panel" style={{ textAlign: "center", padding: 46 }}>
          <ScanLine size={42} className="amber" />
          <h3 style={{ marginTop: 12 }}>{t("Ready to scan", "ஸ்கேன் செய்யத் தயார்")}</h3>
          <p className="muted" style={{ marginTop: 6 }}>{d.case.folder}</p>
          <button className="btn primary lg" style={{ marginTop: 18 }} onClick={scan}><ScanLine size={20} /> {t("Scan folder", "ஸ்கேன் செய்")}</button>
        </div>
      )}

      {rows.length > 0 && !scanning && (
        <div className="row" style={{ justifyContent: "flex-end", gap: 14 }}>
          <span className="muted" style={{ fontSize: 15 }}>
            {t("Only CDRs and bank statements are parsed. Pictures, PDFs and ZIPs are kept, fingerprinted and listed.",
               "CDR மற்றும் வங்கி அறிக்கைகள் மட்டுமே படிக்கப்படும். படங்கள், PDF, ZIP ஆகியவை கைரேகையுடன் பட்டியலில் வைக்கப்படும்.")}
          </span>
          <button className="btn primary lg" onClick={confirm} disabled={busy}>
            {busy ? <span className="spinner" /> : null}
            {t(`Confirm ${rows.length} file types`, `${rows.length} கோப்பு வகைகளை உறுதிசெய்`)} <ArrowRight size={20} />
          </button>
        </div>
      )}
    </div>
  );
}
