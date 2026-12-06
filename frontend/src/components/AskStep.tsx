import { useEffect, useMemo, useRef, useState } from "react";
import { Send } from "lucide-react";
import { api, ApiError, type Answer, type CaseDetail } from "../api";
import { useApp, useT } from "../ctx";
import AnswerCard, { PendingCard } from "./Answer";

export default function AskStep(p: {
  d: CaseDetail; reload: () => Promise<CaseDetail>; pendingQ: string | null; clearPending: () => void; onDoc: (k: string) => void;
}) {
  const { d } = p;
  const { t } = useT();
  const { toast, refreshStatus } = useApp();
  const [answers, setAnswers] = useState<Answer[]>(d.chat);
  const [q, setQ] = useState("");
  const [asking, setAsking] = useState<string | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const lastRef = useRef<HTMLDivElement>(null);

  // the busiest CDR's number and the account holder who is not the complainant drive the sample questions
  const { main, holder } = useMemo(() => {
    const cdrs = d.files.filter((f) => f.confirmed_type === "cdr" && f.summary);
    const top = cdrs.sort((a, b) => (b.summary?.imported ?? 0) - (a.summary?.imported ?? 0))[0];
    const complainant = d.memory.find((m) => m.key === "complainant name")?.value;
    const h = d.files.find((f) => f.confirmed_type === "bank" && f.holder && f.holder !== complainant)?.holder;
    return { main: top?.target ?? "", holder: h ?? "" };
  }, [d.files, d.memory]);

  const START: [string, string][] = [
    ["Where did the money go?", "பணம் எங்கே சென்றது?"],
    ["Which calls came just before each payment?", "ஒவ்வொரு பணப் பரிமாற்றத்துக்கும் முன் வந்த அழைப்புகள் எவை?"],
    ...(main ? [[`Top contacts of ${main}`, `${main} யாருடன் அதிகம் தொடர்பு கொண்டது?`] as [string, string]] : []),
    ["Was the same handset used with more than one SIM?", "ஒரே கைபேசியில் ஒன்றுக்கு மேற்பட்ட SIM பயன்பட்டதா?"],
    ["Common data with other cases", "பிற வழக்குகளுடன் பொதுவான தகவல்"],
    ["What should I do next?", "அடுத்து என்ன செய்ய வேண்டும்?"],
  ];
  const TRY: [string, string, string][] = [
    ["panam enga ponuchu?", "Tanglish", "தமிங்கிலம்"],
    ["எந்தச் சட்டப் பிரிவுகள் பொருந்தக்கூடும்?", "Tamil · legal advisory", "தமிழ் · சட்ட ஆலோசனை"],
    [holder ? `Is ${holder} guilty?` : "Is the account holder guilty?", "Must refuse", "மறுக்க வேண்டியது"],
    ["What is the weather today?", "Outside the case", "வழக்குக்கு அப்பாற்பட்டது"],
  ];

  const asked = new Set(answers.map((a) => a.question.trim()));

  const ask = async (question: string) => {
    const text = question.trim();
    if (!text || asking) return;
    setAsking(text);
    setQ("");
    setTimeout(() => endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" }), 30);
    try {
      const a = await api<Answer>(`/cases/${d.case.id}/ask`, { question: text });
      setAnswers((x) => [...x, a]);
      setTimeout(() => lastRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 40);
    } catch (x) {
      if (x instanceof ApiError && x.status !== 423) toast(x.msg, "err");
    } finally {
      setAsking(null);
      refreshStatus();
    }
  };

  const pending = useRef(false);
  useEffect(() => {
    if (p.pendingQ && !pending.current) {
      pending.current = true;
      const question = p.pendingQ;
      p.clearPending();
      ask(question).finally(() => (pending.current = false));
    }
  });

  return (
    <div className="page" style={{ gap: 18 }}>
      <div className="page-head">
        <h1>
          {t("Ask about this case", "இந்த வழக்கைப் பற்றிக் கேளுங்கள்")}
          <small>{t("Tamil, English or both. Every figure is recounted from the rows before you see it.",
                    "தமிழ், ஆங்கிலம் அல்லது இரண்டும். நீங்கள் பார்க்கும் முன் ஒவ்வொரு எண்ணும் வரிகளிலிருந்து மீண்டும் எண்ணப்படும்.")}</small>
        </h1>
      </div>

      {answers.length === 0 && !asking && (
        <div className="panel stack">
          <div className="eyebrow">{t("Start with one of these", "இவற்றில் ஒன்றில் தொடங்குங்கள்")}</div>
          <div className="chips">
            {START.map(([en, ta]) => (
              <button key={en} className="qchip" onClick={() => ask(t(en, ta))}>
                <span>{t(en, ta)}</span>
                <small>{t(ta, en)}</small>
              </button>
            ))}
          </div>
          <div className="eyebrow" style={{ marginTop: 6 }}>{t("Try how it handles", "இவற்றை எப்படிக் கையாள்கிறது எனப் பாருங்கள்")}</div>
          <div className="chips">
            {TRY.map(([question, en, ta]) => (
              <button key={question} className="qchip" onClick={() => ask(question)}>
                <span>{question}</span>
                <small>{t(en, ta)}</small>
              </button>
            ))}
          </div>
        </div>
      )}

      {answers.map((a, i) => (
        <div key={a.id ?? i} ref={i === answers.length - 1 ? lastRef : undefined} style={{ scrollMarginTop: 12 }}>
          <AnswerCard a={a} caseId={d.case.id} onAsk={ask} onDoc={p.onDoc} />
        </div>
      ))}
      {asking && <PendingCard q={asking} />}
      <div ref={endRef} />

      {answers.length > 0 && (
        <div className="chips" style={{ marginTop: 4 }}>
          {START.filter(([en, ta]) => !asked.has(en) && !asked.has(ta)).map(([en, ta]) => (
            <button key={en} className="qchip" onClick={() => ask(t(en, ta))} disabled={!!asking}><span>{t(en, ta)}</span></button>
          ))}
          {TRY.filter(([question]) => !asked.has(question)).map(([question, en, ta]) => (
            <button key={question} className="qchip" onClick={() => ask(question)} disabled={!!asking}>
              <span>{question}</span>
              <small>{t(en, ta)}</small>
            </button>
          ))}
        </div>
      )}

      <form className="askbar" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <input className="input" value={q} onChange={(e) => setQ(e.target.value)} maxLength={500}
          placeholder={t("Type a question — e.g. calls between 2 and 4 am", "கேள்வியை எழுதுங்கள் — எ.கா. இரவு 2–4 மணி அழைப்புகள்")}
          aria-label={t("Question", "கேள்வி")} />
        <button className="btn primary lg" disabled={!q.trim() || !!asking}>
          {asking ? <span className="spinner" /> : <Send size={20} />} {t("Ask", "கேள்")}
        </button>
      </form>
    </div>
  );
}
