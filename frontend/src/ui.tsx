import { useEffect, useRef, useState } from "react";
import { CircleAlert, CircleCheck } from "lucide-react";
import { ig, type Cite } from "./api";
import { useApp, useT, type Toast } from "./ctx";

/** Logo: a property tag carrying பு, the first letter of புலன். */
export function Mark({ size = 40 }: { size?: number }) {
  return (
    <span className="mark" style={{ width: size, height: size * 1.1 }} aria-hidden>
      <svg viewBox="0 0 40 44">
        <path d="M9 1.5h22l7.5 7.5v33.5H1.5V9z" fill="var(--panel)" stroke="var(--text)" strokeWidth="2" />
        <circle cx="20" cy="10" r="3.2" fill="var(--coral)" />
        <path d="M20 7 C 24 -2, 34 -2, 36 4" fill="none" stroke="var(--faint)" strokeWidth="1.2" />
        <text x="20" y="34" textAnchor="middle" fontSize="17" fontWeight="800" fill="var(--text)"
          style={{ fontFamily: "var(--serif)" }}>பு</text>
      </svg>
    </span>
  );
}

/** Label in the current language with the other language underneath. */
export function Bil({ en, ta, block }: { en: string; ta: string; block?: boolean }) {
  const { t, o } = useT();
  return (
    <span className="bi" style={block ? { display: "block" } : undefined}>
      {t(en, ta)}
      <small className="ta-sub">{o(en, ta)}</small>
    </span>
  );
}

const provider = (file: string) => {
  const p = file.replace(/\.[^.]+$/, "").split("_");
  const name = (p[1] ?? p[0]).replace(/([a-z])([A-Z])/g, "$1 $2");
  return name;
};

/** Citation chip shaped like an evidence tag; opens the original row. */
export function CiteTag({ caseId, cite, label }: { caseId: number; cite: Cite; label?: string }) {
  const { openEvidence } = useApp();
  const { t } = useT();
  return (
    <button
      type="button"
      className={`tag ${cite.t}`}
      title={`${cite.file} · ${t("row", "வரி")} ${cite.row}`}
      onClick={(e) => {
        e.stopPropagation();
        openEvidence(caseId, cite);
      }}
    >
      {label ?? `${provider(cite.file)} · ${t("row", "வரி")} ${ig(cite.row)}`}
    </button>
  );
}

const reduced = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** A SHA-256 that resolves out of noise, the way a fingerprint is taken. */
export function HashText({ value, ms = 650 }: { value: string; ms?: number }) {
  const [shown, setShown] = useState(reduced() ? value : "");
  useEffect(() => {
    if (reduced()) {
      setShown(value);
      return;
    }
    const hex = "0123456789abcdef";
    const t0 = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const k = Math.min(1, (now - t0) / ms);
      const fixed = Math.floor(k * value.length);
      let s = value.slice(0, fixed);
      for (let i = fixed; i < value.length; i++) s += hex[(Math.random() * 16) | 0];
      setShown(s);
      if (k < 1) raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, ms]);
  return <span>{shown}</span>;
}

/** Number that counts up once when it appears. */
export function CountUp({ value, ms = 800, format = ig }: { value: number; ms?: number; format?: (n: number) => string }) {
  const [n, setN] = useState(reduced() ? value : 0);
  const from = useRef(0);
  useEffect(() => {
    if (reduced()) {
      setN(value);
      return;
    }
    const start = from.current;
    const t0 = performance.now();
    let raf = 0;
    const tick = (now: number) => {
      const k = Math.min(1, (now - t0) / ms);
      const e = 1 - Math.pow(1 - k, 3);
      setN(Math.round(start + (value - start) * e));
      if (k < 1) raf = requestAnimationFrame(tick);
      else from.current = value;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [value, ms]);
  return <>{format(n)}</>;
}

/** Round seal: every figure in the answer was recomputed from the source rows. */
export function Seal({ passed, checked }: { passed: number; checked: number }) {
  const { t } = useT();
  const ok = passed === checked;
  const ring = t("RE-COMPUTED FROM SOURCE ROWS • ", "மூலப் பதிவுகளிலிருந்து மீண்டும் கணக்கிடப்பட்டது • ");
  const id = useRef(`s${Math.random().toString(36).slice(2, 8)}`).current;
  return (
    <div className={`seal ${ok ? "" : "bad"}`} role="img"
      aria-label={t(`${passed} of ${checked} figures verified`, `${checked} இல் ${passed} எண்ணிக்கைகள் சரிபார்க்கப்பட்டன`)}>
      <svg viewBox="0 0 100 100">
        <defs>
          <path id={id} d="M50,50 m-38,0 a38,38 0 1,1 76,0 a38,38 0 1,1 -76,0" />
        </defs>
        <circle cx="50" cy="50" r="47" fill="none" stroke="currentColor" strokeWidth="1.5" />
        <circle cx="50" cy="50" r="29" fill="color-mix(in srgb, currentColor 12%, transparent)" stroke="currentColor" strokeWidth="1.2" />
        <g className="rot">
          <text fontSize="8.2" fontFamily="var(--mono)" fontWeight="600" fill="currentColor" letterSpacing="1.2">
            <textPath href={`#${id}`} textLength="236" lengthAdjust="spacingAndGlyphs">{ring}</textPath>
          </text>
        </g>
        <text x="50" y="52" textAnchor="middle" fontSize="17" fontFamily="var(--mono)" fontWeight="700" fill="currentColor">
          {passed}/{checked}
        </text>
        <text x="50" y="64" textAnchor="middle" fontSize="7" fontFamily="var(--mono)" fontWeight="600" fill="currentColor" letterSpacing="1">
          {ok ? t("VERIFIED", "சரி") : t("MISMATCH", "பொருந்தவில்லை")}
        </text>
      </svg>
    </div>
  );
}

export function Toasts({ items }: { items: Toast[] }) {
  const { L } = useT();
  return (
    <div className="toasts" aria-live="polite">
      {items.map((x) => (
        <div key={x.id} className={`toast ${x.kind}`}>
          {x.kind === "err" ? <CircleAlert size={20} /> : <CircleCheck size={20} />}
          <span>{L(x.msg)}</span>
        </div>
      ))}
    </div>
  );
}

/** Error message from the server in the current language. */
export function ErrLine({ msg }: { msg: { en: string; ta: string } | null }) {
  const { L } = useT();
  if (!msg) return null;
  return (
    <div className="err-line" role="alert">
      <CircleAlert size={18} />
      <span>{L(msg)}</span>
    </div>
  );
}

/** Highlights money, phone numbers and long identifiers inside answer text. */
export function RichText({ text }: { text: string }) {
  const parts = text.split(/(₹[\d,]+(?:\.\d{2})?|\b\d{12,18}\b|\b[6-9]\d{9}\b)/g);
  return (
    <>
      {parts.map((p, i) =>
        i % 2 === 0 ? (
          p
        ) : p.startsWith("₹") ? (
          <span key={i} className="k-money">{p}</span>
        ) : p.length === 10 ? (
          <span key={i} className="k-phone">{p}</span>
        ) : (
          <span key={i} className="k-id">{p}</span>
        ),
      )}
    </>
  );
}
