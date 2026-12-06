import { useState } from "react";
import { Lock, LogOut, Unlock } from "lucide-react";
import { api, ApiError, type Bi, type User } from "../api";
import { useT } from "../ctx";
import { ErrLine } from "../ui";

export default function LockScreen({ user, onUnlocked, onSignOut }: { user: User | null; onUnlocked: (u: User) => void; onSignOut: () => void }) {
  const { t } = useT();
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<Bi | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    try {
      onUnlocked(await api<User>("/unlock", { password: pw }));
    } catch (x) {
      setErr(x instanceof ApiError ? x.msg : { en: "Cannot reach the server.", ta: "சேவையகத்தை அடைய முடியவில்லை." });
      setPw("");
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="lock">
      <form className="lock-card" onSubmit={submit}>
        <div className="lock-ring"><Lock size={44} /></div>
        <div>
          <h1>{t("Screen locked", "திரை பூட்டப்பட்டது")}</h1>
          <p className="muted" style={{ marginTop: 8 }}>
            {user ? `${user.display_name} · ` : ""}
            {t("Locked after 30 minutes without use, or by hand. Case data stays hidden until the password is entered.",
               "30 நிமிடம் பயன்பாடு இல்லாததால் அல்லது கையால் பூட்டப்பட்டது. கடவுச்சொல் இடும் வரை வழக்குத் தரவு மறைக்கப்படும்.")}
          </p>
        </div>
        <input className="input" type="password" autoFocus autoComplete="current-password" placeholder={t("Password", "கடவுச்சொல்")}
          value={pw} onChange={(e) => setPw(e.target.value)} aria-label={t("Password", "கடவுச்சொல்")} />
        <ErrLine msg={err} />
        <button className="btn primary lg" disabled={busy || !pw}>{busy ? <span className="spinner" /> : <Unlock size={20} />} {t("Unlock", "திற")}</button>
        <button type="button" className="btn ghost" onClick={onSignOut}><LogOut size={18} /> {t("Sign out instead", "வெளியேறு")}</button>
      </form>
    </div>
  );
}
