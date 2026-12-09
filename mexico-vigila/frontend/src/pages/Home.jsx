import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import MexicoMap from '../components/MexicoMap';
import RiskLegend from '../components/RiskLegend';
import SourceNote from '../components/SourceNote';
import Sparkline from '../components/Sparkline';
import { Empty, ErrorState, Loading } from '../components/States';
import { fmtDate, fmtNumber, fmtPct, fmtPeriod } from '../lib/format';
import { useMeta } from '../lib/meta';
import { useApi } from '../lib/useApi';

function datasetSource(meta) {
  const d = meta?.dataset;
  if (!d) return { source: '—' };
  const s = d.sources?.[0];
  return { source: s?.name || 'Sin datos cargados', url: s?.url || undefined, updated: d.updated_at, demo: d.is_demo };
}

function Indicators({ summary, meta }) {
  if (summary.loading) return <Loading />;
  if (summary.error) return <ErrorState error={summary.error} onRetry={summary.reload} />;
  const s = summary.data;
  if (!s?.available) return <Empty>No hay estadísticas cargadas todavía.</Empty>;
  return (
    <>
      <div className="grid grid-4">
        {Object.entries(s.indicators).map(([key, ind]) => (
          <div className="card kpi" key={key}>
            <div className="label">{ind.label}</div>
            <div className="value">{fmtNumber(ind.total)}</div>
            <div className="hint">
              Últimos {s.period.months} meses al {fmtPeriod(s.period.end)} ·{' '}
              <span className={ind.change_pct > 0 ? 'delta-up' : 'delta-down'}>{fmtPct(ind.change_pct)}</span> vs. periodo anterior
            </div>
            <Sparkline values={ind.series.map((p) => p.count)} label={`Tendencia mensual de ${ind.label}`} />
          </div>
        ))}
      </div>
      <SourceNote {...datasetSource(meta)}>Registros oficiales; no incluyen delitos no denunciados (cifra negra).</SourceNote>
    </>
  );
}

