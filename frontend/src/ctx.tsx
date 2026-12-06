import { createContext, useContext } from "react";
import type { Bi, Cite, Lang, Status, User } from "./api";

export type Toast = { id: number; kind: "ok" | "err"; msg: Bi };

export type AppCtx = {
  lang: Lang;
  user: User | null;
  status: Status | null;
  refreshStatus: () => void;
  openEvidence: (caseId: number, cite: Cite) => void;
  toast: (msg: Bi, kind?: "ok" | "err") => void;
};

export const Ctx = createContext<AppCtx>(null as unknown as AppCtx);
export const useApp = () => useContext(Ctx);

/** L(bi) picks the current language; t(en, ta) for literals in the interface. */
export function useT() {
  const { lang } = useApp();
  const L = (b: Bi | string | null | undefined): string => (b == null ? "" : typeof b === "string" ? b : b[lang] || b.en);
  const t = (en: string, ta: string) => (lang === "ta" ? ta : en);
  /** the other language, shown small under a label so either reader finds their way */
  const o = (en: string, ta: string) => (lang === "ta" ? en : ta);
  return { lang, L, t, o };
}
