import { useState } from "react";
import { Brain, NotebookPen, Plus } from "lucide-react";
import { api, ApiError, type CaseDetail } from "../api";
import { useApp, useT } from "../ctx";

export default function MemoryStep({ d, reload }: { d: CaseDetail; reload: () => Promise<CaseDetail> }) {
  const { t } = useT();
  const { toast, refreshStatus } = useApp();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!note.trim()) return;
    setBusy(true);
    try {
      await api(`/cases/${d.case.id}/memory`, { note: note.trim() });
      setNote("");
      await reload();
      refreshStatus();
    } catch (x) {
      if (x instanceof ApiError) toast(x.msg, "err");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="page">
      <div className="page-head">
        <h1>
          {t("Case memory", "வழக்கு நினைவகம்")}
          <small>{t("What PulanAI keeps about this case only, each item with where it came from. Other cases cannot see it.",
                    "இந்த வழக்கைப் பற்றி மட்டும் PulanAI வைத்திருப்பவை; ஒவ்வொன்றும் அதன் மூலத்துடன். பிற வழக்குகள் இதைப் பார்க்க முடியாது.")}</small>
        </h1>
      </div>
      <div className="tbl-wrap">
        <table className="tbl">
          <thead><tr><th>{t("Item", "உருப்படி")}</th><th>{t("Value", "மதிப்பு")}</th><th>{t("Source", "மூலம்")}</th><th>{t("Updated", "புதுப்பிப்பு")}</th></tr></thead>
          <tbody>
            {d.memory.map((m) => (
              <tr key={m.key}>
                <td style={{ fontWeight: 560 }}>{m.key.startsWith("IO note") ? <NotebookPen size={15} className="amber" style={{ verticalAlign: -2, marginRight: 6 }} /> : <Brain size={15} className="cyan" style={{ verticalAlign: -2, marginRight: 6 }} />}{m.key}</td>
                <td className="m" style={{ whiteSpace: "normal" }}>{m.value}</td>
                <td className="muted" style={{ fontSize: 14 }}>{m.source}</td>
                <td className="m faint">{m.updated}</td>
              </tr>
            ))}
            {d.memory.length === 0 && <tr><td colSpan={4} className="muted">{t("Nothing yet.", "இன்னும் எதுவும் இல்லை.")}</td></tr>}
          </tbody>
        </table>
      </div>
      <form className="row" onSubmit={add}>
        <input className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500}
          placeholder={t("Add a note for this case — e.g. bank notice sent on 06-12-2026", "இந்த வழக்குக்குக் குறிப்பு சேர் — எ.கா. 06-12-2026 அன்று வங்கி அறிவிப்பு அனுப்பப்பட்டது")} />
        <button className="btn primary lg" disabled={busy || !note.trim()}><Plus size={20} /> {t("Add note", "குறிப்பு சேர்")}</button>
      </form>
      <p className="faint" style={{ fontSize: 14 }}>{t("Follow-up questions also use this memory: ask about a number, then just ask “at night?”.", "தொடர் கேள்விகளும் இந்த நினைவகத்தைப் பயன்படுத்தும்: ஒரு எண்ணைப் பற்றிக் கேட்டபின் “இரவு நேரத்தில்?” என்று மட்டும் கேளுங்கள்.")}</p>
    </div>
  );
}
