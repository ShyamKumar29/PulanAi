import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, hooks, type Cite, type Lang, type Status, type User } from "./api";
import { Ctx, type AppCtx, type Toast } from "./ctx";
import { Toasts } from "./ui";
import Login from "./components/Login";
import LockScreen from "./components/LockScreen";
import TopBar from "./components/TopBar";
import StatusBar from "./components/StatusBar";
import Cases from "./components/Cases";
import Workspace, { type StepId } from "./components/Workspace";
import Admin from "./components/Admin";
import EvidenceDrawer from "./components/EvidenceDrawer";

type View = { name: "cases" } | { name: "case"; id: number; step: StepId };
const IDLE_MS = 30 * 60 * 1000;

function readHash(): View {
  const m = location.hash.match(/^#\/case\/(\d+)\/?(\w+)?/);
  return m ? { name: "case", id: Number(m[1]), step: (m[2] as StepId) || "folder" } : { name: "cases" };
}

export default function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined);
  const [locked, setLocked] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const [lang, setLang] = useState<Lang>(() => (localStorage.getItem("pulan.lang") as Lang) || "en");
  const [theme, setTheme] = useState<"night" | "day">(() => (localStorage.getItem("pulan.theme") as "night" | "day") || "day");
  const [view, setView] = useState<View>(readHash);
  const [caseTitle, setCaseTitle] = useState<{ cr: string; title: string } | null>(null);
  const [evidence, setEvidence] = useState<{ caseId: number; cite: Cite } | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);
  const lastActive = useRef(Date.now());

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("pulan.theme", theme);
  }, [theme]);
  useEffect(() => {
    document.documentElement.lang = lang;
    localStorage.setItem("pulan.lang", lang);
  }, [lang]);

  // keep the address bar in step: a reload returns to the same screen and the browser's Back button goes back one
  const replaceNext = useRef(true);       // the first sync, redirects and Back itself must not add a Back step
  useEffect(() => {
    const h = view.name === "case" ? `#/case/${view.id}/${view.step}` : "#/";
    if (location.hash !== h) history[replaceNext.current ? "replaceState" : "pushState"](null, "", h);
    replaceNext.current = false;
  }, [view]);
  useEffect(() => {
    const back = () => {
      replaceNext.current = true;
      setView(readHash());
    };
    window.addEventListener("popstate", back);
    return () => window.removeEventListener("popstate", back);
  }, []);

  const toast = useCallback((msg: { en: string; ta: string }, kind: "ok" | "err" = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((x) => [...x, { id, kind, msg }]);
    setTimeout(() => setToasts((x) => x.filter((y) => y.id !== id)), 5200);
  }, []);

  const refreshStatus = useCallback(() => {
    api<Status>("/status").then(setStatus).catch(() => {});
  }, []);

  useEffect(() => {
    hooks.onLocked = () => setLocked(true);
    hooks.onSignedOut = () => {
      setUser(null);
      setLocked(false);
    };
    api<User | null>("/me")
      .then((u) => setUser(u))
      .catch(() => setUser(null)); // 423 also lands here: the lock screen shows via hooks.onLocked
  }, []);

  useEffect(() => {
    if (user && !locked) refreshStatus();
  }, [user, locked, refreshStatus]);

  // 30 minutes without input locks the screen here as well as on the server (FR-1)
  useEffect(() => {
    if (!user) return;
    const mark = () => (lastActive.current = Date.now());
    const evs = ["mousemove", "keydown", "mousedown", "wheel", "touchstart"] as const;
    evs.forEach((e) => window.addEventListener(e, mark, { passive: true }));
    const iv = setInterval(() => {
      if (!locked && Date.now() - lastActive.current > IDLE_MS) {
        api("/lock", {}).catch(() => {});
        setLocked(true);
      }
    }, 15000);
    return () => {
      evs.forEach((e) => window.removeEventListener(e, mark));
      clearInterval(iv);
    };
  }, [user, locked]);

  const ctx: AppCtx = useMemo(
    () => ({ lang, user: user ?? null, status, refreshStatus, toast, openEvidence: (caseId, cite) => setEvidence({ caseId, cite }) }),
    [lang, user, status, refreshStatus, toast],
  );

  const lockNow = () => {
    api("/lock", {}).catch(() => {});
    setLocked(true);
  };
  const signOut = async () => {
    await api("/logout", {}).catch(() => {});
    setUser(null);
    setLocked(false);
    setView({ name: "cases" });
    setStatus(null);
  };

  if (user === undefined && !locked) return <Ctx.Provider value={ctx}><div className="lock" /></Ctx.Provider>;

  const shared = (
    <>
      <TopBar
        lang={lang} setLang={setLang} theme={theme} setTheme={setTheme}
        onHome={() => setView({ name: "cases" })}
        caseChip={view.name === "case" ? caseTitle : null}
        onLock={lockNow} onSignOut={signOut}
      />
      <StatusBar />
    </>
  );

  return (
    <Ctx.Provider value={ctx}>
      {locked ? (
        <LockScreen
          user={user ?? null}
          onUnlocked={(u) => {
            setUser(u);
            setLocked(false);
            lastActive.current = Date.now();
          }}
          onSignOut={signOut}
        />
      ) : !user ? (
        <Login lang={lang} setLang={setLang} theme={theme} setTheme={setTheme} onSignedIn={(u) => {
          setUser(u);
          lastActive.current = Date.now();
          if (u.role === "admin") setView({ name: "cases" });
        }} />
      ) : user.role === "admin" ? (
        <div className="shell no-rail">
          {shared}
          <main className="main"><Admin /></main>
        </div>
      ) : view.name === "case" ? (
        <Workspace
          key={view.id}
          caseId={view.id}
          step={view.step}
          setStep={(step, replace) => {
            replaceNext.current = !!replace;
            setView({ name: "case", id: view.id, step });
          }}
          onTitle={setCaseTitle}
          onMissing={() => {
            replaceNext.current = true;
            setView({ name: "cases" });
          }}
          chrome={shared}
        />
      ) : (
        <div className="shell no-rail">
          {shared}
          <main className="main"><Cases onOpen={(id, step) => setView({ name: "case", id, step: step ?? "folder" })} /></main>
        </div>
      )}
      {evidence && <EvidenceDrawer {...evidence} onClose={() => setEvidence(null)} />}
      <Toasts items={toasts} />
    </Ctx.Provider>
  );
}
