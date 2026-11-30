import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { json, mockSignedIn, OWNER_PERMS, session } from '../../test/mockApi';
import { renderApp } from '../../test/renderApp';
import type { OpsResult, SheetMeta, Workbook } from './model/types';

const SHEET: SheetMeta = {
  id: 's-1', name: 'Hoja 1', position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
};
const WB: Workbook = {
  id: 'wb-1', name: 'Ventas', revision: 0, created_at: '2026-11-30T10:00:00Z', updated_at: '2026-11-30T10:00:00Z', deleted_at: null,
  settings: { locale: 'es-MX', decimal: '.', dmy: true, timezone: 'America/Mexico_City', calc: 'auto' }, sheets: [SHEET],
};
const BLOCK = 'GET /api/workbooks/wb-1/sheets/s-1/cells?r0=0&c0=0&r1=99&c1=25';
const editor = session({ permissions: [...OWNER_PERMS, 'data.read', 'data.write'] });

describe('workbook page', () => {
  it('typing in a cell sends one operation and shows the typed value from the server', async () => {
    const bodies: unknown[] = [];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [{ r: 1, c: 0, i: '15%', v: { t: 'n', v: 0.15 }, s: { nf: '0%' } }], used: [1, 0], truncated: false }),
      'POST /api/workbooks/wb-1/ops': (body) => {
        bodies.push(body);
        const res: OpsResult = {
          revision: 1, op_id: 1, inverse: [{ type: 'restore_cells', sheet: 's-1', cells: [{ r: 0, c: 0, input: null, style: null }] }],
          stale: false, new_sheet: null, refetch: [], sheets: [SHEET],
          cells: [{ sheet: 's-1', r: 0, c: 0, i: '$1,200.50', v: { t: 'n', v: 1200.5 }, s: { nf: '$#,##0.00' } }],
        };
        return { status: 200, body: res };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByRole('heading', { level: 1, name: 'Ventas' })).toBeInTheDocument();
    expect(await screen.findByText('15%')).toBeInTheDocument(); // valor guardado, con su formato
    const grid = screen.getByRole('grid', { name: 'Cuadrícula de la hoja' });
    grid.focus();
    await user.keyboard('$1,200.50{Enter}');
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]).toEqual({ base_revision: 0, kind: 'edit', ops: [{ type: 'set_cells', sheet: 's-1', cells: [{ r: 0, c: 0, input: '$1,200.50' }] }] });
    expect(await screen.findByText('$1,200.50')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Deshacer' })).toBeEnabled();
    // Enter bajó a la siguiente fila: el cuadro de nombre lo muestra.
    expect(screen.getByRole('textbox', { name: 'Celda o rango' })).toHaveValue('A2');
  });

  it('options that are not available yet are disabled and say so', async () => {
    mockSignedIn({ 'GET /api/workbooks/wb-1': json(200, WB), [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }) }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    await user.click(await screen.findByRole('button', { name: 'Insertar' }));
    const menu = screen.getByRole('menu', { name: 'Insertar' });
    const chart = within(menu).getByRole('menuitem', { name: 'Gráfico Próximamente' });
    expect(chart).toBeDisabled();
    expect(chart).toHaveTextContent('Próximamente');
    expect(within(menu).getByRole('menuitem', { name: 'Nueva hoja' })).toBeEnabled();
  });

  it('viewers can read but not edit', async () => {
    mockSignedIn(
      { 'GET /api/workbooks/wb-1': json(200, WB), [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }) },
      session({ permissions: [...OWNER_PERMS, 'data.read'] }),
    );
    renderApp('/sheets/wb-1');
    expect(await screen.findByText('Solo lectura: tu rango puede ver pero no editar.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Negrita' })).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Agregar hoja' })).not.toBeInTheDocument();
    expect(screen.getByRole('grid')).toHaveAttribute('aria-readonly', 'true');
  });

  it('the workbook list shows books and creates a new one', async () => {
    const created: unknown[] = [];
    mockSignedIn({
      'GET /api/workbooks': json(200, [{ id: 'wb-1', name: 'Ventas', sheet_count: 2, updated_at: '2026-11-30T10:00:00Z', updated_by: 'Ana López', deleted_at: null }]),
      'POST /api/workbooks': (body) => {
        created.push(body);
        return { status: 201, body: { ...WB, id: 'wb-2', name: 'Libro sin título' } };
      },
      'GET /api/workbooks/wb-2': json(200, { ...WB, id: 'wb-2', name: 'Libro sin título' }),
      'GET /api/workbooks/wb-2/sheets/s-1/cells?r0=0&c0=0&r1=99&c1=25': json(200, { revision: 0, cells: [], used: null, truncated: false }),
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets');
    expect(await screen.findByRole('link', { name: 'Ventas' })).toHaveAttribute('href', '/sheets/wb-1');
    expect(screen.getByText(/2 hojas/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Nuevo libro/ }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Libro sin título' })).toBeInTheDocument();
    expect(created).toEqual([{ name: 'Libro sin título' }]);
  });
});
