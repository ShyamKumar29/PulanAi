import { useEffect, useState } from "react";
import { ArrowRight, BadgeCheck, RefreshCw, ShieldAlert } from "lucide-react";
import { api, ApiError, ig, type Card, type CaseDetail } from "../api";
import { useApp, useT } from "../ctx";
import { CountUp } from "../ui";

const SEV: Record<string, [string, string]> = {
  high: ["High", "அதிகம்"], medium: ["Medium", "நடுத்தரம்"], low: ["Low", "குறைவு"], none: ["Nothing found", "எதுவும் இல்லை"],
};

export default function Board({ d, onAsk }: { d: CaseDetail; onAsk: (q: string) => void }) {
  const { t, L } = useT();
  const { toast, refreshStatus } = useApp();
  const [data, setData] = useState<{ cards: Card[]; ms: number } | null>(null);
  const [n, setN] = useState(0);

  useEffect(() => {
    setData(null);
    api<{ cards: Card[]; ms: number }>(`/cases/${d.case.id}/indicators`)
      .then(setData)
      .catch((x) => x instanceof ApiError && toast(x.msg, "err"))
      .finally(refreshStatus);
  }, [d.case.id, n, toast, refreshStatus]);

  const flagged = data?.cards.filter((c) => c.severity !== "none").length ?? 0;
  const figures = data?.cards.reduce((s, c) => s + Number(c.verified.split("/")[1] || 0), 0) ?? 0;

  return (
    <div className="page">
      <div className="page-head">
        <h1>
          {t("Indicator board", "சுட்டிக்காட்டி பலகை")}
          <small>
            {data
              ? t(`${data.cards.length} standard checks over ${ig(d.stats.cdr)} call records and ${ig(d.stats.txn)} transactions · ${flagged} flagged · ${figures} figures recounted · ${data.ms} ms`,
                  `${ig(d.stats.cdr)} அழைப்புப் பதிவுகள், ${ig(d.stats.txn)} பரிவர்த்தனைகள் மீது ${data.cards.length} நிலையான சோதனைகள் · ${flagged} குறிக்கப்பட்டன · ${figures} எண்ணிக்கைகள் மீண்டும் எண்ணப்பட்டன · ${data.ms} ms`)
              : t("Running the standard checks…", "நிலையான சோதனைகள் நடக்கின்றன…")}
          </small>
        </h1>
        <button className="btn" onClick={() => setN(n + 1)} disabled={!data}><RefreshCw size={18} /> {t("Run again", "மீண்டும் இயக்கு")}</button>
      </div>

      <div className="board">
        {(data?.cards ?? Array.from({ length: 8 }, () => null)).map((c, i) =>
          c ? (
            <button key={c.intent} className={`ind ${c.severity}`} style={{ animationDelay: `${i * 55}ms` }} onClick={() => onAsk(L(c.question))}>
              <span className={`badge ${c.severity}`} style={{ alignSelf: "flex-start" }}>{t(...SEV[c.severity])}</span>
              <span className="big"><CountUp value={c.count} ms={900 + i * 60} /></span>
              <span className="hl">{L(c.headline)}</span>
              <span className="q">{L(c.question)}</span>
              <span className="foot">
                <span className="row" style={{ gap: 6 }}><BadgeCheck size={15} /> {c.verified} {t("verified", "சரி")}</span>
                <span className="go">{t("Open", "திற")} <ArrowRight size={14} /></span>
              </span>
            </button>
          ) : (
            <div key={i} className="ind" style={{ opacity: 0.45, cursor: "default" }}>
              <span className="badge plain" style={{ alignSelf: "flex-start", width: 70 }} />
              <span className="big" style={{ color: "var(--line-2)" }}>··</span>
              <span className="spinner" style={{ color: "var(--faint)" }} />
            </div>
          ),
        )}
      </div>

      <div className="callout warn">
        <ShieldAlert size={20} />
        <span>{t("Indicators, not conclusions of guilt. Each card opens a full answer with the source rows; open them before acting.",
                 "இவை சுட்டிக்காட்டல்கள் மட்டுமே; குற்ற முடிவு அல்ல. ஒவ்வொரு அட்டையும் மூல வரிகளுடன் முழுப் பதிலைத் திறக்கும்; நடவடிக்கைக்கு முன் அவற்றைப் பாருங்கள்.")}</span>
      </div>
    </div>
  );
}
