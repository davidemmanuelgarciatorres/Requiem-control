import { useId, useState, type KeyboardEvent } from 'react';

type Props = {
  /** Nombra la única serie (no hace falta leyenda). */
  title: string;
  /** Etiqueta de cada día, ya formateada; misma longitud que `values`. */
  labels: string[];
  values: number[];
  formatValue: (v: number) => string;
  /** Encabezado de la columna de días en la tabla equivalente. */
  dayLabel: string;
  /** Indicación para teclado (p. ej. «Usa las flechas para recorrer los días»). */
  keyHint: string;
};

const W = 600;
const H = 120;

/**
 * Columnas por día: marcas delgadas que crecen desde una sola base, lectura al pasar el puntero
 * (o con las flechas del teclado) y una tabla equivalente para lectores de pantalla.
 */
export function DailyColumns({ title, labels, values, formatValue, dayLabel, keyHint }: Props) {
  const id = useId();
  const [active, setActive] = useState<number | null>(null);
  const n = values.length;
  const max = Math.max(1, ...values);
  const slot = W / Math.max(1, n);
  const barW = Math.min(24, Math.max(2, slot - 2)); // 2 px de aire entre columnas
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (n === 0) return;
    const cur = active ?? n - 1;
    const next = { ArrowRight: Math.min(n - 1, cur + 1), ArrowLeft: Math.max(0, cur - 1), Home: 0, End: n - 1 }[e.key];
    if (next === undefined) {
      if (e.key === 'Escape') setActive(null);
      return;
    }
    e.preventDefault();
    setActive(next);
  };
  const mid = Math.floor((n - 1) / 2);
  const left = active === null ? 0 : Math.min(90, Math.max(10, ((active + 0.5) / n) * 100));
  return (
    <figure className="rc-columns" aria-labelledby={`${id}-t`}>
      <figcaption id={`${id}-t`} className="rc-columns__title">{title}</figcaption>
      <div className="rc-columns__plot" tabIndex={0} role="group" aria-label={`${title}. ${keyHint}`} aria-describedby={`${id}-live`}
        onKeyDown={onKey} onBlur={() => setActive(null)} onPointerLeave={() => setActive(null)}>
        <span className="rc-columns__max rc-tabular" aria-hidden="true">{formatValue(max)}</span>
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
          <line className="rc-columns__grid" x1={0} x2={W} y1={0.5} y2={0.5} />
          {values.map((v, i) => {
            const h = (v / max) * (H - 1);
            if (h <= 0) return null;
            const x = i * slot + (slot - barW) / 2;
            const r = Math.min(3, h, barW / 2);
            const y = H - h;
            return (
              <path key={labels[i] ?? i} className={`rc-columns__bar${active === i ? ' is-active' : ''}`}
                d={`M${x},${H} V${y + r} Q${x},${y} ${x + r},${y} H${x + barW - r} Q${x + barW},${y} ${x + barW},${y + r} V${H} Z`} />
            );
          })}
          <line className="rc-columns__base" x1={0} x2={W} y1={H - 0.5} y2={H - 0.5} />
          {values.map((_, i) => (
            <rect key={`hit-${labels[i] ?? i}`} className="rc-columns__hit" x={i * slot} y={0} width={slot} height={H} onPointerEnter={() => setActive(i)} />
          ))}
        </svg>
        {active !== null && (
          <div className="rc-columns__tip" style={{ left: `${left}%` }} aria-hidden="true">
            <strong className="rc-tabular">{formatValue(values[active] ?? 0)}</strong>
            <span>{labels[active]}</span>
          </div>
        )}
        <span id={`${id}-live`} className="sr-only" aria-live="polite">
          {active !== null ? `${labels[active]}: ${formatValue(values[active] ?? 0)}` : ''}
        </span>
      </div>
      {n > 0 && (
        <div className="rc-columns__x" aria-hidden="true">
          <span>{labels[0]}</span>
          {n > 2 && <span>{labels[mid]}</span>}
          <span>{labels[n - 1]}</span>
        </div>
      )}
      <table className="sr-only">
        <caption>{title}</caption>
        <thead><tr><th scope="col">{dayLabel}</th><th scope="col">{title}</th></tr></thead>
        <tbody>{labels.map((l, i) => <tr key={l}><th scope="row">{l}</th><td>{formatValue(values[i] ?? 0)}</td></tr>)}</tbody>
      </table>
    </figure>
  );
}
