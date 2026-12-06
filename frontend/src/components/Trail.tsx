import { useEffect, useMemo, useState } from "react";
import { ArrowRight, Banknote, CornerUpLeft, Landmark, PhoneCall, ShieldAlert } from "lucide-react";
import { api, ApiError, inrPaise, paise, type Bi, type CaseDetail, type Cite, type Trail as TrailT } from "../api";
import { useApp, useT } from "../ctx";

/** "Vaigai Bank a/c 20187465230011 (LAKSHMI S)" -> parts; numbers and names read the same in both languages */
function acct(b?: Bi) {
  const m = b?.en.match(/^(.*?) a\/c (\S+) \((.*)\)$/);
  return m ? { bank: m[1], acc: m[2], holder: m[3] } : { bank: "", acc: b?.en ?? "", holder: "" };
}
const toDate = (s: string) => {
  const [d, m, y, hh, mm] = s.split(/[- :]/).map(Number);
  return new Date(y, m - 1, d, hh, mm).getTime();
};

function Pipe({ amount, cap, color }: { amount: string; cap: string; color?: "cyan" }) {
  return (
    <div className="fpipe">
      <span className="amt">{amount}</span>
      <svg viewBox="0 0 160 26" preserveAspectRatio="none">
        <line x1="4" y1="13" x2="146" y2="13" className={`flowline ${color ?? ""}`} />
        <path d="M146 6 L157 13 L146 20 Z" className="flowhead" />
      </svg>
      <span className="cap">{cap}</span>
    </div>
  );
}

function Conn({ label, hot }: { label: string; hot?: boolean }) {
  return (
    <div className="lconn">
      <span className={hot ? "hot" : ""}>{label}</span>
      <svg viewBox="0 0 90 14" preserveAspectRatio="none">
        <line x1="2" y1="7" x2="80" y2="7" className="flowline" style={{ strokeWidth: 2 }} />
        <path d="M80 2.5 L88 7 L80 11.5 Z" className="flowhead" />
      </svg>
    </div>
  );
}

