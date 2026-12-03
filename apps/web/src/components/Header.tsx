import { api } from "../api/client";
import { licenceBadge } from "../lib/badges";
import { useAsync } from "../lib/useAsync";
import { useUi } from "../state/workspace";
import { AlertsBell } from "../features/alerts/AlertsBell";
import { BadgeChip } from "./QualityBadges";

export function Header() {
  const { setPaletteOpen } = useUi();
  const health = useAsync(() => api.health(), []);
  const h = health.data;
  const lic = h ? licenceBadge(h.licence_class) : null;
  return (
    <>
      <header className="topbar">
        <div className="brand">
          <h1>FS Market Intelligence</h1>
          <span className="sub">Financial Strategies · internal research workstation</span>
        </div>
        <button className="search-trigger" onClick={() => setPaletteOpen(true)} aria-label="Search investments">
          <span>Search investments…</span>
          <kbd>Ctrl</kbd>
          <kbd>K</kbd>
        </button>
        <div className="topbar-right">
          <AlertsBell />
          {health.error && <span className="badge bad">API unreachable</span>}
          {h && <span className="badge neutral" title="Active market-data provider">Provider: {h.provider}</span>}
          {lic && <BadgeChip badge={lic} />}
        </div>
      </header>
      {h?.is_fixture && (
        <div className="banner warn" role="alert">
          Fixture data: prices are generated samples for development, <strong>not market data</strong>. Do not use for advice.
        </div>
      )}
      {h && !h.is_fixture && h.licence_class !== "commercial" && (
        <div className="banner warn" role="alert">
          Market-data licence class is <strong>{h.licence_class}</strong>: rights for business use are not confirmed.
        </div>
      )}
    </>
  );
}
