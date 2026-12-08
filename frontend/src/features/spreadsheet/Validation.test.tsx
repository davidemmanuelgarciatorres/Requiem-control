import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { json, mockSignedIn, OWNER_PERMS, session } from '../../test/mockApi';
import { renderApp } from '../../test/renderApp';
import type { Cell, OpsResult, SheetMeta, Workbook } from './model/types';
import { BLANK_RULE, type ValidationRule } from './model/validation';

/** Validación de datos en la página del libro: el servidor revisa lo escrito y la página muestra su aviso, el diálogo, la
 * lista desplegable, el mensaje de entrada y los círculos. */

const SHEET: SheetMeta = {
  id: 's-1', name: 'Hoja 1', position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
};
const WB: Workbook = {
  id: 'wb-1', name: 'Pedidos', revision: 0, created_at: '2026-12-01T10:00:00Z', updated_at: '2026-12-01T10:00:00Z', deleted_at: null,
  settings: { locale: 'es-MX', decimal: '.', dmy: true, timezone: 'America/Mexico_City', calc: 'auto' }, sheets: [SHEET], names: [],
};
const BLOCK = 'GET /api/workbooks/wb-1/sheets/s-1/cells?r0=0&c0=0&r1=99&c1=25';
const OPS = 'POST /api/workbooks/wb-1/ops';
const editor = session({ permissions: [...OWNER_PERMS, 'data.read', 'data.write'] });
const text = (r: number, c: number, v: string): Cell => ({ r, c, i: v, v: { t: 's', v }, s: null });
const num = (r: number, c: number, v: number): Cell => ({ r, c, i: String(v), v: { t: 'n', v }, s: null });
const ok = (n: number, sheets: SheetMeta[] = [SHEET], cells: (Cell & { sheet: string })[] = []): { status: number; body: OpsResult } => ({
  status: 200,
  body: { revision: n, op_id: n, inverse: [{ type: 'restore_cells', sheet: 's-1', cells: [] }], stale: false, new_sheet: null, refetch: [], sheets, names: [], cells },
});
const rejected = (style: 'stop' | 'warning' | 'information', title: string | null, message: string | null, r = 0, c = 0) => ({
  status: 422,
  body: { error: { code: 'validation.rejected', message: message ?? 'Este valor no coincide…', style, title, text: message, sheet: 's-1', r, c } },
});
const whole: ValidationRule = {
  ...BLANK_RULE, kind: 'whole', op: 'between', f1: '1', f2: '10', input_title: 'Cantidad', input_message: 'De 1 a 10 piezas.',
  error_title: 'Cantidad no válida', error_message: 'Escribe un número entero de 1 a 10.', ranges: [[0, 0, 9, 0]],
};

