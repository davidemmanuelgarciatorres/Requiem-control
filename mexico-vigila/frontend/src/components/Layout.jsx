import { useEffect, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import { STATIC_MODE } from '../api/client';
import { useMeta } from '../lib/meta';

export const NAV = [
  { to: '/', label: 'Inicio', end: true },
  { to: '/reportar', label: 'Reportar' },
  { to: '/directorio', label: 'Directorio' },
  { to: '/mapa', label: 'Mapa' },
  { to: '/verificador', label: 'Verificador' },
  { to: '/documentos', label: 'Documentos' },
  { to: '/transparencia', label: 'Transparencia' },
  { to: '/metodologia', label: 'Metodología' },
];

export function BrandMark() {
  return (
    <svg className="brand-mark" viewBox="0 0 64 64" aria-hidden="true">
      <path d="M32 6 12 14v15c0 13.5 8.6 23.2 20 27 11.4-3.8 20-13.5 20-27V14z" fill="#0f241d" stroke="#10b981" strokeWidth="3.5" strokeLinejoin="round" />
      <path d="M20 31s4.8-7 12-7 12 7 12 7-4.8 7-12 7-12-7-12-7z" fill="none" stroke="#34d399" strokeWidth="2.5" />
      <circle cx="32" cy="31" r="3.6" fill="#34d399" />
    </svg>
  );
}

export default function Layout() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  const meta = useMeta();
  const isDemo = meta.data?.dataset?.is_demo;

  useEffect(() => {
    setOpen(false);
    window.scrollTo?.(0, 0);
  }, [location.pathname]);

  return (
    <>
      <a className="skip-link" href="#contenido">
        Saltar al contenido
      </a>
      <div className="emergency-bar" role="region" aria-label="Números de emergencia">
        <span>¿Alguien está en peligro ahora?</span>
        <a href="tel:911" aria-label="Llamar al 911, emergencias">Llama al 911</a>
        <span>Denuncia anónima:</span>
        <a href="tel:089" aria-label="Llamar al 089, denuncia anónima">089</a>
      </div>
      {isDemo && (
        <div className="demo-banner" role="note">
          <strong>Modo demostración:</strong> las estadísticas, alertas, verificaciones y documentos de ejemplo son{' '}
          <strong>FICTICIOS</strong> y no describen la realidad. No los use para tomar decisiones.
        </div>
      )}
      {STATIC_MODE && (
        <div className="demo-banner" role="note">
          Versión de consulta sin servidor: el registro de reportes y el panel del equipo no están disponibles aquí.
        </div>
      )}
      <header className="site-header">
        <div className="header-inner">
          <NavLink to="/" className="brand" aria-label="MÉXICO VIGILA, inicio">
            <BrandMark />
            <span>
              <span className="brand-name">MÉXICO VIGILA</span>
              <span className="brand-tag">Información para proteger vidas</span>
            </span>
          </NavLink>
          <button
            type="button"
            className="btn ghost menu-toggle"
            aria-expanded={open}
            aria-controls="navegacion"
            onClick={() => setOpen((o) => !o)}
          >
            {open ? 'Cerrar' : 'Menú'}
          </button>
          <nav id="navegacion" className={`nav ${open ? 'open' : ''}`} aria-label="Principal">
            {NAV.map((n) => (
              <NavLink key={n.to} to={n.to} end={n.end}>
                {n.label}
              </NavLink>
            ))}
          </nav>
        </div>
      </header>
      <main id="contenido" tabIndex={-1}>
        <Outlet />
      </main>
      <footer className="site-footer">
        <div className="inner">
          <div>
            <strong style={{ color: 'var(--text)' }}>MÉXICO VIGILA</strong>
            <p>Prevenir antes que lamentar. Plataforma ciudadana independiente, gratuita, sin fines de lucro y de código abierto (licencia MIT).</p>
          </div>
          <div>
            <p>
              No es una institución de gobierno ni sustituye a las autoridades. Un reporte aquí <strong>no</strong> es una denuncia formal.
            </p>
            <p>Sin afiliación partidista. Sin publicidad. Sin rastreadores.</p>
          </div>
          <div>
            <p>
              <NavLink to="/metodologia">Metodología, privacidad y limitaciones</NavLink>
            </p>
            <p>
              <NavLink to="/seguimiento">Consultar un reporte</NavLink> · <NavLink to="/equipo">Equipo</NavLink>
            </p>
          </div>
        </div>
      </footer>
    </>
  );
}