export default function Home() {
  const meta = useMeta();
  const navigate = useNavigate();
  const summary = useApi('/api/stats/summary');
  const risk = useApi('/api/stats/risk?indicators=homicidios');
  const alerts = useApi('/api/alerts');
  const verifications = useApi('/api/verifications');
  const documents = useApi('/api/documents');
  const directory = useApi('/api/directory');
  const aggregate = useApi('/api/reports/aggregate');
  const [selected, setSelected] = useState(null);
  const ds = datasetSource(meta.data);

  return (
    <div className="stack">
      <section className="hero">
        <p className="lema">Prevenir antes que lamentar. Información para proteger vidas.</p>
        <h1>Información confiable para prevenir la violencia y proteger a las personas</h1>
        <p className="lead">
          Consulte estadísticas oficiales, contactos de protección y verificaciones con fuentes. Comunique señales de
          peligro de forma segura y anónima: no necesita pruebas para expresar una preocupación.
        </p>
        <div className="btn-row">
          <Link className="btn primary" to="/reportar">
            Comunicar una señal de peligro
          </Link>
          <Link className="btn" to="/directorio">
            ¿A quién acudir?
          </Link>
          <Link className="btn" to="/mapa">
            Ver mapa nacional
          </Link>
        </div>
      </section>

      <section aria-labelledby="h-indicadores">
        <div className="card-head">
          <h2 id="h-indicadores">Indicadores nacionales</h2>
          {meta.data?.dataset?.latest_period && <span className="badge">Último periodo: {fmtPeriod(meta.data.dataset.latest_period)}</span>}
        </div>
        <Indicators summary={summary} meta={meta.data} />
      </section>

      <div className="grid grid-2">
        <section className="card" aria-labelledby="h-mapa">
          <div className="card-head">
            <h2 id="h-mapa">Mapa de riesgo estadístico</h2>
            <Link to="/mapa">Abrir mapa completo</Link>
          </div>
          <p className="hint">Homicidios dolosos, últimos 12 meses, comparados con la tasa nacional. Ningún territorio se presenta como seguro.</p>
          <MexicoMap
            small
            risk={risk.data}
            selected={selected}
            onSelect={(code) => {
              setSelected(code);
              navigate(`/mapa?estado=${code}`);
            }}
            label="Mapa de riesgo estadístico por estado"
          />
          <div style={{ marginTop: '0.75rem' }}>
            <RiskLegend levels={meta.data?.risk_levels} compact />
          </div>
          <SourceNote {...ds} />
        </section>

        <section className="card" aria-labelledby="h-alertas">
          <div className="card-head">
            <h2 id="h-alertas">Alertas oficiales</h2>
          </div>
          {alerts.loading && <Loading />}
          {alerts.error && <ErrorState error={alerts.error} onRetry={alerts.reload} />}
          {alerts.data && alerts.data.items.length === 0 && (
            <Empty>No hay alertas cargadas. Solo se publican alertas emitidas por canales oficiales, con enlace a la fuente.</Empty>
          )}
          <ul className="list">
            {alerts.data?.items.slice(0, 5).map((a) => (
              <li key={a.id}>
                <div className="row">
                  {a.is_demo && <span className="badge demo">Ficticia</span>}
                  <span className="badge">{meta.data?.alert_kinds?.[a.kind] || a.kind}</span>
                </div>
                <strong>{a.title}</strong>
                {a.summary && <p className="muted">{a.summary}</p>}
                <SourceNote source={a.issuer} url={a.url} updated={a.issued_on} />
              </li>
            ))}
          </ul>
        </section>
      </div>

      <div className="grid grid-3">
        <section className="card" aria-labelledby="h-reportes">
          <h2 id="h-reportes">Reportes ciudadanos</h2>
          <p>
            Registre de forma anónima una amenaza, una desaparición o cualquier señal de riesgo. Recibirá un código para
            consultar el estado de su registro.
          </p>
          {aggregate.data && (
            <p className="hint">
              Registros recibidos: <strong>{aggregate.data.total === null ? `menos de ${aggregate.data.k_anonymity}` : fmtNumber(aggregate.data.total)}</strong>
              . {aggregate.data.note}
            </p>
          )}
          <div className="btn-row">
            <Link className="btn primary" to="/reportar">
              Reportar
            </Link>
            <Link className="btn" to="/seguimiento">
              Consultar con mi código
            </Link>
          </div>
        </section>

        <section className="card" aria-labelledby="h-verif">
          <div className="card-head">
            <h2 id="h-verif">Verificaciones recientes</h2>
            <Link to="/verificador">Ver todas</Link>
          </div>
          {verifications.loading && <Loading />}
          {verifications.error && <ErrorState error={verifications.error} />}
          {verifications.data?.items.length === 0 && <Empty>Aún no hay verificaciones publicadas.</Empty>}
          <ul className="list">
            {verifications.data?.items.slice(0, 3).map((v) => (
              <li key={v.id}>
                <div className="row">
                  {v.is_demo && <span className="badge demo">Ejemplo ficticio</span>}
                  <span className="badge emerald">{v.rating_label}</span>
                </div>
                <Link to={`/verificador/${v.slug}`}>«{v.claim}»</Link>
                <div className="hint">
                  {v.speaker} · {fmtDate(v.claim_date)}
                </div>
              </li>
            ))}
          </ul>
        </section>

        <section className="card" aria-labelledby="h-docs">
          <div className="card-head">
            <h2 id="h-docs">Documentos oficiales</h2>
            <Link to="/documentos">Ver todos</Link>
          </div>
          {documents.loading && <Loading />}
          {documents.data?.items.length === 0 && <Empty>No hay documentos importados.</Empty>}
          <ul className="list">
            {documents.data?.items.slice(0, 4).map((d) => (
              <li key={d.id}>
                <Link to={`/documentos/${d.id}`}>{d.title}</Link>
                <div className="hint">
                  {d.publisher} · {d.source_type_label.split(' (')[0]} · {fmtDate(d.published_on)}
                </div>
              </li>
            ))}
          </ul>
        </section>
      </div>

      <section className="card" aria-labelledby="h-actualizaciones">
        <h2 id="h-actualizaciones">Últimas actualizaciones</h2>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Tabla (desplazable)">
          <table>
            <thead>
              <tr>
                <th>Conjunto</th>
                <th>Fuente</th>
                <th>Actualización</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Estadísticas de incidencia</td>
                <td>{ds.source}{ds.demo ? ' (ficticio)' : ''}</td>
                <td>{fmtDate(ds.updated)}</td>
              </tr>
              <tr>
                <td>Directorio de protección</td>
                <td>Revisión del equipo contra sitios oficiales</td>
                <td>{fmtDate(directory.data?.updated_at)}</td>
              </tr>
              <tr>
                <td>Alertas oficiales</td>
                <td>Emisores oficiales (enlace en cada alerta)</td>
                <td>{fmtDate(alerts.data?.items?.[0]?.issued_on)}</td>
              </tr>
              <tr>
                <td>Verificaciones</td>
                <td>Equipo editorial, con fuentes citadas</td>
                <td>{fmtDate(verifications.data?.items?.[0]?.published_at)}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
