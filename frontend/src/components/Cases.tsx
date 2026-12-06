import { useEffect, useState } from "react";
import { ClipboardList, FolderLock, FolderPlus, MessageSquareText, Plus, X } from "lucide-react";
import { api, ApiError, type Bi, type Case, type Demo } from "../api";
import { useApp, useT } from "../ctx";
import { ErrLine } from "../ui";
import type { StepId } from "./Workspace";

type Form = { cr_no: string; title: string; station: string; complainant_name: string; complainant_mobile: string };
const EMPTY: Form = { cr_no: "", title: "", station: "", complainant_name: "", complainant_mobile: "" };

function NewCase({ demo, onClose, onCreated }: { demo: boolean; onClose: () => void; onCreated: (c: Case) => void }) {
  const { t } = useT();
  const { user } = useApp();
  const [f, setF] = useState<Form>({ ...EMPTY, station: user?.station ?? "" });
  const [err, setErr] = useState<Bi | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  const fillDemo = () =>
    api<Demo>("/demo")
      .then((d) => setF({ cr_no: d.cr_no, title: d.title, station: d.station, complainant_name: d.complainant_name, complainant_mobile: d.complainant_mobile }))
      .catch((x) => setErr(x instanceof ApiError ? x.msg : null));
  useEffect(() => {
    if (demo) fillDemo();
  }, [demo]);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      onCreated(await api<Case>("/cases", { ...f, cr_no: f.cr_no.trim() }));
    } catch (x) {
      if (x instanceof ApiError && x.status === 422)
        setErr({ en: "Check the fields: Cr. No. like 412/2026, mobile as 10 digits.", ta: "புலங்களைச் சரிபார்க்கவும்: Cr. No. 412/2026 போல, கைபேசி 10 இலக்கங்கள்." });
      else setErr(x instanceof ApiError ? x.msg : { en: "Could not create the case.", ta: "வழக்கை உருவாக்க முடியவில்லை." });
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <form className="dialog stack" onSubmit={submit} role="dialog" aria-modal="true" aria-label={t("New case", "புதிய வழக்கு")}>
        <div className="row">
          <h2 className="grow">{t("New case", "புதிய வழக்கு")}</h2>
          <button type="button" className="btn icon ghost" onClick={onClose} aria-label={t("Close", "மூடு")}><X size={20} /></button>
        </div>
        <button type="button" className="btn" onClick={fillDemo} style={{ justifyContent: "flex-start" }}>
          <ClipboardList size={18} className="amber" />
          <span className="bi">{t("Fill the demo case (Cr. No. 412/2026)", "டெமோ வழக்கை நிரப்பு (Cr. No. 412/2026)")}<small>{t("synthetic complaint, ready to scan", "செயற்கைப் புகார், ஸ்கேன் செய்யத் தயார்")}</small></span>
        </button>
        <div className="row" style={{ alignItems: "flex-start" }}>
          <label className="field" style={{ width: 200 }}>
            <span>Cr. No.</span>
            <input className="input mono" placeholder="412/2026" value={f.cr_no} onChange={set("cr_no")} required />
          </label>
          <label className="field grow">
            <span>{t("Police station", "காவல் நிலையம்")}</span>
            <input className="input" value={f.station} onChange={set("station")} required minLength={3} />
          </label>
        </div>
        <label className="field">
          <span>{t("Short title", "சுருக்கத் தலைப்பு")}</span>
          <input className="input" value={f.title} onChange={set("title")} required minLength={3}
            placeholder={t("e.g. Part-time job fraud on the complainant", "எ.கா. புகார்தாரர் மீது பகுதிநேர வேலை மோசடி")} />
        </label>
        <div className="row" style={{ alignItems: "flex-start" }}>
          <label className="field grow">
            <span>{t("Complainant name", "புகார்தாரர் பெயர்")}</span>
            <input className="input" value={f.complainant_name} onChange={set("complainant_name")} />
          </label>
          <label className="field" style={{ width: 220 }}>
            <span>{t("Complainant mobile", "புகார்தாரர் கைபேசி")}</span>
            <input className="input mono" inputMode="numeric" maxLength={10} value={f.complainant_mobile} onChange={set("complainant_mobile")} />
          </label>
        </div>
        <p className="faint" style={{ fontSize: 14 }}>{t("The complainant's mobile helps PulanAI recognise the victim's account and calls. It is kept in this case's memory.",
          "புகார்தாரர் கைபேசி எண், பாதிக்கப்பட்டவரின் கணக்கையும் அழைப்புகளையும் அடையாளம் காண உதவும்; இந்த வழக்கின் நினைவகத்தில் வைக்கப்படும்.")}</p>
        <ErrLine msg={err} />
        <div className="row" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="btn ghost" onClick={onClose}>{t("Cancel", "ரத்து")}</button>
          <button className="btn primary" disabled={busy} autoFocus={demo}><FolderPlus size={18} /> {t("Create case", "வழக்கை உருவாக்கு")}</button>
        </div>
      </form>
    </>
  );
}