describe('data validation', () => {
  it('a typed value that breaks a «stop» rule is not saved: Retry goes back to the cell with what was typed', async () => {
    const bodies: { ops: unknown[] }[] = [];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, { ...WB, sheets: [{ ...SHEET, validations: [whole] }] }),
      [BLOCK]: json(200, { revision: 0, cells: [num(0, 0, 5)], used: [0, 0], truncated: false }),
      [OPS]: (body) => {
        bodies.push(body as { ops: unknown[] });
        return bodies.length === 1 ? rejected('stop', 'Cantidad no válida', 'Escribe un número entero de 1 a 10.') : ok(1, [{ ...SHEET, validations: [whole] }], [{ ...num(0, 0, 7), sheet: 's-1' }]);
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByRole('gridcell', { name: '5' })).toBeInTheDocument();
    // El mensaje de entrada de la regla acompaña a la celda activa.
    expect(screen.getByRole('tooltip')).toHaveTextContent('CantidadDe 1 a 10 piezas.');
    const grid = screen.getByRole('grid', { name: 'Cuadrícula de la hoja' });
    grid.focus();
    await user.keyboard('50{Enter}');
    const alert = await screen.findByRole('dialog', { name: 'Cantidad no válida' });
    expect(bodies[0]!.ops).toEqual([{ type: 'set_cells', sheet: 's-1', cells: [{ r: 0, c: 0, input: '50' }], check: 'all' }]);
    expect(within(alert).getByText('Escribe un número entero de 1 a 10.')).toBeInTheDocument();
    expect(within(alert).getByText('En A1')).toBeInTheDocument();
    // No se guardó: la celda vuelve a mostrar lo que tenía, sin aviso de error general.
    expect(screen.getByRole('gridcell', { name: '5' })).toBeInTheDocument();
    expect(screen.queryByRole('gridcell', { name: '50' })).not.toBeInTheDocument();
    expect(screen.queryByText('No se guardó el último cambio')).not.toBeInTheDocument();
    await user.click(within(alert).getByRole('button', { name: 'Reintentar' }));
    const cell = await screen.findByRole('textbox', { name: 'A1' });
    expect(cell).toHaveValue('50');
    await waitFor(() => expect(cell).toHaveFocus());
    await user.clear(cell);
    await user.type(cell, '7{Enter}');
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]!.ops).toEqual([{ type: 'set_cells', sheet: 's-1', cells: [{ r: 0, c: 0, input: '7' }], check: 'all' }]);
    expect(await screen.findByRole('gridcell', { name: '7' })).toBeInTheDocument();
  });

  it('«warning» asks to continue (Yes saves it anyway) and «information» can be cancelled', async () => {
    const bodies: { ops: { check?: string }[] }[] = [];
    const answers = [rejected('warning', null, null), ok(1), rejected('information', 'Aviso', 'Fuera del rango habitual.', 1, 0)];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, { ...WB, sheets: [{ ...SHEET, validations: [{ ...whole, error_style: 'warning' }] }] }),
      [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }),
      [OPS]: (body) => {
        bodies.push(body as { ops: { check?: string }[] });
        return answers[bodies.length - 1]!;
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    const grid = await screen.findByRole('grid', { name: 'Cuadrícula de la hoja' });
    grid.focus();
    await user.keyboard('20{Enter}');
    // Sin título ni mensaje propios: los de siempre.
    let alert = await screen.findByRole('dialog', { name: 'Valor no válido' });
    expect(within(alert).getByText('Este valor no coincide con las restricciones de validación de datos definidas para esta celda.')).toBeInTheDocument();
    expect(within(alert).getByText('¿Desea continuar?')).toBeInTheDocument();
    expect(within(alert).getByRole('button', { name: 'No' })).toBeInTheDocument();
    await user.click(within(alert).getByRole('button', { name: 'Sí' }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    // «Sí» guarda lo escrito: solo una regla de «Detener» podría rechazarlo.
    expect(bodies[1]!.ops).toEqual([{ type: 'set_cells', sheet: 's-1', cells: [{ r: 0, c: 0, input: '20' }], check: 'stop' }]);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    await waitFor(() => expect(grid).toHaveFocus());
    await user.keyboard('30{Enter}');
    alert = await screen.findByRole('dialog', { name: 'Aviso' });
    expect(within(alert).getByText('En A2')).toBeInTheDocument();
    await user.click(within(alert).getByRole('button', { name: 'Cancelar' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(bodies).toHaveLength(3);
    expect(screen.queryByRole('gridcell', { name: '30' })).not.toBeInTheDocument();
  });

  it('the dialog builds a list rule (and shows field errors from the server); the dropdown writes the chosen item', async () => {
    const bodies: { ops: Record<string, unknown>[] }[] = [];
    const list: ValidationRule = {
      ...BLANK_RULE, kind: 'list', f1: 'Pendiente, Enviado, Entregado', input_title: 'Estado', input_message: 'Elige de la lista.', ranges: [[0, 1, 9, 1]],
    };
    const lists: string[] = [];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [text(0, 1, 'Pendiente')], used: [0, 1], truncated: false }),
      'GET /api/workbooks/wb-1/sheets/s-1/validation/list?r=0&c=1': () => {
        lists.push('B1');
        return { status: 200, body: { revision: 2, truncated: false, items: ['Pendiente', 'Enviado', 'Entregado'].map((x) => ({ text: x, input: x })) } };
      },
      [OPS]: (body) => {
        bodies.push(body as { ops: Record<string, unknown>[] });
        if (bodies.length === 1) {
          return { status: 422, body: { error: { code: 'validation.invalid_formula', message: 'La fórmula de la validación tiene un error.', field: 'f1' } } };
        }
        return ok(bodies.length, [{ ...SHEET, validations: [list] }], bodies.length === 3 ? [{ ...text(0, 1, 'Enviado'), sheet: 's-1' }] : []);
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    const box = await screen.findByRole('textbox', { name: 'Celda o rango' });
    await user.clear(box);
    await user.type(box, 'B1:B10{Enter}');
    await user.click(screen.getByRole('button', { name: 'Datos' }));
    await user.click(within(screen.getByRole('menu', { name: 'Datos' })).getByRole('menuitem', { name: 'Validación de datos' }));
    const dialog = await screen.findByRole('dialog', { name: 'Validación de datos' });
    const allow = within(dialog).getByRole('combobox', { name: 'Permitir' });
    expect(allow).toHaveValue('any');
    await user.selectOptions(allow, 'Lista');
    // Lo que falta se avisa sin ir al servidor.
    await user.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Escribe el valor que falta.');
    expect(bodies).toHaveLength(0);
    await user.type(within(dialog).getByRole('textbox', { name: 'Origen' }), '=A1:');
    await user.click(within(dialog).getByRole('tab', { name: 'Mensaje de entrada' }));
    await user.type(within(dialog).getByRole('textbox', { name: 'Título' }), 'Estado');
    await user.type(within(dialog).getByRole('textbox', { name: 'Mensaje de entrada' }), 'Elige de la lista.');
    await user.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    // El servidor rechaza el origen: el error va junto al campo, en su pestaña.
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('La fórmula tiene un error');
    expect(within(dialog).getByRole('tab', { name: 'Configuración' })).toHaveAttribute('aria-selected', 'true');
    const source = within(dialog).getByRole('textbox', { name: 'Origen' });
    await user.clear(source);
    await user.type(source, 'Pendiente, Enviado, Entregado');
    await user.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(bodies[1]!.ops).toEqual([{
      type: 'validation', sheet: 's-1', ranges: [[0, 1, 9, 1]], at: [0, 1],
      rule: { ...BLANK_RULE, kind: 'list', f1: 'Pendiente, Enviado, Entregado', input_title: 'Estado', input_message: 'Elige de la lista.' },
    }]);
    expect(await screen.findByText('Validación de datos aplicada a B1:B10.')).toBeInTheDocument();
    // La celda activa muestra su mensaje de entrada y la flecha de la lista; Alt+↓ la abre.
    expect(screen.getByRole('tooltip')).toHaveTextContent('EstadoElige de la lista.');
    expect(screen.getByRole('button', { name: 'Mostrar la lista de B1 (Alt+↓)' })).toBeInTheDocument();
    const grid = screen.getByRole('grid', { name: 'Cuadrícula de la hoja' });
    await waitFor(() => expect(grid).toHaveFocus());
    await user.keyboard('{Alt>}{ArrowDown}{/Alt}');
    const options = await screen.findByRole('listbox', { name: 'Lista de B1' });
    expect(lists).toEqual(['B1']);
    // Empieza en lo que ya tiene la celda.
    expect(within(options).getByRole('option', { name: 'Pendiente' })).toHaveAttribute('aria-selected', 'true');
    await user.keyboard('{ArrowDown}{Enter}');
    await waitFor(() => expect(bodies).toHaveLength(3));
    expect(bodies[2]!.ops).toEqual([{ type: 'set_cells', sheet: 's-1', cells: [{ r: 0, c: 1, input: 'Enviado' }], check: 'all' }]);
    expect(await screen.findByText('Enviado')).toBeInTheDocument();
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('asks before extending a rule or replacing several rules; Clear all removes the validation', async () => {
    const bodies: { ops: Record<string, unknown>[] }[] = [];
    const asked: string[] = [];
    const other: ValidationRule = { ...BLANK_RULE, kind: 'list', f1: 'a,b', ranges: [[0, 2, 0, 2]] };
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, { ...WB, sheets: [{ ...SHEET, validations: [whole, other] }] }),
      [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }),
      'GET /api/workbooks/wb-1/sheets/s-1/validation?r=8&c=0': () => {
        asked.push('A9');
        return { status: 200, body: { revision: 0, rule: { ...whole } } };
      },
      [OPS]: (body) => {
        bodies.push(body as { ops: Record<string, unknown>[] });
        return ok(bodies.length, [{ ...SHEET, validations: [other] }]);
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    const box = await screen.findByRole('textbox', { name: 'Celda o rango' });
    const openDialog = async () => {
      await user.click(screen.getByRole('button', { name: 'Datos' }));
      await user.click(within(screen.getByRole('menu', { name: 'Datos' })).getByRole('menuitem', { name: 'Validación de datos' }));
    };
    // A9:A12: la regla está en A9:A10 y A11:A12 no la tienen. «Ampliar» abre el diálogo con la regla de A9.
    await user.clear(box);
    await user.type(box, 'A9:A12{Enter}');
    await openDialog();
    let confirm = await screen.findByRole('dialog', { name: 'Validación de datos' });
    expect(within(confirm).getByText(/algunas celdas sin validación de datos/)).toBeInTheDocument();
    await user.click(within(confirm).getByRole('button', { name: 'Ampliar' }));
    await waitFor(() => expect(asked).toEqual(['A9']));
    let dialog = await screen.findByRole('dialog', { name: 'Validación de datos' });
    await waitFor(() => expect(within(dialog).getByRole('combobox', { name: 'Permitir' })).toHaveValue('whole'));
    expect(within(dialog).getByRole('textbox', { name: 'Mínimo' })).toHaveValue('1');
    expect(within(dialog).getByRole('textbox', { name: 'Máximo' })).toHaveValue('10');
    // No cubría toda la selección: no hay «Aplicar a otras celdas con la misma configuración».
    expect(within(dialog).queryByRole('checkbox', { name: /otras celdas/ })).not.toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Cancelar' }));
    expect(bodies).toHaveLength(0);
    await waitFor(() => expect(screen.getByRole('grid', { name: 'Cuadrícula de la hoja' })).toHaveFocus());

    // A1:C1 tiene dos reglas distintas: se empieza de cero; «Borrar todos» y «Aceptar» quitan la validación.
    await user.clear(box);
    await user.type(box, 'A1:C1{Enter}');
    await openDialog();
    confirm = await screen.findByRole('dialog', { name: 'Validación de datos' });
    expect(within(confirm).getByText(/más de un tipo de validación/)).toBeInTheDocument();
    await user.click(within(confirm).getByRole('button', { name: 'Borrar y continuar' }));
    dialog = await screen.findByRole('dialog', { name: 'Validación de datos' });
    await waitFor(() => expect(within(dialog).getByRole('combobox', { name: 'Permitir' })).toHaveValue('any'));
    await user.click(within(dialog).getByRole('button', { name: 'Borrar todos' }));
    await user.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]!.ops).toEqual([{ type: 'validation', sheet: 's-1', ranges: [[0, 0, 0, 2]], at: [0, 0], rule: null }]);
    expect(await screen.findByText('Se quitó la validación de datos de A1:C1.')).toBeInTheDocument();
  });

  it('circles invalid data, drops the circle of a corrected cell and clears them', async () => {
    let invalid: [number, number][] = [[1, 0], [4, 0]];
    let reads = 0;
    const bodies: unknown[] = [];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, { ...WB, sheets: [{ ...SHEET, validations: [whole] }] }),
      [BLOCK]: json(200, { revision: 0, cells: [num(1, 0, 50), num(4, 0, 0)], used: [4, 0], truncated: false }),
      'GET /api/workbooks/wb-1/sheets/s-1/validation/invalid': () => {
        reads++;
        return { status: 200, body: { revision: bodies.length, cells: invalid, truncated: false } };
      },
      [OPS]: (body) => {
        bodies.push(body);
        invalid = [[4, 0]];
        return ok(1, [{ ...SHEET, validations: [whole] }], [{ ...num(1, 0, 5), sheet: 's-1' }]);
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByRole('gridcell', { name: '50' })).toBeInTheDocument();
    const menu = async (item: string) => {
      await user.click(screen.getByRole('button', { name: 'Datos' }));
      await user.click(within(screen.getByRole('menu', { name: 'Datos' })).getByRole('menuitem', { name: item }));
    };
    await menu('Rodear con un círculo datos no válidos');
    expect(await screen.findByText('2 celdas con datos no válidos marcadas con un círculo.')).toBeInTheDocument();
    expect(document.querySelectorAll('.rc-grid-circle')).toHaveLength(2);
    expect(document.querySelectorAll('[role=gridcell][aria-invalid=true]')).toHaveLength(2);
    // Se corrige A2: su círculo desaparece (y no aparecen otros hasta volver a pedirlos).
    const box = screen.getByRole('textbox', { name: 'Celda o rango' });
    await user.clear(box);
    await user.type(box, 'A2{Enter}');
    const grid = screen.getByRole('grid', { name: 'Cuadrícula de la hoja' });
    await waitFor(() => expect(grid).toHaveFocus());
    await user.keyboard('5{Enter}');
    await waitFor(() => expect(document.querySelectorAll('.rc-grid-circle')).toHaveLength(1));
    expect(reads).toBe(2);
    await menu('Borrar círculos de validación');
    expect(await screen.findByText('Se borraron los círculos de validación.')).toBeInTheDocument();
    expect(document.querySelectorAll('.rc-grid-circle')).toHaveLength(0);
  });

  it('a sheet without rules says so instead of circling', async () => {
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }),
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    await user.click(await screen.findByRole('button', { name: 'Datos' }));
    await user.click(within(screen.getByRole('menu', { name: 'Datos' })).getByRole('menuitem', { name: 'Rodear con un círculo datos no válidos' }));
    expect(await screen.findByText('Esta hoja no tiene reglas de validación de datos.')).toBeInTheDocument();
  });
});
