import { useEffect, useRef, useState } from "react";
import { FileSearch, ShieldCheck, ShieldX, X } from "lucide-react";
import { api, ApiError, ig, type Bi, type Cite, type Evidence } from "../api";
import { useApp, useT } from "../ctx";
import { ErrLine } from "../ui";

function HashGrid({ h }: { h: string }) {
  return <div className="hashgrid">{h.match(/.{1,8}/g)?.map((g, i) => <span key={i}>{g}</span>)}</div>;
}

export default function EvidenceDrawer({ caseId, cite, onClose }: { caseId: number; cite: Cite; onClose: () => void }) {
  const { t } = useT();
  const { refreshStatus } = useApp();
  const [e, setE] = useState<Evidence | null>(null);
  const [err, setErr] = useState<Bi | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setE(null);
    setErr(null);
    api<Evidence>(`/cases/${caseId}/evidence/${cite.t}/${cite.id}`)
      .then(setE)
      .catch((x) => setErr(x instanceof ApiError ? x.msg : { en: "Could not open the record.", ta: "பதிவைத் திறக்க முடியவில்லை." }))
      .finally(refreshStatus);
  }, [caseId, cite.t, cite.id, refreshStatus]);

  useEffect(() => {
    closeRef.current?.focus();
    const k = (ev: KeyboardEvent) => ev.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);

  const first = e?.lines[0]?.n;
  const last = e?.lines[e.lines.length - 1]?.n;

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={t("Original record", "மூலப் பதிவு")}>
        <div className="drawer-head">
          <FileSearch size={24} className={cite.t === "cdr" ? "cyan" : "amber"} />
          <div className="grow" style={{ minWidth: 0 }}>
            <div className="eyebrow">{t("Original record", "மூலப் பதிவு")} · {t("row", "வரி")} {ig(cite.row)}</div>
            <div className="mono" style={{ fontWeight: 600, wordBreak: "break-all" }}>{cite.file}</div>
          </div>
          <button ref={closeRef} className="btn icon ghost" onClick={onClose} aria-label={t("Close", "மூடு")}><X size={22} /></button>
        </div>
        <div className="drawer-body">
          <ErrLine msg={err} />
          {!e && !err && <span className="spinner" />}
          {e && (
            <>
              <div className="intact-box">
                <span className={`stamp ${e.intact ? "" : "bad"}`}>
                  <small>SHA-256</small>
                  <b>{e.intact ? t("INTACT", "மாறவில்லை") : t("CHANGED", "மாறியது")}</b>
                  <small>{e.hash_ms} ms</small>
                </span>
                <div className="stack" style={{ gap: 8 }}>
                  <span style={{ fontSize: 15 }}>
                    {e.intact
                      ? t(`Re-hashed just now: matches the fingerprint taken at first read, ${e.first_read}.`,
                          `இப்போது மீண்டும் ஹாஷ் செய்யப்பட்டது: முதல் வாசிப்பில் (${e.first_read}) எடுத்த கைரேகையுடன் பொருந்துகிறது.`)
                      : t(`The file no longer matches its first-read fingerprint (${e.first_read}). Ask for a fresh certified copy.`,
                          `முதல் வாசிப்பு கைரேகையுடன் (${e.first_read}) கோப்பு பொருந்தவில்லை. புதிய சான்றளித்த நகலைக் கோருங்கள்.`)}
                  </span>
                  <HashGrid h={e.sha_first} />
                  {!e.intact && <div className="coral"><HashGrid h={e.sha_now} /></div>}
                </div>
              </div>

              <section className="stack" style={{ gap: 8 }}>
                <div className="eyebrow">{t(`Lines ${first}–${last} of the file, exactly as stored`, `கோப்பின் வரிகள் ${first}–${last}, சேமித்தபடியே`)}</div>
                <div className="rawlines">
                  {e.lines.map((l) => (
                    <div key={l.n} className={l.hit ? "hit" : ""}><span>{l.n}</span><span>{l.text}</span></div>
                  ))}
                </div>
                {e.header_row ? <span className="faint" style={{ fontSize: 13 }}>{t(`Column names come from the header on row ${e.header_row}.`, `நெடுவரிசைப் பெயர்கள் வரி ${e.header_row} தலைப்பிலிருந்து.`)}</span> : null}
              </section>

              <section className="stack" style={{ gap: 8 }}>
                <div className="eyebrow">{t(`Row ${ig(e.row)}, field by field`, `வரி ${ig(e.row)}, புலம் வாரியாக`)}</div>
                <div className="kv">
                  {e.fields.map((f, i) => (
                    <FieldPair key={i} col={f.col} val={f.val} />
                  ))}
                </div>
              </section>

              <div className="callout ok">
                {e.intact ? <ShieldCheck size={20} /> : <ShieldX size={20} />}
                <span>{t("Opened read-only from the case folder. This view is recorded in the audit log.", "வழக்குக் கோப்புறையிலிருந்து படிக்க மட்டும் திறக்கப்பட்டது. இந்தப் பார்வை தணிக்கைப் பதிவில் பதிவாகிறது.")}</span>
              </div>
            </>
          )}
        </div>
      </aside>
    </>
  );
}

function FieldPair({ col, val }: { col: string; val: string }) {
  return (
    <>
      <div>{col}</div>
      <div>{val || <span className="faint">—</span>}</div>
    </>
  );
}
