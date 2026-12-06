import { useEffect, useRef, useState } from "react";
import { Download, FileSignature, FileText, ShieldCheck } from "lucide-react";
import { api, ApiError, type CaseDetail, type Output } from "../api";
import { useApp, useT } from "../ctx";

const KINDS: { kind: string; en: string; ta: string; den: string; dta: string; ext: string }[] = [
  { kind: "bank_request", en: "Notice to the receiving bank", ta: "பெற்ற வங்கிக்கு அறிவிப்பு", ext: ".txt",
    den: "KYC, statements, login IP logs and a debit freeze for the account that received the money. Filled from the imported records.",
    dta: "பணம் பெற்ற கணக்குக்கான KYC, அறிக்கைகள், உள்நுழைவு IP பதிவுகள், பற்று முடக்கம். இறக்கிய பதிவுகளிலிருந்து நிரப்பப்படும்." },
  { kind: "analysis_note", en: "Analysis note for the case diary", ta: "வழக்கு நாட்குறிப்புக்கான பகுப்பாய்வுக் குறிப்பு", ext: ".docx",
    den: "Source files with their SHA-256, the money trail, calls before payments, links to other cases and next steps.",
    dta: "SHA-256 உடன் மூலக் கோப்புகள், பணப் பாதை, பணத்துக்கு முன் அழைப்புகள், பிற வழக்குத் தொடர்புகள், அடுத்த நடவடிக்கைகள்." },
];

export default function Documents({ d, reload, pending, clearPending }: { d: CaseDetail; reload: () => Promise<CaseDetail>; pending: string | null; clearPending: () => void }) {
  const { t } = useT();
  const { toast, refreshStatus } = useApp();
  const [busy, setBusy] = useState<string | null>(null);
  const [shown, setShown] = useState<Output | null>(null);
  const once = useRef(false);

  const make = async (kind: string) => {
    setBusy(kind);
    try {
      const o = await api<Output>(`/cases/${d.case.id}/documents`, { kind });
      setShown(o);
      await reload();
      toast({ en: `Saved ${o.file} in the case folder's PulanAI_Outputs.`, ta: `${o.file} வழக்குக் கோப்புறையின் PulanAI_Outputs இல் சேமிக்கப்பட்டது.` });
    } catch (x) {
      if (x instanceof ApiError) toast(x.msg, "err");
    } finally {
      setBusy(null);
      refreshStatus();
    }
  };

  useEffect(() => {
    if (pending && !once.current) {
      once.current = true;
      clearPending();
      make(pending);
    }
  });

  return (
    <div className="page">
      <div className="page-head">
        <h1>
          {t("Documents", "ஆவணங்கள்")}
          <small>{t("Drafts from fixed templates, filled only with figures from the imported records. Each version is kept; nothing is overwritten.",
                    "நிலையான வார்ப்புருக்களிலிருந்து வரைவுகள்; இறக்கிய பதிவுகளின் எண்ணிக்கைகள் மட்டுமே நிரப்பப்படும். ஒவ்வொரு பதிப்பும் வைக்கப்படும்; எதுவும் மேலெழுதப்படாது.")}</small>
        </h1>
      </div>

      <div className="doctiles">
        {KINDS.map((k) => (
          <button key={k.kind} className="doctile" onClick={() => make(k.kind)} disabled={!!busy}>
            <span className="di">{k.ext === ".docx" ? <FileText size={26} /> : <FileSignature size={26} />}</span>
            <span className="stack" style={{ gap: 6 }}>
              <span style={{ fontWeight: 620, fontSize: 18 }}>{t(k.en, k.ta)}</span>
              <span className="muted" style={{ fontSize: 14.5 }}>{t(k.den, k.dta)}</span>
              <span className="row" style={{ gap: 8 }}>
                <span className="badge plain">{k.ext}</span>
                {busy === k.kind ? <span className="spinner amber" /> : <span className="amber" style={{ fontWeight: 600, fontSize: 15 }}>{t("Draft now", "இப்போது வரை")} →</span>}
              </span>
            </span>
          </button>
        ))}
      </div>

      {shown?.preview && (
        <section className="stack" style={{ gap: 12 }}>
          <div className="row wrap">
            <h3 className="grow">{shown.file}</h3>
            <span className="badge ok"><ShieldCheck size={13} /> v{shown.version}</span>
            <span className="mono faint" style={{ fontSize: 12 }}>SHA-256 {shown.sha256.slice(0, 16)}…</span>
            <a className="btn primary" href={`/api/cases/${d.case.id}/documents/${shown.id}/file`} download>
              <Download size={18} /> {t("Download", "பதிவிறக்கு")}
            </a>
          </div>
          <div className="sheet">{shown.preview.join("\n")}</div>
          <p className="faint" style={{ fontSize: 14 }}>{t("A draft for the IO to check, sign and send. PulanAI does not send anything.", "IO சரிபார்த்து, கையொப்பமிட்டு அனுப்ப வேண்டிய வரைவு. PulanAI எதையும் அனுப்பாது.")}</p>
        </section>
      )}

      {d.outputs.length > 0 && (
        <section className="panel">
          <div className="panel-head"><h3 className="grow">{t("All versions", "அனைத்துப் பதிப்புகள்")}</h3><span className="muted mono" style={{ fontSize: 13 }}>{d.case.folder}\PulanAI_Outputs</span></div>
          <div className="tbl-wrap">
            <table className="tbl">
              <thead><tr><th>{t("File", "கோப்பு")}</th><th>{t("Version", "பதிப்பு")}</th><th>{t("Created", "உருவாக்கியது")}</th><th>SHA-256</th><th /></tr></thead>
              <tbody>
                {d.outputs.map((o) => (
                  <tr key={o.id}>
                    <td className="m">{o.file}</td>
                    <td className="n">v{o.version}</td>
                    <td className="m">{o.created_at}</td>
                    <td className="m faint">{o.sha256.slice(0, 20)}…</td>
                    <td><a className="btn sm" href={`/api/cases/${d.case.id}/documents/${o.id}/file`} download><Download size={15} /> {t("Download", "பதிவிறக்கு")}</a></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
