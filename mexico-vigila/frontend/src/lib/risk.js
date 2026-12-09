// Paleta del mapa: deliberadamente SIN verde para "bajo" (el verde sugiere "seguro", y ningún
// territorio se presenta como seguro). Escala secuencial gris-azulado → ámbar → rojo; "insuficiente" en gris.
export const RISK_STYLE = {
  bajo: { fill: '#5b7a8c', label: 'Riesgo estadístico bajo' },
  moderado: { fill: '#c9922e', label: 'Riesgo estadístico moderado' },
  elevado: { fill: '#c2463d', label: 'Riesgo estadístico elevado' },
  insuficiente: { fill: '#3a3f3e', label: 'Información insuficiente', dash: '4 3' },
};

export const RISK_ORDER = ['elevado', 'moderado', 'bajo', 'insuficiente'];

export function riskStyle(level) {
  const s = RISK_STYLE[level] || RISK_STYLE.insuficiente;
  return { fillColor: s.fill, fillOpacity: level === 'insuficiente' ? 0.35 : 0.72, color: '#0b0e0d', weight: 1, dashArray: s.dash || null, className: 'mv-state' };
}

export const TREND_LABEL = { al_alza: 'al alza', a_la_baja: 'a la baja', estable: 'sin tendencia clara', sin_datos: 'sin datos suficientes' };
