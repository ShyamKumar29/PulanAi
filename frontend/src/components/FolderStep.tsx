import { useEffect, useState } from "react";
import { ArrowRight, ChevronRight, Folder, FolderLock, HardDrive, Link2, MapPin } from "lucide-react";
import { api, ApiError, type Bi, type Browse, type CaseDetail, type Demo } from "../api";
import { useT } from "../ctx";
import { ErrLine } from "../ui";

function crumbs(path: string): { name: string; path: string }[] {
  if (!path) return [];
  const sep = path.includes("\\") ? "\\" : "/";
  const parts = path.split(sep).filter(Boolean);
  const out: { name: string; path: string }[] = [];
  let acc = path.startsWith("/") ? "/" : "";
  parts.forEach((part, i) => {
    acc = i === 0 && !path.startsWith("/") ? part + sep : acc + (acc.endsWith(sep) ? "" : sep) + part;
    out.push({ name: part, path: acc });
  });
  return out;
}

export default function FolderStep({ d, reload, onDone }: { d: CaseDetail; reload: () => Promise<CaseDetail>; onDone: () => void }) {
  const { t } = useT();
  const [demo, setDemo] = useState<Demo | null>(null);
  const [b, setB] = useState<Browse | null>(null);
  const [err, setErr] = useState<Bi | null>(null);
  const [busy, setBusy] = useState(false);
  const [num, year] = d.case.cr_no.split("/");

  const open = (path: string) => {
    setErr(null);
    api<Browse>(`/fs?path=${encodeURIComponent(path)}`).then(setB).catch((x) => x instanceof ApiError && setErr(x.msg));
  };
  useEffect(() => {
    if (d.case.folder) return;
    api<Demo>("/demo").then((x) => {
      setDemo(x);
      open(x.demo_root);
    }).catch(() => open(""));
  }, [d.case.folder]);

  const link = async () => {
    if (!b?.path) return;
    setBusy(true);
    setErr(null);
    try {
      await api(`/cases/${d.case.id}/folder`, { path: b.path });
      await reload();
      onDone();
    } catch (x) {
      setErr(x instanceof ApiError ? x.msg : { en: "Could not link the folder.", ta: "கோப்புறையை இணைக்க முடியவில்லை." });
    } finally {
      setBusy(false);
    }
  };

  if (d.case.folder)
    return (
      <div className="page">
        <div className="page-head">
          <h1>{t("Case folder", "வழக்குக் கோப்புறை")}<small>{t("Linked and read-only", "இணைக்கப்பட்டது · படிக்க மட்டும்")}</small></h1>
        </div>
        <div className="locked-folder">
          <FolderLock size={40} />
          <div className="grow">
            <div className="mono" style={{ fontSize: 16, fontWeight: 600, wordBreak: "break-all" }}>{d.case.folder}</div>
            <div className="muted" style={{ fontSize: 15, marginTop: 4 }}>
              {t("One folder per case. PulanAI only reads it; generated documents go to its PulanAI_Outputs subfolder, which scans skip.",
                 "ஒரு வழக்குக்கு ஒரு கோப்புறை. PulanAI அதைப் படிக்க மட்டுமே செய்யும்; உருவாக்கும் ஆவணங்கள் PulanAI_Outputs உட்கோப்புறையில் சேரும்; ஸ்கேன் அதைத் தவிர்க்கும்.")}
            </div>
          </div>
          <button className="btn primary lg" onClick={onDone}>{t("Scan folder", "ஸ்கேன் செய்")} <ArrowRight size={20} /></button>
        </div>
      </div>
    );

  const isHint = (name: string) => !!num && name.includes(num) && (!year || name.includes(year));

  return (
    <div className="page">
      <div className="page-head">
        <h1>
          {t("Link the case folder", "வழக்குக் கோப்புறையை இணைக்கவும்")}
          <small>{t("Pick the folder that holds this case's CDRs, statements and other files.", "இந்த வழக்கின் CDR, அறிக்கைகள் மற்றும் பிற கோப்புகள் உள்ள கோப்புறையைத் தேர்ந்தெடுக்கவும்.")}</small>
        </h1>
        {demo && (
          <button className="btn" onClick={() => open(demo.demo_root)}>
            <MapPin size={18} className="amber" /> {t("Demo data folder", "டெமோ தரவுக் கோப்புறை")}
          </button>
        )}
      </div>

      <div className="panel stack">
        <div className="crumbs">
          <button onClick={() => open("")}><HardDrive size={15} style={{ verticalAlign: -2 }} /> {t("This computer", "இந்தக் கணினி")}</button>
          {crumbs(b?.path ?? "").map((c) => (
            <span key={c.path} className="row" style={{ gap: 2 }}>
              <ChevronRight size={14} className="faint" />
              <button onClick={() => open(c.path)}>{c.name}</button>
            </span>
          ))}
        </div>
        <div className="dirlist">
          {b?.dirs.map((x) => (
            <button key={x.path} className={`dir ${isHint(x.name) ? "hint" : ""}`} onClick={() => open(x.path)}>
              <Folder size={20} />
              <span className="grow">
                {x.name}
                {isHint(x.name) && <span className="ta-sub amber">{t(`matches Cr. No. ${d.case.cr_no}`, `Cr. No. ${d.case.cr_no} உடன் பொருந்துகிறது`)}</span>}
              </span>
            </button>
          ))}
          {b && b.dirs.length === 0 && <div className="muted" style={{ padding: 12 }}>{t("No subfolders here.", "இங்கே உட்கோப்புறைகள் இல்லை.")}</div>}
        </div>
        <ErrLine msg={err} />
        <div className="row wrap" style={{ borderTop: "1px solid var(--line)", paddingTop: 16 }}>
          <div className="grow">
            <div className="eyebrow">{t("Selected", "தேர்வு")}</div>
            <div className="mono" style={{ wordBreak: "break-all" }}>{b?.path || "—"}</div>
            {b?.path ? <div className="muted" style={{ fontSize: 14 }}>{b.files} {t("file(s) directly in this folder", "கோப்பு(கள்) இந்தக் கோப்புறையில் நேரடியாக")}</div> : null}
          </div>
          <button className="btn primary lg" disabled={!b?.path || busy} onClick={link}>
            {busy ? <span className="spinner" /> : <Link2 size={20} />} {t("Link this folder", "இந்தக் கோப்புறையை இணை")}
          </button>
        </div>
      </div>
      <div className="callout info">
        <FolderLock size={20} />
        <span>{t("Files are opened read-only. Each file's SHA-256 fingerprint is taken the first time it is read, so any later change is caught and logged.",
                 "கோப்புகள் படிக்க மட்டும் திறக்கப்படும். முதல் வாசிப்பிலேயே ஒவ்வொரு கோப்பின் SHA-256 கைரேகை எடுக்கப்படும்; பின்னர் ஏதும் மாறினால் கண்டறிந்து பதிவு செய்யப்படும்.")}</span>
      </div>
    </div>
  );
}
