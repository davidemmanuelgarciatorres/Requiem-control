import { RISK_ORDER, RISK_STYLE } from '../lib/risk';

export default function RiskLegend({ levels, compact = false }) {
  return (
    <div className="legend" aria-label="Leyenda del mapa">
      {RISK_ORDER.map((key) => (
        <div className="legend-item" key={key}>
          <span className={`swatch ${key === 'insuficiente' ? 'dashed' : ''}`} style={{ background: RISK_STYLE[key].fill }} aria-hidden="true" />
          <div>
            <strong>{levels?.[key]?.label || RISK_STYLE[key].label}</strong>
            {!compact && levels?.[key]?.meaning && <div className="hint">{levels[key].meaning}</div>}
          </div>
        </div>
      ))}
    </div>
  );
}
