import { useEffect, useRef, useState } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { riskStyle } from '../lib/risk';

let geoCache = null;
export async function loadStates() {
  if (!geoCache) {
    geoCache = fetch('./data/mexico_estados.geojson').then((r) => {
      if (!r.ok) throw new Error('No se pudo cargar la geometría de los estados');
      return r.json();
    });
  }
  return geoCache;
}

/**
 * Mapa coroplético de las 32 entidades (Leaflet + OpenStreetMap).
 * No muestra ubicaciones de personas, víctimas ni denunciantes: solo polígonos estatales
 * y, opcionalmente, alertas oficiales ancladas al centro del estado.
 */
export default function MexicoMap({ risk, selected, onSelect, alerts = [], small = false, label = 'Mapa de México' }) {
  const el = useRef(null);
  const map = useRef(null);
  const layer = useRef(null);
  const alertLayer = useRef(null);
  const [geo, setGeo] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    loadStates().then(setGeo).catch(setError);
  }, []);

  useEffect(() => {
    if (!el.current || map.current) return undefined;
    const m = L.map(el.current, { zoomControl: !small, attributionControl: true, minZoom: 4, maxZoom: 9, scrollWheelZoom: !small });
    m.setView([23.6, -102.5], small ? 4 : 5);
    L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; colaboradores de <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(m);
    map.current = m;
    return () => {
      m.remove();
      map.current = null;
    };
  }, [small]);

  useEffect(() => {
    const m = map.current;
    if (!m || !geo) return;
    if (layer.current) layer.current.remove();
    layer.current = L.geoJSON(geo, {
      style: (f) => {
        const level = risk?.states?.[f.properties.cve_ent]?.level || 'insuficiente';
        const s = riskStyle(level);
        return f.properties.cve_ent === selected ? { ...s, weight: 3, color: '#34d399' } : s;
      },
      onEachFeature: (f, lyr) => {
        const st = risk?.states?.[f.properties.cve_ent];
        // Tooltip con texto plano (Leaflet lo inserta como texto vía elemento, no HTML externo).
        const tip = document.createElement('div');
        const b = document.createElement('strong');
        b.textContent = f.properties.nombre;
        tip.appendChild(b);
        tip.appendChild(document.createElement('br'));
        tip.appendChild(document.createTextNode(st?.label || 'Información insuficiente'));
        lyr.bindTooltip(tip, { sticky: true });
        lyr.on('click', () => onSelect?.(f.properties.cve_ent));
      },
    }).addTo(m);
  }, [geo, risk, selected, onSelect]);

  useEffect(() => {
    const m = map.current;
    if (!m || !geo) return;
    if (alertLayer.current) alertLayer.current.remove();
    alertLayer.current = L.layerGroup();
    for (const a of alerts) {
      const f = geo.features.find((x) => x.properties.cve_ent === a.state_code);
      if (!f) continue;
      const center = L.geoJSON(f).getBounds().getCenter();
      const marker = L.circleMarker(center, { radius: 8, color: '#fbbf24', weight: 2, fillColor: '#fbbf24', fillOpacity: 0.5 });
      const tip = document.createElement('div');
      tip.textContent = `${a.title} — ${a.issuer}`;
      marker.bindTooltip(tip);
      alertLayer.current.addLayer(marker);
    }
    alertLayer.current.addTo(m);
  }, [geo, alerts]);

  useEffect(() => {
    const m = map.current;
    if (!m || !geo || !selected || small) return;
    const f = geo.features.find((x) => x.properties.cve_ent === selected);
    if (f) m.fitBounds(L.geoJSON(f).getBounds(), { maxZoom: 7, padding: [20, 20] });
  }, [geo, selected, small]);

  return (
    <>
      {error && <div className="notice danger">{error.message}</div>}
      <div ref={el} className={`map ${small ? 'small' : ''}`} role="region" aria-label={label} data-testid="mexico-map" />
    </>
  );
}
