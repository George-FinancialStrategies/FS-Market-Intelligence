import { deriveBadges, type Badge, type BadgeInput } from "../lib/badges";

export function BadgeChip({ badge }: { badge: Badge }) {
  return (
    <span className={`badge ${badge.tone}`} title={badge.title} data-testid={`badge-${badge.id}`}>
      {badge.label}
    </span>
  );
}

/** Data-quality and "last updated" badges. Shown on every chart and table. */
export function QualityBadges(props: BadgeInput) {
  const badges = deriveBadges(props);
  return (
    <div className="badges" role="status" aria-label="Data quality">
      {badges.map((b) => <BadgeChip key={b.id} badge={b} />)}
    </div>
  );
}
