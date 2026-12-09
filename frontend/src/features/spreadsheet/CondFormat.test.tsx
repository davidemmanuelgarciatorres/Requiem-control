import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { json, mockSignedIn, OWNER_PERMS, session } from '../../test/mockApi';
import { renderApp } from '../../test/renderApp';
import { DEFAULT_BAR, type CfRule } from './model/condformat';
import type { Cell, OpsResult, SheetMeta, Workbook } from './model/types';

/** Formato condicional en la página del libro: el menú, las reglas rápidas, las galerías, el cuadro de la regla y el
 * administrador mandan operaciones al servidor, que guarda las reglas y calcula cómo se ve cada celda. */

const SHEET: SheetMeta = {
  id: 's-1', name: 'Hoja 1', position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
};
const WB: Workbook = {
  id: 'wb-1', name: 'Ventas', revision: 0, created_at: '2026-12-01T10:00:00Z', updated_at: '2026-12-01T10:00:00Z', deleted_at: null,
  settings: { locale: 'es-MX', decimal: '.', dmy: true, timezone: 'America/Mexico_City', calc: 'auto' }, sheets: [SHEET], names: [],
};
const BLOCK = 'GET /api/workbooks/wb-1/sheets/s-1/cells?r0=0&c0=0&r1=99&c1=25';
const MARKS = 'GET /api/workbooks/wb-1/sheets/s-1/cond-formats/marks?r0=0&c0=0&r1=99&c1=25';
const RULES = 'GET /api/workbooks/wb-1/sheets/s-1/cond-formats?r=0&c=0';
const OPS = 'POST /api/workbooks/wb-1/ops';
const editor = session({ permissions: [...OWNER_PERMS, 'data.read', 'data.write'] });
const num = (r: number, c: number, v: number): Cell => ({ r, c, i: String(v), v: { t: 'n', v }, s: null });
const ok = (n: number, sheets: SheetMeta[] = [SHEET]): { status: number; body: OpsResult } => ({
  status: 200,
  body: { revision: n, op_id: n, inverse: [{ type: 'cf_restore', sheet: 's-1', rules: [] }], stale: false, new_sheet: null, refetch: [], sheets, names: [], cells: [] },
});
const RED = { bg: '#FFC7CE', fc: '#9C0006' };
const gt8: CfRule = { id: 'r1', type: 'cell', op: 'gt', f1: '8', style: RED, stop: false, ranges: [[0, 0, 11, 0]] };
const bar: CfRule = { id: 'r2', type: 'bar', bar: { ...DEFAULT_BAR }, ranges: [[0, 2, 4, 2]] };
type Body = { ops: Record<string, unknown>[] };

async function openMenu(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Inicio' }));
  await user.click(within(screen.getByRole('menu', { name: 'Inicio' })).getByRole('menuitem', { name: 'Formato condicional' }));
  return screen.findByRole('dialog', { name: 'Formato condicional' });
}