export default function Trail({ d, onAsk }: { d: CaseDetail; onAsk: (q: string) => void }) {
  const { t, L } = useT();
  const { openEvidence, toast } = useApp();
  const [tr, setTr] = useState<TrailT | null>(null);
  const open = (c: Cite) => openEvidence(d.case.id, c);

  useEffect(() => {
    api<TrailT>(`/cases/${d.case.id}/trail`).then(setTr).catch((x) => x instanceof ApiError && toast(x.msg, "err"));
  }, [d.case.id, toast]);

  const outs = useMemo(() => {
    const g = new Map<string, { label: Bi; kind: string; p: number; n: number }>();
    tr?.episodes.forEach((e) => e.onward.forEach((u) => {
      const k = `${u.kind}|${u.label.en}`;
      const cur = g.get(k) ?? { label: u.label, kind: u.kind, p: 0, n: 0 };
      cur.p += paise(u.raw);
      cur.n += 1;
      g.set(k, cur);
    }));
    return [...g.values()].sort((a, b) => (a.kind === "back" ? 1 : 0) - (b.kind === "back" ? 1 : 0) || b.p - a.p);
  }, [tr]);

  if (!tr) return <div className="page"><h1>{t("Money trail", "பணப் பாதை")}</h1><span className="spinner" /></div>;
  if (!tr.episodes.length)
    return (
      <div className="page">
        <h1>{t("Money trail", "பணப் பாதை")}</h1>
        <div className="callout info"><Landmark size={20} /><span>{t("No transfer between two imported statements could be matched by reference number.", "இறக்கிய இரு அறிக்கைகளுக்கு இடையே குறிப்பு எண் மூலம் பொருந்தும் பரிமாற்றம் இல்லை.")}</span></div>
      </div>
    );

  const src = acct(tr.src);
  const onwardMax = Math.max(...outs.map((o) => o.p), 1);
  const calls = tr.calls ?? [];
  const t0 = calls.length ? toDate(calls[0].ts) : 0;
  const t1 = calls.length ? toDate(calls[calls.length - 1].ts) : 1;
  const linked = tr.episodes.filter((e) => e.call).length;

  return (
    <div className="page">
      <div className="page-head">
        <h1>
          {t("Money trail", "பணப் பாதை")}
          <small>{t("Transfers matched by the same UPI/IMPS reference in both statements; calls joined through the complainant's registered mobile.",
                    "இரு அறிக்கைகளிலும் உள்ள ஒரே UPI/IMPS குறிப்பு எண் மூலம் பரிமாற்றங்கள் பொருத்தப்பட்டன; புகார்தாரரின் பதிவு கைபேசி மூலம் அழைப்புகள் இணைக்கப்பட்டன.")}</small>
        </h1>
        <button className="btn" onClick={() => onAsk(t("Where did the money go?", "பணம் எங்கே சென்றது?"))}>{t("Full answer with figures", "எண்ணிக்கைகளுடன் முழுப் பதில்")} <ArrowRight size={18} /></button>
      </div>

      <div className="flowsum">
        <div className="fnode src">
          <span className="eyebrow">{t("Complainant's account", "புகார்தாரர் கணக்கு")}</span>
          <span className="who">{src.holder}</span>
          <span className="acc">{src.bank} · {src.acc}</span>
          {tr.src_mobile && <span className="acc"><PhoneCall size={13} style={{ verticalAlign: -2 }} /> {tr.src_mobile}</span>}
        </div>
        <Pipe amount={tr.total ?? ""} cap={t(`${tr.episodes.length} transfers`, `${tr.episodes.length} பரிமாற்றங்கள்`)} />
        <div className="fnode mule">
          <span className="eyebrow">{t("Received by", "பெற்ற கணக்கு")}</span>
          {(tr.dst ?? []).map((x) => {
            const a = acct(x);
            return (
              <span key={a.acc}>
                <span className="who" style={{ display: "block" }}>{a.holder}</span>
                <span className="acc">{a.bank} · {a.acc}</span>
              </span>
            );
          })}
        </div>
        <Pipe amount={tr.onward_total ?? ""} cap={t("moved on within 2 hours", "2 மணி நேரத்துக்குள் வெளியேறியது")} />
        <div className="outs">
          {outs.map((o) => (
            <div key={o.kind + o.label.en} className={`outrow ${o.kind}`}>
              <span style={{ fontSize: 15, fontWeight: 560, lineHeight: 1.25 }}>
                {o.kind === "cash" ? <Banknote size={15} className="amber" style={{ verticalAlign: -2, marginRight: 6 }} /> : o.kind === "back" ? <CornerUpLeft size={15} className="mint" style={{ verticalAlign: -2, marginRight: 6 }} /> : null}
                {L(o.label)}
                <span className="faint" style={{ fontSize: 13, marginLeft: 6 }}>×{o.n}</span>
              </span>
              <span className="num" style={{ fontWeight: 700, color: o.kind === "back" ? "var(--mint)" : o.kind === "cash" ? "var(--amber)" : "var(--coral)" }}>{inrPaise(o.p)}</span>
              <span className="bar"><i style={{ width: `${(o.p / onwardMax) * 100}%` }} /></span>
            </div>
          ))}
        </div>
      </div>

      <section className="panel">
        <div className="panel-head">
          <h3 className="grow">{t("Payment by payment", "ஒவ்வொரு பணப் பரிமாற்றமாக")}</h3>
          <span className="muted" style={{ fontSize: 14 }}>{t("Tap any box to open the original row.", "மூல வரியைத் திறக்க எந்தப் பெட்டியையும் தொடுங்கள்.")}</span>
        </div>
        <div className="lanes">
          <span className="lh">{t("Call to complainant", "புகார்தாரருக்கு அழைப்பு")}</span><span className="lh" />
          <span className="lh">{t("Paid from complainant", "புகார்தாரர் செலுத்தியது")}</span><span className="lh" />
          <span className="lh">{t("Credited", "வரவு")}</span><span className="lh" />
          <span className="lh">{t("Moved onward", "அடுத்து அனுப்பியது")}</span>
          {tr.episodes.map((e, i) => (
            <Episode key={i} e={e} open={open} />
          ))}
        </div>
      </section>

      {calls.length > 0 && (
        <section className="panel">
          <div className="panel-head">
            <h3 className="grow">{t(`Every call with the complainant's mobile ${tr.src_mobile}`, `புகார்தாரரின் கைபேசி ${tr.src_mobile} உடன் நடந்த அனைத்து அழைப்புகள்`)}</h3>
            <span className="badge low">{calls.length} {t("calls", "அழைப்புகள்")} · {linked} {t("before a payment", "பணத்துக்கு முன்")}</span>
          </div>
          <div className="callstrip">
            <div className="axis" />
            {calls.map((c) => {
              const x = t1 > t0 ? ((toDate(c.ts) - t0) / (t1 - t0)) * 100 : 50;
              return (
                <button key={c.cite.id} className={`tick ${c.linked ? "linked" : ""}`} style={{ left: `${x}%` }}
                  title={`${c.ts} · ${L(c.what)}`} onClick={() => open(c.cite)} aria-label={`${c.ts} ${L(c.what)}`}>
                  <PhoneCall size={12} />
                </button>
              );
            })}
            <span className="day" style={{ left: "0%", transform: "none" }}>{calls[0].ts}</span>
            <span className="day" style={{ right: "0%", left: "auto", transform: "none" }}>{calls[calls.length - 1].ts}</span>
          </div>
          <p className="muted" style={{ fontSize: 14, marginTop: 6 }}>{t("Filled = a payment left the complainant's account within 30 minutes after the call ended.", "நிரப்பியவை = அழைப்பு முடிந்த 30 நிமிடங்களுக்குள் புகார்தாரர் கணக்கிலிருந்து பணம் சென்றது.")}</p>
        </section>
      )}

      <div className="callout warn">
        <ShieldAlert size={20} />
        <span>{t("A matched transfer shows where money went, not who is responsible. Account holders named here may themselves be victims.",
                 "பொருந்திய பரிமாற்றம் பணம் எங்கே சென்றது என்பதைக் காட்டும்; பொறுப்பு யாருடையது என்பதை அல்ல. இங்கு பெயரிடப்பட்ட கணக்கு உரிமையாளர்களும் பாதிக்கப்பட்டவர்களாக இருக்கலாம்.")}</span>
      </div>
    </div>
  );
}

