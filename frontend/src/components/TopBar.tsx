import { Lock, LogOut, Moon, Sun } from "lucide-react";
import type { Lang } from "../api";
import { useApp, useT } from "../ctx";
import { Mark } from "../ui";

export default function TopBar(p: {
  lang: Lang; setLang: (l: Lang) => void; theme: "night" | "day"; setTheme: (t: "night" | "day") => void;
  onHome: () => void; caseChip: { cr: string; title: string } | null; onLock: () => void; onSignOut: () => void;
}) {
  const { user } = useApp();
  const { t } = useT();
  return (
    <header className="topbar">
      <button className="brand" onClick={p.onHome} aria-label={t("Home: my cases", "முகப்பு: என் வழக்குகள்")}>
        <Mark size={36} />
        <span style={{ textAlign: "left" }}>
          <span className="word">புலன்</span>
          <span className="sub">PulanAI · {t("investigation co-worker", "விசாரணை உதவியாளர்")}</span>
        </span>
      </button>
      {p.caseChip && (
        <div className="casechip" style={{ marginLeft: 18 }}>
          <span className="eyebrow">Cr. No.</span>
          <span className="cr">{p.caseChip.cr}</span>
          <span className="t">{p.caseChip.title}</span>
        </div>
      )}
      <div className="grow" />
      <div className="seg" role="group" aria-label="Language / மொழி">
        <button className={p.lang === "en" ? "on" : ""} onClick={() => p.setLang("en")}>EN</button>
        <button className={p.lang === "ta" ? "on" : ""} onClick={() => p.setLang("ta")}>தமிழ்</button>
      </div>
      <button className="btn icon ghost" onClick={() => p.setTheme(p.theme === "night" ? "day" : "night")}
        aria-label={t("Switch between night and day colours", "இரவு / பகல் நிறம் மாற்று")} title={t("Night / day", "இரவு / பகல்")}>
        {p.theme === "night" ? <Sun size={20} /> : <Moon size={20} />}
      </button>
      {user && (
        <div className="userchip">
          <span className={`avatar ${user.role === "admin" ? "admin" : ""}`}>{user.display_name.replace(/^(Insp|SI|Sri|Smt)\.?\s*/i, "").replace(/^[A-Z]\.\s*/, "").charAt(0)}</span>
          <span>
            <span className="n">{user.display_name}</span>
            <span className="r" style={{ display: "block" }}>{user.role === "admin" ? t("Administrator", "நிர்வாகி") : t("Investigating officer", "விசாரணை அதிகாரி")}</span>
          </span>
        </div>
      )}
      <button className="btn sm" onClick={p.onLock} title={t("Lock the screen now", "இப்போதே திரையைப் பூட்டு")}>
        <Lock size={17} /> {t("Lock", "பூட்டு")}
      </button>
      <button className="btn icon ghost" onClick={p.onSignOut} aria-label={t("Sign out", "வெளியேறு")} title={t("Sign out", "வெளியேறு")}>
        <LogOut size={19} />
      </button>
    </header>
  );
}
