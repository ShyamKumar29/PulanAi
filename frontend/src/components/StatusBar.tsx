import { useApp, useT } from "../ctx";

/** Always-visible facts about where the data lives. Read once per action, never polled (polling would defeat the idle lock). */
export default function StatusBar() {
  const { status } = useApp();
  const { t } = useT();
  if (!status) return <footer className="statusbar" />;
  const head = status.audit.head;
  return (
    <footer className="statusbar">
      <span className="live"><i />{t("Offline", "இணையமில்லை")}</span>
      <span className="sep" />
      <span>PostgreSQL {status.postgres} · {t("local", "உள்ளூர்")}</span>
      <span className="sep" />
      <span>{status.bind} {t("only", "மட்டும்")}</span>
      <span className="sep" />
      <span>{t("Planner", "திட்டமிடல்")}: {status.planner === "rules" ? t("rules (no model)", "விதிகள் (மாதிரி இல்லை)") : status.planner}</span>
      <span className="sep" />
      <span>{t("Audit chain", "தணிக்கைச் சங்கிலி")}: #{status.audit.entries}{head ? ` · ${head.slice(0, 8)}…${head.slice(-6)}` : ""}</span>
      <span className="grow" />
      <span className="faint">{t("Synthetic demo data", "செயற்கை டெமோ தரவு")}</span>
    </footer>
  );
}
