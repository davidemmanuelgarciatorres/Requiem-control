/** Serie mínima en SVG con descripción accesible. */
export default function Sparkline({ values, label }) {
  const nums = values.filter((v) => v !== null && v !== undefined);
  if (nums.length < 2) return <p className="muted">Serie insuficiente</p>;
  const w = 240;
  const h = 48;
  const min = Math.min(...nums);
  const max = Math.max(...nums);
  const span = max - min || 1;
  const pts = values
    .map((v, i) => (v === null || v === undefined ? null : `${(i / (values.length - 1)) * w},${h - 4 - ((v - min) / span) * (h - 8)}`))
    .filter(Boolean)
    .join(' ');
  return (
    <svg className="sparkline" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" role="img" aria-label={label}>
      <polyline points={pts} fill="none" stroke="#34d399" strokeWidth="2" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