function Episode({ e, open }: { e: TrailT["episodes"][number]; open: (c: Cite) => void }) {
  const { t, L } = useT();
  const gap = e.call ? Number(e.call.gap_min) : null;
  return (
    <>
      {e.call ? (
        <button className="lnode call" onClick={() => open(e.call!.cite)}>
          <span className="t">{e.call.ts}</span>
          <span className="v m">{e.call.from}</span>
          <span className="t">{t("call", "அழைப்பு")} · {L(e.call.dur)}</span>
        </button>
      ) : (
        <div className="lnode empty">{t("no call in the 30 minutes before", "முந்தைய 30 நிமிடத்தில் அழைப்பு இல்லை")}</div>
      )}
      <Conn label={gap !== null ? t(`${e.call!.gap_min} min later`, `${e.call!.gap_min} நிமி பின்`) : ""} hot={gap !== null && gap <= 15} />
      <button className="lnode pay" onClick={() => open(e.pay.cite)}>
        <span className="t">{e.pay.ts}</span>
        <span className="v m">{e.pay.amount}</span>
        <span className="t">{e.pay.mode} · {e.pay.ref}</span>
      </button>
      <Conn label={`${e.credit.delay_s} s`} />
      <button className="lnode credit" onClick={() => open(e.credit.cite)}>
        <span className="t">{e.credit.ts}</span>
        <span className="v">{t("credited", "வரவு")}</span>
        <span className="t">{t("row", "வரி")} {e.credit.cite.row}</span>
      </button>
      <Conn label={e.onward.length ? t(`${e.onward[0].after_min} min`, `${e.onward[0].after_min} நிமி`) : ""} hot={!!e.onward.length && Number(e.onward[0].after_min) <= 30} />
      <div className="onlist">
        {e.onward.length ? e.onward.map((u) => (
          <button key={u.cite.id} className={`lnode out ${u.kind}`} onClick={() => open(u.cite)}>
            <span className="v m">{u.amount} <span className="t" style={{ fontWeight: 400 }}>· {u.ts.slice(11)}</span></span>
            <span className="t" style={{ fontFamily: "var(--sans)", fontSize: 13.5 }}>{L(u.label)}</span>
          </button>
        )) : <div className="lnode empty">{t("no onward debit of ₹5,000+ within 2 h", "2 மணி நேரத்தில் ₹5,000+ பற்று இல்லை")}</div>}
      </div>
    </>
  );
}
