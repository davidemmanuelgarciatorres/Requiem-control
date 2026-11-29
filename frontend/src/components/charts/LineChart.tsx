import { useId } from 'react';

export type LineSeries = { name: string; values: number[]; color: string; dashed?: boolean };

type Props = {
  series: LineSeries[];
  labels: string[];
  ariaLabel: string;
  formatValue: (v: number) => string;
  height?: number;
};

const PAD = { top: 14, right: 12, bottom: 26, left: 64 };
const W = 640;

/** Varias series en SVG puro, con leyenda y una tabla accesible equivalente. */
export function LineChart({ series, labels, ariaLabel, formatValue, height = 240 }: Props) {
  const id = useId();
  const all = series.flatMap((s) => s.values);
  const min = Math.min(0, ...all);
  const max = Math.max(1, ...all);
  const span = max - min || 1;
  const innerW = W - PAD.left - PAD.right;
  const innerH = height - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (labels.length <= 1 ? innerW / 2 : (i / (labels.length - 1)) * innerW);
  const y = (v: number) => PAD.top + innerH - ((v - min) / span) * innerH;
  const ticks = [min, min + span / 2, max];
  return (
    <figure className="rc-linechart" aria-labelledby={`${id}-cap`}>
      <figcaption id={`${id}-cap`} className="sr-only">{ariaLabel}</figcaption>
      <svg viewBox={`0 0 ${W} ${height}`} role="img" aria-label={ariaLabel} preserveAspectRatio="none">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} className="rc-linechart__grid" />
            <text x={PAD.left - 6} y={y(t) + 4} textAnchor="end" className="rc-linechart__axis">{formatValue(t)}</text>
          </g>
        ))}
        {min < 0 && <line x1={PAD.left} x2={W - PAD.right} y1={y(0)} y2={y(0)} className="rc-linechart__zero" />}
        {series.map((s) => (
          <polyline key={s.name} fill="none" stroke={s.color} strokeWidth={2} strokeDasharray={s.dashed ? '5 4' : undefined}
            points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(' ')} />
        ))}
        {labels.map((l, i) => (i === 0 || i === labels.length - 1 || i % Math.ceil(labels.length / 6) === 0) && (
          <text key={l} x={x(i)} y={height - 6} textAnchor="middle" className="rc-linechart__axis">{l}</text>
        ))}
      </svg>
      <ul className="rc-linechart__legend">
        {series.map((s) => (
          <li key={s.name}><span className="rc-linechart__swatch" style={{ background: s.color, opacity: s.dashed ? 0.6 : 1 }} />{s.name}</li>
        ))}
      </ul>
      <table className="sr-only">
        <thead><tr><th scope="col">#</th>{series.map((s) => <th key={s.name} scope="col">{s.name}</th>)}</tr></thead>
        <tbody>{labels.map((l, i) => <tr key={l}><th scope="row">{l}</th>{series.map((s) => <td key={s.name}>{formatValue(s.values[i] ?? 0)}</td>)}</tr>)}</tbody>
      </table>
    </figure>
  );
}