describe('conditional formatting', () => {
  it('«Greater than…» adds the rule to the selection and the grid shows the format the server computes', async () => {
    const bodies: Body[] = [];
    let marks = 0;
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [num(0, 0, 5), num(1, 0, 12)], used: [1, 0], truncated: false }),
      [OPS]: (body) => {
        bodies.push(body as Body);
        return ok(1, [{ ...SHEET, cond_formats: [gt8] }]);
      },
      [MARKS]: () => {
        marks += 1;
        return { status: 200, body: { revision: 1, marks: [{ r: 1, c: 0, s: RED }] } };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByRole('gridcell', { name: '12' })).toBeInTheDocument();
    // Sin reglas en la hoja no se pide nada al servidor.
    expect(marks).toBe(0);
    const menu = await openMenu(user);
    await user.click(within(menu).getByRole('button', { name: 'Resaltar reglas de celdas' }));
    await user.click(within(menu).getByRole('button', { name: 'Mayor que…' }));
    const quick = await screen.findByRole('dialog', { name: 'Mayor que' });
    expect(within(quick).getByText('Aplicar formato a las celdas que son MAYORES QUE:')).toBeInTheDocument();
    await user.type(within(quick).getByRole('textbox', { name: 'Valor' }), ' 8 ');
    await user.click(within(quick).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]!.ops).toEqual([{ type: 'cf_add', sheet: 's-1', ranges: [[0, 0, 0, 0]], at: [0, 0], rule: { type: 'cell', op: 'gt', f1: '8', style: RED } }]);
    expect(await screen.findByText('Formato condicional aplicado a A1.')).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'Mayor que' })).not.toBeInTheDocument();
    // La hoja ya tiene reglas: la cuadrícula pide al servidor cómo se ve lo visible y lo dibuja sobre el formato de la celda.
    await waitFor(() => expect(screen.getByRole('gridcell', { name: '12' })).toHaveStyle({ background: '#FFC7CE', color: '#9C0006' }));
    expect(screen.getByRole('gridcell', { name: '5' })).not.toHaveStyle({ background: '#FFC7CE' });
    expect(marks).toBe(1);
  });

  it('the galleries apply at once; a missing value is flagged before sending and a server error lands on its field', async () => {
    const bodies: Body[] = [];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [num(0, 0, 5)], used: [0, 0], truncated: false }),
      [OPS]: (body) => {
        bodies.push(body as Body);
        if (bodies.length === 2) {
          return { status: 422, body: { error: { code: 'cond_format.invalid_formula', message: 'La fórmula tiene un error.', field: 'f1' } } };
        }
        return ok(bodies.length);
      },
      [MARKS]: json(200, { revision: 1, marks: [] }),
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByRole('gridcell', { name: '5' })).toBeInTheDocument();
    let menu = await openMenu(user);
    await user.click(within(menu).getByRole('button', { name: 'Barras de datos' }));
    await user.click(within(menu).getByRole('button', { name: 'Barra de datos, Relleno degradado: Azul' }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]!.ops).toEqual([{ type: 'cf_add', sheet: 's-1', ranges: [[0, 0, 0, 0]], at: [0, 0], rule: { type: 'bar', bar: DEFAULT_BAR } }]);
    expect(screen.queryByRole('dialog', { name: 'Barras de datos' })).not.toBeInTheDocument();

    menu = await openMenu(user);
    await user.click(within(menu).getByRole('button', { name: 'Resaltar reglas de celdas' }));
    await user.click(within(menu).getByRole('button', { name: 'Entre…' }));
    const quick = await screen.findByRole('dialog', { name: 'Entre' });
    await user.click(within(quick).getByRole('button', { name: 'Aceptar' }));
    expect(within(quick).getByRole('alert')).toHaveTextContent('Escribe el valor que falta.');
    expect(within(quick).getByRole('textbox', { name: 'Desde' })).toHaveFocus();
    expect(bodies).toHaveLength(1);
    await user.type(within(quick).getByRole('textbox', { name: 'Desde' }), '=A1+');
    await user.type(within(quick).getByRole('textbox', { name: 'Hasta' }), '9');
    await user.click(within(quick).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    // El cuadro sigue abierto con el aviso junto al campo que tiene el error.
    const from = within(quick).getByRole('textbox', { name: 'Desde' });
    expect(await within(quick).findByRole('alert')).toHaveTextContent('La fórmula tiene un error: revisa paréntesis, comillas y separadores.');
    expect(from).toHaveAttribute('aria-invalid', 'true');
    expect(from).toHaveFocus();
  });

  it('«Manage rules» lists the rules of the selection or of the sheet and moves, edits, re-ranges and deletes them', async () => {
    const bodies: Body[] = [];
    const sheets = [{ ...SHEET, cond_formats: [gt8, bar] }];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, { ...WB, sheets }),
      [BLOCK]: json(200, { revision: 0, cells: [num(0, 0, 5)], used: [0, 0], truncated: false }),
      [MARKS]: json(200, { revision: 0, marks: [] }),
      [RULES]: json(200, { revision: 0, rules: [gt8, bar] }),
      [OPS]: (body) => {
        bodies.push(body as Body);
        return ok(bodies.length, sheets);
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByRole('gridcell', { name: '5' })).toBeInTheDocument();
    const menu = await openMenu(user);
    await user.click(within(menu).getByRole('button', { name: 'Administrar reglas…' }));
    const manager = await screen.findByRole('dialog', { name: 'Administrar reglas de formato condicional' });
    // «Selección actual» (A1): solo la regla que la toca; «Esta hoja»: todas, en orden de prioridad.
    expect(await within(manager).findAllByRole('listitem')).toHaveLength(1);
    expect(within(manager).getByText('Valor de la celda mayor que 8')).toBeInTheDocument();
    await user.selectOptions(within(manager).getByRole('combobox', { name: 'Mostrar reglas de formato para' }), 'sheet');
    const items = within(manager).getAllByRole('listitem');
    expect(items.map((x) => x.textContent)).toEqual([expect.stringContaining('Valor de la celda mayor que 8'), expect.stringContaining('Barra de datos')]);
    expect(within(manager).getByRole('button', { name: 'Subir prioridad: Valor de la celda mayor que 8' })).toBeDisabled();

    await user.click(within(manager).getByRole('button', { name: 'Bajar prioridad: Valor de la celda mayor que 8' }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]!.ops).toEqual([{ type: 'cf_move', sheet: 's-1', id: 'r1', position: 1 }]);

    const applies = within(items[0]!).getByRole('textbox', { name: 'Se aplica a' });
    expect(applies).toHaveValue('A1:A12');
    await waitFor(() => expect(applies).toBeEnabled());
    await user.clear(applies);
    await user.type(applies, 'A1:A12, $C$1{Enter}');
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]!.ops).toEqual([{ type: 'cf_edit', sheet: 's-1', id: 'r1', ranges: [[0, 0, 11, 0], [0, 2, 0, 2]] }]);
    await waitFor(() => expect(applies).toBeEnabled());
    await user.clear(applies);
    await user.type(applies, 'A1:, B2{Enter}');
    expect(within(items[0]!).getByRole('alert')).toHaveTextContent('Escribe rangos válidos, como A1:A10, C1:C5.');
    expect(bodies).toHaveLength(2);

    await user.click(within(manager).getByRole('button', { name: 'Eliminar regla: Barra de datos' }));
    await waitFor(() => expect(bodies).toHaveLength(3));
    expect(bodies[2]!.ops).toEqual([{ type: 'cf_delete', sheet: 's-1', ids: ['r2'] }]);

    // Editar abre el cuadro de la regla con lo que tiene y, al aceptar, vuelve al administrador.
    await waitFor(() => expect(within(manager).getByRole('button', { name: 'Editar regla… Valor de la celda mayor que 8' })).toBeEnabled());
    await user.click(within(manager).getByRole('button', { name: 'Editar regla… Valor de la celda mayor que 8' }));
    const edit = await screen.findByRole('dialog', { name: 'Editar regla de formato' });
    const value = within(edit).getByRole('textbox', { name: 'Valor' });
    expect(value).toHaveValue('8');
    await user.clear(value);
    await user.type(value, '10');
    await user.click(within(edit).getByRole('checkbox', { name: 'Tachado' }));
    await user.click(within(edit).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(bodies).toHaveLength(4));
    expect(bodies[3]!.ops).toEqual([{
      type: 'cf_edit', sheet: 's-1', id: 'r1', at: [0, 0], rule: { type: 'cell', op: 'gt', f1: '10', style: { ...RED, s: true }, stop: false },
    }]);
    expect(await screen.findByRole('dialog', { name: 'Administrar reglas de formato condicional' })).toBeInTheDocument();
  });
});
