import { useEffect, useRef, useState } from "react";
import { LogIn, Moon, Sun, UserRound } from "lucide-react";
import { api, ApiError, type Bi, type Lang, type User } from "../api";
import { useT } from "../ctx";
import { ErrLine, Mark } from "../ui";

type DemoAcc = { username: string; display_name: string; rank_title: string; station: string; role: string; password: string };

const PROMISES: [string, string, string, string][] = [
  ["Runs on this computer only", "இந்தக் கணினியில் மட்டுமே இயங்கும்",
   "Local database, bound to 127.0.0.1. Case data never leaves the machine.",
   "உள்ளூர் தரவுத்தளம், 127.0.0.1 மட்டும். வழக்குத் தரவு கணினியை விட்டு வெளியேறாது."],
  ["Every figure is re-computed", "ஒவ்வொரு எண்ணும் மீண்டும் கணக்கிடப்படும்",
   "A separate checker recounts each number from the source rows before you see it.",
   "நீங்கள் பார்க்கும் முன், ஒவ்வொரு எண்ணையும் மூலப் பதிவுகளிலிருந்து தனிச் சரிபார்ப்பி மீண்டும் எண்ணும்."],
  ["Every answer shows its rows", "ஒவ்வொரு பதிலுக்கும் மூல வரிகள்",
   "Tap any tag to open the exact line of the original CDR or statement.",
   "எந்தக் குறிச்சீட்டையும் தொட்டால் மூல CDR அல்லது அறிக்கையின் சரியான வரி திறக்கும்."],
  ["Every action is logged", "ஒவ்வொரு செயலும் பதிவாகும்",
   "A hash-chained, append-only audit log that the database itself refuses to edit.",
   "தரவுத்தளமே திருத்த மறுக்கும், ஹாஷ் சங்கிலியிட்ட தணிக்கைப் பதிவு."],
];

/** Faint ledger lines with money moving along three paths: the product's idea, drawn quietly. */
/** The hero is a ruled page of a case diary: blue ruling and a double red margin. */
function Ledger() {
  return (
    <svg className="ledger" viewBox="0 0 880 820" preserveAspectRatio="xMinYMid slice" aria-hidden>
      {Array.from({ length: 26 }, (_, i) => (
        <line key={i} x1="0" x2="880" y1={i * 32 + 24} y2={i * 32 + 24} stroke="var(--cyan)" strokeOpacity="0.16" strokeWidth="1" />
      ))}
      <line x1="34" x2="34" y1="0" y2="820" stroke="var(--coral)" strokeOpacity="0.5" strokeWidth="1" />
      <line x1="39" x2="39" y1="0" y2="820" stroke="var(--coral)" strokeOpacity="0.5" strokeWidth="1" />
    </svg>
  );
}

