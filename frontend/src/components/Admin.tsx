import { useCallback, useEffect, useState } from "react";
import { Ban, Link2, Lock, Plus, RefreshCw, ShieldCheck, ShieldX, UserPlus } from "lucide-react";
import { api, ApiError, type AuditEntry, type Bi } from "../api";
import { useApp, useT } from "../ctx";
import { ErrLine } from "../ui";

type U = { id: number; username: string; display_name: string; rank_title: string; station: string; role: string; active: boolean; created_at: string };
type Verify = { ok: boolean; entries: number; head?: string; broken_at?: number; reason?: string; ms: number };

function AuditTab() {
  const { t } = useT();
  const { refreshStatus } = useApp();
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [v, setV] = useState<Verify | null>(null);
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => {
    api<{ entries: AuditEntry[] }>("/admin/audit?limit=300").then((x) => setRows(x.entries)).catch(() => {});
  }, []);
  useEffect(load, [load]);
  const verify = async () => {
    setBusy(true);
    try {
      setV(await api<Verify>("/admin/audit/verify", {}));
      load();
      refreshStatus();
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="stack">
      <div className="row wrap">
        <p className="muted grow" style={{ maxWidth: 760 }}>
          {t("Every sign-in, scan, import, question, record view and document is written here. Each entry carries the SHA-256 of the one before it, so removing or editing any entry breaks the chain.",
             "ஒவ்வொரு உள்நுழைவு, ஸ்கேன், இறக்கம், கேள்வி, பதிவுப் பார்வை, ஆவணம் இங்கே பதிவாகும். ஒவ்வொரு பதிவும் அதற்கு முந்தையதன் SHA-256 ஐக் கொண்டுள்ளது; எதையும் நீக்கினால் அல்லது திருத்தினால் சங்கிலி உடையும்.")}
        </p>
        <button className="btn" onClick={load}><RefreshCw size={17} /> {t("Refresh", "புதுப்பி")}</button>
        <button className="btn primary" onClick={verify} disabled={busy}>{busy ? <span className="spinner" /> : <Link2 size={18} />} {t("Verify the chain", "சங்கிலியைச் சரிபார்")}</button>
      </div>
      {v && (
        <div className={`callout ${v.ok ? "ok" : "risk"}`}>
          {v.ok ? <ShieldCheck size={20} /> : <ShieldX size={20} />}
          <span>
            {v.ok
              ? t(`Chain intact: all ${v.entries} entries recomputed in ${v.ms} ms. Head ${v.head?.slice(0, 16)}…`,
                  `சங்கிலி முழுமை: ${v.entries} பதிவுகளும் ${v.ms} ms இல் மீண்டும் கணக்கிடப்பட்டன. தலை ${v.head?.slice(0, 16)}…`)
              : t(`Chain broken at entry #${v.broken_at}: ${v.reason}`, `பதிவு #${v.broken_at} இல் சங்கிலி உடைந்துள்ளது: ${v.reason}`)}
          </span>
        </div>
      )}
      <div className="tbl-wrap tall chain" style={{ maxHeight: 560 }}>
        <table className="tbl">
          <thead>
            <tr><th className="n">#</th><th>{t("Time", "நேரம்")}</th><th>{t("Who", "யார்")}</th><th>{t("Action", "செயல்")}</th><th>{t("Case", "வழக்கு")}</th><th>{t("Detail", "விவரம்")}</th><th>{t("Chain", "சங்கிலி")}</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.seq}>
                <td className="n">{r.seq}</td>
                <td className="m">{r.ts}</td>
                <td><span style={{ fontWeight: 560 }}>{r.user ?? "system"}</span> <span className="faint mono" style={{ fontSize: 12 }}>{r.role}</span></td>
                <td className={`act ${/denied|failed/.test(r.action) ? "denied" : ""} ${/mismatch/.test(r.action) ? "mismatch" : ""}`}>{r.action}</td>
                <td className="n">{r.case_id ?? "—"}</td>
                <td><div className="detail" title={JSON.stringify(r.detail)}>{JSON.stringify(r.detail)}</div></td>
                <td className="h"><span className="link">{r.prev.slice(0, 6)} →</span> {r.hash.slice(0, 6)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function UsersTab() {
  const { t } = useT();
  const { toast, refreshStatus, user: me } = useApp();
  const [users, setUsers] = useState<U[]>([]);
  const [f, setF] = useState({ username: "", display_name: "", rank_title: "", station: "", role: "io", password: "" });
  const [err, setErr] = useState<Bi | null>(null);
  const load = useCallback(() => api<U[]>("/admin/users").then(setUsers).catch(() => {}), []);
  useEffect(() => {
    load();
  }, [load]);
  const toggle = async (u: U) => {
    try {
      await api(`/admin/users/${u.id}/active`, { active: !u.active });
      load();
      refreshStatus();
    } catch (x) {
      if (x instanceof ApiError) toast(x.msg, "err");
    }
  };
  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    try {
      await api("/admin/users", f);
      setF({ username: "", display_name: "", rank_title: "", station: "", role: "io", password: "" });
      load();
      refreshStatus();
      toast({ en: "Account created.", ta: "கணக்கு உருவாக்கப்பட்டது." });
    } catch (x) {
      setErr(x instanceof ApiError && x.status === 422
        ? { en: "Username: lower-case letters and digits, 3–31 characters. Password: at least 8 characters.", ta: "பயனர் பெயர்: சிறிய எழுத்துகள், எண்கள், 3–31 எழுத்துகள். கடவுச்சொல்: குறைந்தது 8 எழுத்துகள்." }
        : x instanceof ApiError ? x.msg : null);
    }
  };
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <div className="stack">
      <div className="tbl-wrap">
        <table className="tbl">
          <thead><tr><th>{t("Username", "பயனர் பெயர்")}</th><th>{t("Name", "பெயர்")}</th><th>{t("Station", "நிலையம்")}</th><th>{t("Role", "பங்கு")}</th><th>{t("Created", "உருவாக்கம்")}</th><th>{t("Status", "நிலை")}</th></tr></thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id}>
                <td className="m">{u.username}</td>
                <td>{u.display_name} <span className="ta-sub">{u.rank_title}</span></td>
                <td className="muted" style={{ fontSize: 14.5 }}>{u.station}</td>
                <td><span className={`badge ${u.role === "admin" ? "low" : "medium"}`}>{u.role === "admin" ? t("admin", "நிர்வாகி") : "IO"}</span></td>
                <td className="m faint">{u.created_at}</td>
                <td>
                  {u.id === me?.id ? <span className="faint">{t("Active · this is you", "செயலில் · இது நீங்கள்")}</span> : (
                    <button className={`btn sm ${u.active ? "" : "danger"}`} onClick={() => toggle(u)}>
                      {u.active ? t("Active · disable", "செயலில் · முடக்கு") : t("Disabled · enable", "முடக்கப்பட்டது · இயக்கு")}
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <form className="panel stack" onSubmit={add}>
        <h3><UserPlus size={20} style={{ verticalAlign: -3, marginRight: 8 }} />{t("Add an account", "கணக்கைச் சேர்")}</h3>
        <div className="row wrap" style={{ alignItems: "flex-start" }}>
          <label className="field" style={{ width: 200 }}><span>{t("Username", "பயனர் பெயர்")}</span><input className="input mono" value={f.username} onChange={set("username")} required /></label>
          <label className="field grow"><span>{t("Display name", "காட்டும் பெயர்")}</span><input className="input" value={f.display_name} onChange={set("display_name")} required /></label>
          <label className="field" style={{ width: 230 }}><span>{t("Rank", "பதவி")}</span><input className="input" value={f.rank_title} onChange={set("rank_title")} /></label>
        </div>
        <div className="row wrap" style={{ alignItems: "flex-start" }}>
          <label className="field grow"><span>{t("Police station", "காவல் நிலையம்")}</span><input className="input" value={f.station} onChange={set("station")} /></label>
          <label className="field" style={{ width: 200 }}><span>{t("Role", "பங்கு")}</span>
            <select className="input" style={{ height: 52 }} value={f.role} onChange={set("role")}>
              <option value="io">{t("Investigating officer", "விசாரணை அதிகாரி")}</option>
              <option value="admin">{t("Administrator", "நிர்வாகி")}</option>
            </select>
          </label>
          <label className="field" style={{ width: 230 }}><span>{t("Initial password", "தொடக்கக் கடவுச்சொல்")}</span><input className="input" type="password" autoComplete="new-password" value={f.password} onChange={set("password")} required minLength={8} /></label>
        </div>
        <ErrLine msg={err} />
        <div className="row" style={{ justifyContent: "flex-end" }}><button className="btn primary"><Plus size={18} /> {t("Create account", "கணக்கை உருவாக்கு")}</button></div>
        <p className="faint" style={{ fontSize: 13.5 }}>{t("Passwords are stored as bcrypt hashes. Disabling an account ends its open sessions at once.", "கடவுச்சொற்கள் bcrypt ஹாஷாகச் சேமிக்கப்படும். கணக்கை முடக்கினால் அதன் திறந்த அமர்வுகள் உடனே முடியும்.")}</p>
      </form>
    </div>
  );
}

function ChecksTab() {
  const { t, L } = useT();
  const { refreshStatus } = useApp();
  const [tamper, setTamper] = useState<{ refused: boolean; message: string } | null>(null);
  const [denied, setDenied] = useState<{ status: number; msg: Bi } | null>(null);
  const tryTamper = async () => {
    setTamper(await api("/admin/audit/tamper-test", {}));
    refreshStatus();
  };
  const tryEvidence = async () => {
    try {
      await api("/cases/1/ask", { question: "Where did the money go?" });
      setDenied({ status: 200, msg: { en: "The request was allowed.", ta: "கோரிக்கை அனுமதிக்கப்பட்டது." } });
    } catch (x) {
      if (x instanceof ApiError) setDenied({ status: x.status, msg: x.msg });
    }
    refreshStatus();
  };
  return (
    <div className="board" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(380px, 1fr))" }}>
      <div className="panel stack">
        <h3><Lock size={20} style={{ verticalAlign: -3, marginRight: 8 }} className="amber" />{t("Try to edit the audit log", "தணிக்கைப் பதிவைத் திருத்த முயலுங்கள்")}</h3>
        <p className="muted" style={{ fontSize: 15.5 }}>{t("Runs UPDATE on the oldest entry, as an attacker with database access would. A trigger in PostgreSQL must refuse it.",
          "தரவுத்தள அணுகல் உள்ள தாக்குதலாளர் போல, மிகப் பழைய பதிவின் மீது UPDATE இயக்கும். PostgreSQL தூண்டி அதை மறுக்க வேண்டும்.")}</p>
        <button className="btn" onClick={tryTamper}>{t("Run the tamper test", "திருத்த முயற்சி சோதனை")}</button>
        {tamper && (
          <div className={`callout ${tamper.refused ? "ok" : "risk"}`}>
            {tamper.refused ? <ShieldCheck size={20} /> : <ShieldX size={20} />}
            <span>{tamper.refused ? t("Refused by the database:", "தரவுத்தளம் மறுத்தது:") : t("NOT refused:", "மறுக்கப்படவில்லை:")} <span className="mono">{tamper.message}</span></span>
          </div>
        )}
      </div>
      <div className="panel stack">
        <h3><Ban size={20} style={{ verticalAlign: -3, marginRight: 8 }} className="coral" />{t("Try to open case evidence as admin", "நிர்வாகியாக வழக்கு ஆதாரத்தைத் திறக்க முயலுங்கள்")}</h3>
        <p className="muted" style={{ fontSize: 15.5 }}>{t("Asks a question on a case with this administrator session. The server checks the role on every request, not just in the menu.",
          "இந்த நிர்வாகி அமர்வுடன் ஒரு வழக்கில் கேள்வி கேட்கும். பட்டியலில் மட்டுமல்ல, ஒவ்வொரு கோரிக்கையிலும் சேவையகம் பங்கைச் சரிபார்க்கும்.")}</p>
        <button className="btn" onClick={tryEvidence}>{t("Try it", "முயலுங்கள்")}</button>
        {denied && (
          <div className={`callout ${denied.status === 403 ? "ok" : "risk"}`}>
            {denied.status === 403 ? <ShieldCheck size={20} /> : <ShieldX size={20} />}
            <span><span className="mono">HTTP {denied.status}</span> · {L(denied.msg)}</span>
          </div>
        )}
      </div>
    </div>
  );
}

export default function Admin() {
  const { t } = useT();
  const [tab, setTab] = useState<"audit" | "users" | "checks">("audit");
  return (
    <div className="page">
      <div className="page-head">
        <h1>
          {t("Administration", "நிர்வாகம்")}
          <small>{t("Accounts and the audit log. Case evidence, questions and documents are closed to this role.",
                    "கணக்குகள் மற்றும் தணிக்கைப் பதிவு. வழக்கு ஆதாரம், கேள்விகள், ஆவணங்கள் இந்தப் பங்குக்கு மூடப்பட்டவை.")}</small>
        </h1>
      </div>
      <div className="tabs" role="tablist">
        {([["audit", "Audit log", "தணிக்கைப் பதிவு"], ["users", "Accounts", "கணக்குகள்"], ["checks", "Security checks", "பாதுகாப்புச் சோதனைகள்"]] as const).map(([k, en, ta]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{t(en, ta)}</button>
        ))}
      </div>
      {tab === "audit" ? <AuditTab /> : tab === "users" ? <UsersTab /> : <ChecksTab />}
    </div>
  );
}