export default function Cases({ onOpen }: { onOpen: (id: number, step?: StepId) => void }) {
  const { t } = useT();
  const { user } = useApp();
  const [cases, setCases] = useState<Case[] | null>(null);
  const [dialog, setDialog] = useState<null | "blank" | "demo">(null);

  useEffect(() => {
    api<Case[]>("/cases").then(setCases).catch(() => setCases([]));
  }, []);

  const next = (c: Case): StepId => (!c.folder ? "folder" : !c.files ? "scan" : !c.parsed ? "import" : "ask");

  return (
    <div className="page">
      <div className="page-head">
        <h1>
          {t("My cases", "என் வழக்குகள்")}
          <small>{user?.display_name} · {user?.station}</small>
        </h1>
        <button className="btn primary lg" onClick={() => setDialog("blank")}><Plus size={20} /> {t("New case", "புதிய வழக்கு")}</button>
      </div>

      {cases && cases.length === 0 && (
        <div className="hero-empty">
          <div>
            <div className="eyebrow" style={{ marginBottom: 12 }}>{t("Start here", "இங்கே தொடங்குங்கள்")}</div>
            <h2>{t("Open a case, point PulanAI at its folder, then ask.", "வழக்கைத் திறந்து, அதன் கோப்புறையைக் காட்டி, கேள்வி கேளுங்கள்.")}</h2>
            <p className="muted" style={{ fontSize: 17.5, maxWidth: 560 }}>
              {t("The demo case holds a 1,00,000-row CDR, a second SIM's CDR, two bank statements, a scanned passbook page and a ZIP of photos — all synthetic.",
                 "டெமோ வழக்கில் 1,00,000 வரி CDR, இரண்டாவது SIM இன் CDR, இரண்டு வங்கி அறிக்கைகள், ஸ்கேன் செய்த பாஸ்புக் பக்கம், புகைப்பட ZIP — அனைத்தும் செயற்கை.")}
            </p>
            <button className="btn primary lg" style={{ marginTop: 22 }} onClick={() => setDialog("demo")}>
              <FolderPlus size={20} /> {t("Create the demo case", "டெமோ வழக்கை உருவாக்கு")}
            </button>
          </div>
          <ol className="stack" style={{ margin: 0, paddingLeft: 0, listStyle: "none", gap: 12 }}>
            {[
              ["Link the case folder", "வழக்குக் கோப்புறையை இணை", "read-only, one folder per case", "படிக்க மட்டும், ஒரு வழக்குக்கு ஒரு கோப்புறை"],
              ["Scan and confirm file types", "ஸ்கேன் செய்து வகைகளை உறுதிசெய்", "SHA-256 taken at first read", "முதல் வாசிப்பிலேயே SHA-256"],
              ["Import the records", "பதிவுகளை இறக்கு", "bad rows set aside with reasons", "பிழையான வரிகள் காரணத்துடன் ஒதுக்கப்படும்"],
              ["Ask in Tamil or English", "தமிழிலோ ஆங்கிலத்திலோ கேளுங்கள்", "answers cite the source rows", "பதில்கள் மூல வரிகளைக் காட்டும்"],
            ].map(([en, ta, sen, sta], i) => (
              <li key={en} className="row" style={{ alignItems: "flex-start", gap: 14 }}>
                <span className="serif faint" style={{ fontWeight: 700, width: 26 }}>0{i + 1}</span>
                <span><b style={{ fontWeight: 600 }}>{t(en, ta)}</b><span className="ta-sub">{t(sen, sta)}</span></span>
              </li>
            ))}
          </ol>
        </div>
      )}

      {cases && cases.length > 0 && (
        <div className="cases">
          {cases.map((c) => (
            <button key={c.id} className="casecard" onClick={() => onOpen(c.id, next(c))}>
              <span className="fold" />
              <span className="eyebrow">Cr. No.</span>
              <span className="cr">{c.cr_no}</span>
              <span style={{ fontWeight: 560, fontSize: 17.5, lineHeight: 1.3 }}>{c.title}</span>
              <span className="muted" style={{ fontSize: 14.5 }}>{c.station}</span>
              <span className="st">
                <span className="row" style={{ gap: 6 }}><FolderLock size={14} /> {c.folder ? `${c.parsed}/${c.files} ${t("parsed", "இறக்கப்பட்டது")}` : t("no folder", "கோப்புறை இல்லை")}</span>
                <span className="row" style={{ gap: 6 }}><MessageSquareText size={14} /> {c.questions}</span>
                <span className="grow" />
                <span>{c.created_at}</span>
              </span>
            </button>
          ))}
          <button className="casecard new" onClick={() => setDialog("blank")}>
            <Plus size={28} />
            <span>{t("New case", "புதிய வழக்கு")}</span>
          </button>
        </div>
      )}

      {dialog && <NewCase demo={dialog === "demo"} onClose={() => setDialog(null)} onCreated={(c) => onOpen(c.id, "folder")} />}
    </div>
  );
}