export default function Login(props: {
  lang: Lang; setLang: (l: Lang) => void; theme: "night" | "day"; setTheme: (t: "night" | "day") => void;
  onSignedIn: (u: User) => void;
}) {
  const { t, L } = useT();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Bi | null>(null);
  const [demo, setDemo] = useState<DemoAcc[]>([]);
  const btn = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    api<DemoAcc[]>("/demo/accounts").then(setDemo).catch(() => {});
  }, []);

  const submit = async (e?: React.FormEvent) => {
    e?.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      props.onSignedIn(await api<User>("/login", { username: username.trim(), password }));
    } catch (x) {
      setErr(x instanceof ApiError ? x.msg : { en: "Cannot reach the PulanAI server.", ta: "PulanAI சேவையகத்தை அடைய முடியவில்லை." });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="login">
      <section className="login-brand">
        <Ledger />
        <div className="row" style={{ position: "relative" }}>
          <Mark size={42} />
          <div>
            <div className="eyebrow">TN Police Hackathon 2026 · PS2</div>
            <div className="eyebrow" style={{ color: "var(--faint)", marginTop: 2 }}>{t("Demo build · synthetic case data", "டெமோ · செயற்கை வழக்குத் தரவு")}</div>
          </div>
        </div>
        <div style={{ position: "relative" }}>
          <div className="bigword">புலன்<em>.</em></div>
          <div className="row" style={{ gap: 14, marginTop: 6 }}>
            <span style={{ fontSize: 16, fontWeight: 700, color: "var(--coral)" }}>PulanAI</span>
            <span className="muted" style={{ fontSize: 16 }}>{t("from புலன் விசாரணை, investigation", "புலன் விசாரணை")}</span>
          </div>
          <p style={{ fontSize: 21, maxWidth: 560, marginTop: 22, lineHeight: 1.45 }}>
            {t("An offline co-worker for cybercrime investigating officers. It reads call records and bank statements, answers in Tamil or English, and shows the row behind every figure.",
               "சைபர் குற்ற விசாரணை அதிகாரிகளுக்கான இணையமில்லா உதவியாளர். அழைப்புப் பதிவுகளையும் வங்கி அறிக்கைகளையும் படித்து, தமிழிலோ ஆங்கிலத்திலோ பதில் தரும்; ஒவ்வொரு எண்ணுக்கும் மூல வரியைக் காட்டும்.")}
          </p>
        </div>
        <div style={{ position: "relative", maxWidth: 600 }}>
          {PROMISES.map(([en, ta, den, dta], i) => (
            <div className="promise" key={en}>
              <span className="pn">0{i + 1}</span>
              <div>
                <b>{t(en, ta)}</b>
                <small>{t(den, dta)}</small>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="login-form">
        <form className="login-card" onSubmit={submit}>
          <div className="row" style={{ justifyContent: "flex-end", gap: 10 }}>
            <div className="seg" role="group" aria-label="Language">
              <button type="button" className={props.lang === "en" ? "on" : ""} onClick={() => props.setLang("en")}>EN</button>
              <button type="button" className={props.lang === "ta" ? "on" : ""} onClick={() => props.setLang("ta")}>தமிழ்</button>
            </div>
            <button type="button" className="btn icon ghost" aria-label={t("Switch theme", "தோற்றம் மாற்று")}
              onClick={() => props.setTheme(props.theme === "night" ? "day" : "night")}>
              {props.theme === "night" ? <Sun size={20} /> : <Moon size={20} />}
            </button>
          </div>
          <div>
            <h1>{t("Sign in", "உள்நுழைக")}</h1>
            <p className="muted" style={{ marginTop: 6 }}>{t("Investigating officers and the administrator use separate accounts.", "விசாரணை அதிகாரிகளுக்கும் நிர்வாகிக்கும் தனித்தனிக் கணக்குகள்.")}</p>
          </div>
          <label className="field">
            <span>{t("Username", "பயனர் பெயர்")}</span>
            <input className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus />
          </label>
          <label className="field">
            <span>{t("Password", "கடவுச்சொல்")}</span>
            <input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </label>
          <ErrLine msg={err} />
          <button ref={btn} className="btn primary lg" disabled={busy || !username || !password}>
            {busy ? <span className="spinner" /> : <LogIn size={20} />} {t("Sign in", "உள்நுழைக")}
          </button>

          {demo.length > 0 && (
            <div className="stack" style={{ gap: 8, marginTop: 10 }}>
              <div className="eyebrow">{t("Demo accounts · test data only", "டெமோ கணக்குகள் · சோதனைத் தரவு மட்டும்")}</div>
              {demo.map((d) => (
                <div className="demo-acc" key={d.username}>
                  <div className="row" style={{ gap: 12 }}>
                    <span className={`avatar ${d.role === "admin" ? "admin" : ""}`}><UserRound size={18} /></span>
                    <div>
                      <b>{d.display_name}</b>
                      <small>{d.role === "admin" ? t("Administrator · no case access", "நிர்வாகி · வழக்கு அணுகல் இல்லை") : `${t("Investigating officer", "விசாரணை அதிகாரி")} · ${d.station}`}</small>
                    </div>
                  </div>
                  <button type="button" className="btn sm" onClick={() => {
                    setUsername(d.username);
                    setPassword(d.password);
                    setErr(null);
                    setTimeout(() => btn.current?.focus(), 0);
                  }}>{t("Use", "நிரப்பு")}</button>
                </div>
              ))}
            </div>
          )}
          <p className="faint" style={{ fontSize: 13 }}>{L({ en: "Five wrong passwords lock the account for five minutes. The screen locks after 30 minutes without use.", ta: "ஐந்து முறை தவறான கடவுச்சொல் → ஐந்து நிமிடம் கணக்கு பூட்டு. 30 நிமிடம் பயன்பாடு இல்லையெனில் திரை பூட்டப்படும்." })}</p>
        </form>
      </section>
    </div>
  );
}
