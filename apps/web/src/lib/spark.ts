/** SVG polyline points for a tiny sparkline. Gaps (null) break the line instead of being joined up. */
export function sparkSegments(values: readonly (number | null)[], width = 84, height = 22, pad = 2): string[] {
  const present = values.filter((v): v is number => v !== null);
  if (present.length < 2) return [];
  const lo = Math.min(...present);
  const hi = Math.max(...present);
  const span = hi - lo || 1;
  const n = values.length - 1;
  const segments: string[] = [];
  let current: string[] = [];
  values.forEach((v, i) => {
    if (v === null) {
      if (current.length > 1) segments.push(current.join(" "));
      current = [];
      return;
    }
    const x = pad + (i / n) * (width - 2 * pad);
    const y = height - pad - ((v - lo) / span) * (height - 2 * pad);
    current.push(`${x.toFixed(1)},${y.toFixed(1)}`);
  });
  if (current.length > 1) segments.push(current.join(" "));
  return segments;
}
