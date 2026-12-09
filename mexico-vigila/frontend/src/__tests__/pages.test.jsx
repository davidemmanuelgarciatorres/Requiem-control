import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';
import Layout from '../components/Layout';
import RiskLegend from '../components/RiskLegend';
import { MetaProvider } from '../lib/meta';
import DirectoryPage from '../pages/DirectoryPage';
import ReportPage from '../pages/ReportPage';
import { META, mockApi } from './fixtures';

vi.mock('../components/MexicoMap', () => ({ default: () => <div data-testid="mexico-map" /> }));

function renderAt(element, routes = {}) {
  const calls = mockApi({ 'GET /api/meta': META, ...routes });
  render(
    <MetaProvider>
      <MemoryRouter>
        <Routes>
          <Route element={<Layout />}>
            <Route path="*" element={element} />
          </Route>
        </Routes>
      </MemoryRouter>
    </MetaProvider>,
  );
  return calls;
}

describe('estructura general', () => {
  it('muestra siempre los números de emergencia y la navegación', async () => {
    renderAt(<p>contenido</p>);
    const bar = screen.getByRole('region', { name: 'Números de emergencia' });
    expect(within(bar).getByRole('link', { name: /911/ })).toHaveAttribute('href', 'tel:911');
    expect(within(bar).getByRole('link', { name: /089/ })).toHaveAttribute('href', 'tel:089');
    expect(screen.getByRole('navigation', { name: 'Principal' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Saltar al contenido' })).toBeInTheDocument();
  });

  it('avisa cuando los datos son ficticios', async () => {
    renderAt(<p>contenido</p>);
    expect(await screen.findByText(/FICTICIOS/)).toBeInTheDocument();
  });

  it('el menú móvil se abre y cierra con estado accesible', async () => {
    renderAt(<p>contenido</p>);
    const btn = screen.getByRole('button', { name: 'Menú' });
    expect(btn).toHaveAttribute('aria-expanded', 'false');
    await userEvent.click(btn);
    expect(screen.getByRole('button', { name: 'Cerrar' })).toHaveAttribute('aria-expanded', 'true');
  });
});

describe('formulario de reporte', () => {
  it('valida y muestra errores sin enviar', async () => {
    const calls = renderAt(<ReportPage />);
    await userEvent.click(await screen.findByRole('button', { name: /Enviar registro anónimo/ }));
    expect(screen.getByText('Seleccione un estado.')).toBeInTheDocument();
    expect(screen.getByText(/no es una denuncia formal\./)).toBeInTheDocument();
    expect(calls.some((c) => c.path === '/api/reports')).toBe(false);
  });

  it('muestra el aviso de emergencia con urgencia crítica', async () => {
    renderAt(<ReportPage />);
    await userEvent.click(await screen.findByLabelText(/Crítica/));
    expect(screen.getByTestId('urgent-notice')).toHaveTextContent('911');
  });

  it('advierte de datos personales en la descripción', async () => {
    renderAt(<ReportPage />);
    await userEvent.type(await screen.findByLabelText(/¿Qué ocurrió/), 'Me llamaron del 55 1234 5678 ayer');
    expect(screen.getByText(/parece incluir un número telefónico/)).toBeInTheDocument();
  });

  it('envía el registro y muestra el código una sola vez sin guardarlo en el navegador', async () => {
    const calls = renderAt(<ReportPage />, {
      'POST /api/reports': () => [201, {
        public_ref: 'MV-AAAA-BBBB', followup_code: 'ABCD-EFGH-JKLM-NPQR', status: 'informacion_inicial', is_formal_complaint: false,
        notice: 'Este registro NO es una denuncia formal.', safety: 'No confronte a nadie.', emergency: null, warnings: [],
      }],
    });
    await userEvent.selectOptions(await screen.findByLabelText('Estado *'), '14');
    await userEvent.type(screen.getByLabelText(/Fecha/), '2026-11-01');
    await userEvent.selectOptions(screen.getByLabelText('Tipo de incidente *'), 'extorsion');
    await userEvent.type(screen.getByLabelText(/¿Qué ocurrió/), 'Texto ficticio de prueba: piden una cuota semanal a los comercios.');
    await userEvent.click(screen.getByLabelText(/^Media/));
    await userEvent.click(screen.getByLabelText(/Entiendo que este registro/));
    await userEvent.click(screen.getByRole('button', { name: /Enviar registro anónimo/ }));
    expect(await screen.findByTestId('followup-code')).toHaveTextContent('ABCD-EFGH-JKLM-NPQR');
    const sent = calls.find((c) => c.path === '/api/reports');
    expect(sent.opts.body).toBeInstanceOf(FormData);
    expect(sent.opts.body.get('acknowledgement')).toBe('true');
    expect(sent.opts.body.get('state_code')).toBe('14');
    expect(localStorage.length).toBe(0);
    expect(JSON.stringify(sessionStorage)).not.toContain('ABCD');
  });

  it('muestra errores de campo devueltos por el servidor', async () => {
    renderAt(<ReportPage />, { 'POST /api/reports': () => [422, { detail: [{ field: 'files', message: 'Tipo de archivo no permitido.' }] }] });
    await userEvent.selectOptions(await screen.findByLabelText('Estado *'), '14');
    await userEvent.type(screen.getByLabelText(/Fecha/), '2026-11-01');
    await userEvent.selectOptions(screen.getByLabelText('Tipo de incidente *'), 'amenaza');
    await userEvent.type(screen.getByLabelText(/¿Qué ocurrió/), 'Texto ficticio de prueba con longitud suficiente.');
    await userEvent.click(screen.getByLabelText(/^Baja/));
    await userEvent.click(screen.getByLabelText(/Entiendo que este registro/));
    await userEvent.click(screen.getByRole('button', { name: /Enviar registro anónimo/ }));
    expect(await screen.findByText('Tipo de archivo no permitido.')).toBeInTheDocument();
  });
});

describe('directorio', () => {
  it('muestra contactos verificados y oculta los pendientes', async () => {
    renderAt(<DirectoryPage />, {
      'GET /api/directory': {
        updated_at: '2026-12-09', policy: 'Solo verificados.',
        items: [
          { id: '911', name: '911 — Emergencias', category: 'emergencia', state_code: null, competence: 'Emergencias', coverage: 'Todo el país',
            contacts: [{ type: 'telefono', value: '911', note: 'Gratuito' }], contact_status: 'verificado', procedure: ['Llame'], pending_contacts: 0 },
          { id: 'fgr', name: 'Fiscalía General de la República (FGR)', category: 'fiscalia', state_code: null, competence: 'Federal', coverage: 'Todo el país',
            contacts: [], contact_status: 'pendiente_de_verificacion', procedure: ['Denuncie'], pending_contacts: 2 },
        ],
      },
    });
    const fgr = (await screen.findByRole('heading', { name: /Fiscalía General/ })).closest('article');
    expect(within(fgr).getByText(/aún no ha sido verificado/)).toBeInTheDocument();
    expect(within(fgr).queryByRole('link', { name: /Llamar/ })).toBeNull();
    const e911 = screen.getByRole('heading', { name: /911 — Emergencias/ }).closest('article');
    expect(within(e911).getByRole('link', { name: 'Llamar al 911' })).toHaveAttribute('href', 'tel:911');
  });
});

describe('leyenda del mapa', () => {
  it('explica las cuatro clasificaciones, incluida la información insuficiente', () => {
    render(<RiskLegend levels={META.risk_levels} />);
    for (const l of Object.values(META.risk_levels)) expect(screen.getByText(l.label)).toBeInTheDocument();
    expect(screen.getByText(/NO significa que el lugar sea seguro/)).toBeInTheDocument();
  });
});

describe('seguridad de la interfaz', () => {
  it('el texto con HTML se muestra como texto, no se ejecuta', async () => {
    renderAt(<DirectoryPage />, {
      'GET /api/directory': { updated_at: '2026-12-09', policy: 'x', items: [
        { id: 'x', name: '<img src=x onerror=alert(1)>', category: 'emergencia', state_code: null, competence: '<script>alert(1)</script>',
          coverage: 'Todo el país', contacts: [], contact_status: 'pendiente_de_verificacion', procedure: [], pending_contacts: 0 }] },
    });
    await waitFor(() => expect(screen.getByText('<script>alert(1)</script>')).toBeInTheDocument());
    expect(document.querySelector('img[src="x"]')).toBeNull();
    expect(document.querySelector('main script')).toBeNull();
  });
});
