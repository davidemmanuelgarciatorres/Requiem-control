import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import type { AgentsInfo } from '../lib/api';
import { json, mockApi, mockSignedIn, session } from '../test/mockApi';
import { renderApp } from '../test/renderApp';
import { lastDays } from './help/HelpPage';

const SHEET_DS = {
  id: 'ds-1', name: 'Ventas (Sheets)', row_count: 2, column_count: 3, completeness: 1, issue_count: 0,
  source_filename: 'google-sheet-ventas.csv', created_at: '2026-11-26T00:00:00Z', refreshable: true,
};
const FILE_DS = { ...SHEET_DS, id: 'ds-2', name: 'Compras', source_filename: 'compras.csv', refreshable: false };
const DATA_PERMS = ['org.read', 'members.read', 'billing.read', 'data.read', 'data.write'];

describe('Actualizar desde Google Sheets', () => {
  it('actualiza un conjunto que vino de Sheets y explica cuando cambiaron las columnas', async () => {
    const user = userEvent.setup();
    let calls = 0;
    mockSignedIn(
      {
        'GET /api/datasets': () => ({ status: 200, body: [{ ...SHEET_DS, row_count: calls ? 4 : 2 }, FILE_DS] }),
        'GET /api/datasets/uploads': json(200, []),
        'POST /api/datasets/ds-1/refresh': () => {
          calls += 1;
          return calls === 1
            ? { status: 200, body: { id: 'ds-1', row_count: 4 } }
            : { status: 409, body: { error: { code: 'dataset.columns_changed', message: 'x', missing: ['Concepto'] } } };
        },
      },
      session({ permissions: DATA_PERMS }),
    );
    renderApp('/data');
    await user.click(await screen.findByRole('button', { name: 'Actualizar desde Google Sheets: Ventas (Sheets)' }));
    expect(await screen.findByText('«Ventas (Sheets)» se actualizó desde Google Sheets: 4 filas.')).toBeInTheDocument();
    // Un archivo subido a mano no tiene origen que actualizar.
    expect(screen.queryByRole('button', { name: 'Actualizar desde Google Sheets: Compras' })).not.toBeInTheDocument();

    await user.click(await screen.findByRole('button', { name: 'Actualizar desde Google Sheets: Ventas (Sheets)' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'No se pudo actualizar «Ventas (Sheets)». La hoja ya no tiene estas columnas: Concepto. Vuelve a importarla para elegirlas de nuevo.',
    );
  });

  it('quien solo puede leer no ve el botón', async () => {
    mockSignedIn(
      { 'GET /api/datasets': json(200, [SHEET_DS]), 'GET /api/datasets/uploads': json(200, []) },
      session({ permissions: ['org.read', 'data.read'] }),
    );
    renderApp('/data');
    expect(await screen.findByText('Ventas (Sheets)', { selector: 'a' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Actualizar desde Google Sheets/ })).not.toBeInTheDocument();
  });
});

const AGENTS: AgentsInfo = {
  agents: [{
    id: 'financial-analyst', version: '1.0.0', status: 'available', read_only: true, requires_approval: false, required_permissions: [],
    timeout_seconds: 120, phase: 4, allowed_tools: ['read_dataset'], active: true,
  }],
  active_count: 1, active_limit: 2, monthly_executions: 0, monthly_limit: 100,
};

describe('Automatizaciones con Google Sheets', () => {
  it('ofrece actualizar antes de analizar solo para conjuntos de Sheets y lo envía', async () => {
    const user = userEvent.setup();
    let sent: Record<string, unknown> | null = null;
    mockSignedIn(
      {
        'GET /api/automations': json(200, [{
          id: 'au-1', name: 'Finanzas cada día', agent_id: 'financial-analyst', dataset_id: 'ds-1', frequency: 'daily', hour: 8,
          weekday: null, day_of_month: null, timezone: 'America/Mexico_City', active: true, refresh_source: true,
          next_run_at: '2026-11-30T14:00:00Z', last_run_at: '2026-11-29T14:00:00Z', last_execution_id: null,
          last_error: { code: 'dataset.columns_changed', at: '2026-11-29T14:00:00Z', missing: ['Concepto'] },
        }]),
        'GET /api/agents': json(200, AGENTS),
        'GET /api/datasets': json(200, [FILE_DS, SHEET_DS]),
        'POST /api/automations': (body) => {
          sent = body as Record<string, unknown>;
          return { status: 201, body: {} };
        },
      },
      session({ permissions: ['org.read', 'data.read', 'agents.run', 'agents.manage', 'billing.read'] }),
    );
    renderApp('/automations');
    const item = (await screen.findByText('Finanzas cada día')).closest('li') as HTMLElement;
    expect(item).toHaveTextContent('Se actualiza desde Google Sheets');
    expect(within(item).getByText(/La hoja ya no tiene estas columnas: Concepto/)).toBeInTheDocument();

    const option = 'Actualizar los datos desde Google Sheets antes de cada ejecución (cuenta como una importación)';
    expect(screen.queryByLabelText(option)).not.toBeInTheDocument(); // «Compras» se subió a mano
    await user.selectOptions(screen.getByLabelText('Conjunto de datos'), 'ds-1');
    await user.click(screen.getByLabelText(option));
    await user.click(screen.getByRole('button', { name: 'Crear automatización' }));
    await waitFor(() => expect(sent).not.toBeNull());
    expect(sent).toMatchObject({ dataset_id: 'ds-1', refresh_source: true, agent_id: 'financial-analyst' });
  });
});

describe('Conteo anónimo de visitas', () => {
  const nav = navigator as Navigator & { doNotTrack?: string | null };
  beforeEach(() => {
    sessionStorage.clear();
    Object.defineProperty(document, 'referrer', { value: 'https://www.google.com/search?q=ferreteria+ana', configurable: true });
  });
  afterEach(() => {
    Object.defineProperty(nav, 'doNotTrack', { value: null, configurable: true });
  });

  function publicApi() {
    const visits: unknown[] = [];
    mockApi({
      'GET /api/auth/me': json(401, { error: { code: 'auth.required', message: 'x' } }),
      'POST /api/metrics/visit': (body) => {
        visits.push(body);
        return { status: 204 };
      },
    });
    return visits;
  }

  it('cuenta cada página una vez por sesión y del origen solo manda el sitio', async () => {
    const visits = publicApi();
    const first = renderApp('/privacy');
    await waitFor(() => expect(visits).toHaveLength(1));
    expect(visits[0]).toEqual({ path: '/privacy', referrer: 'https://www.google.com' });
    first.unmount();

    const again = renderApp('/privacy');
    await screen.findAllByRole('heading', { level: 1 });
    again.unmount();
    renderApp('/terms');
    await waitFor(() => expect(visits).toHaveLength(2));
    expect(visits[1]).toEqual({ path: '/terms', referrer: '' }); // el origen ya se contó con la primera página
  });

  it('respeta «No rastrear» y nunca envía rutas fuera de la lista pública', async () => {
    const visits = publicApi();
    Object.defineProperty(nav, 'doNotTrack', { value: '1', configurable: true });
    const a = renderApp('/terms');
    await screen.findAllByRole('heading', { level: 1 });
    a.unmount();
    Object.defineProperty(nav, 'doNotTrack', { value: null, configurable: true });
    renderApp('/reset-password?token=secreto');
    await screen.findByRole('heading', { name: 'Nueva contraseña' });
    await new Promise((r) => setTimeout(r, 20));
    expect(visits).toHaveLength(0);
  });
});

describe('Métricas de la plataforma', () => {
  it('muestra totales de 30 días, columnas por día con tabla equivalente y de dónde llegan', async () => {
    const user = userEvent.setup();
    const days = lastDays(30);
    mockSignedIn({
      'GET /api/platform/metrics': json(200, {
        visits: [{ day: days[0], count: 3 }, { day: days[29], count: 12 }, { day: '2020-01-01', count: 999 }],
        referrers: [{ host: 'www.google.com', count: 7 }],
        signups: [{ day: days[29], count: 2 }],
        organizations: 5, paying: 1, trialing: 4,
      }),
      'GET /api/platform/payments': json(200, []),
      'GET /api/platform/organizations?limit=100': json(200, []),
    });
    renderApp('/platform');
    const tiles = await screen.findByRole('list', { name: 'Últimos 30 días' });
    const tile = (label: string) => within(tiles).getByText(label).closest('li');
    expect(tile('Visitas')).toHaveTextContent('15'); // un día fuera de la ventana no cuenta
    expect(tile('Cuentas nuevas')).toHaveTextContent('2');
    expect(tile('Organizaciones')).toHaveTextContent('5');
    expect(tile('Con Premium activo')).toHaveTextContent('1');
    expect(tile('En prueba')).toHaveTextContent('4');

    const plot = screen.getByRole('group', { name: /^Visitas por día/ });
    plot.focus();
    await user.keyboard('{End}');
    expect(within(plot).getByText(/: 12$/, { selector: '[aria-live]' })).toBeInTheDocument();
    await user.keyboard('{Home}');
    expect(within(plot).getByText(/: 3$/, { selector: '[aria-live]' })).toBeInTheDocument();
    const table = screen.getByRole('table', { name: 'Visitas por día' });
    expect(within(table).getAllByRole('row')).toHaveLength(31); // encabezado + 30 días

    expect(screen.getByRole('list', { name: 'De dónde llegan' })).toHaveTextContent('www.google.com7');
  });

  it('calcula los últimos días en UTC, del más antiguo a hoy', () => {
    expect(lastDays(3, new Date('2026-03-01T05:00:00Z'))).toEqual(['2026-02-27', '2026-02-28', '2026-03-01']);
  });
});
