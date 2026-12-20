import { act, fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { json, mockSignedIn, OWNER_PERMS, session } from '../../test/mockApi';
import { renderApp } from '../../test/renderApp';
import type { ImportReport, OpsResult, SheetMeta, Workbook } from './model/types';

const SHEET: SheetMeta = {
  id: 's-1', name: 'Hoja 1', position: 0, color: null, hidden: false, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
};
const WB: Workbook = {
  id: 'wb-1', name: 'Ventas', revision: 0, created_at: '2026-11-30T10:00:00Z', updated_at: '2026-11-30T10:00:00Z', deleted_at: null,
  settings: { locale: 'es-MX', decimal: '.', dmy: true, timezone: 'America/Mexico_City', calc: 'auto' }, sheets: [SHEET], names: [],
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
          stale: false, new_sheet: null, refetch: [], sheets: [SHEET], names: [],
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
    expect(bodies[0]).toEqual({ base_revision: 0, kind: 'edit', ops: [{ type: 'set_cells', sheet: 's-1', cells: [{ r: 0, c: 0, input: '$1,200.50' }], check: 'all' }] });
    expect(await screen.findByText('$1,200.50')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Deshacer' })).toBeEnabled();
    // Enter bajó a la siguiente fila: el cuadro de nombre lo muestra y la hoja sigue lista para escribir.
    expect(screen.getByRole('textbox', { name: 'Celda o rango' })).toHaveValue('A2');
    await waitFor(() => expect(grid).toHaveFocus());
    // Texto que llega sin tecla (dictado, teclado en pantalla): empieza a editar la celda, no va a otro cuadro.
    fireEvent(grid, new InputEvent('beforeinput', { data: 'Ñ', inputType: 'insertText', bubbles: true, cancelable: true }));
    expect(await screen.findByRole('textbox', { name: 'A2' })).toHaveValue('Ñ');
  });

  it('Ctrl+Z right after typing waits for the answer and undoes that change, not the one before', async () => {
    const bodies: { ops: unknown[]; kind?: string }[] = [];
    const answers: ((r: { status: number; body: OpsResult }) => void)[] = [];
    const res = (n: number, r: number, input: string | null): { status: number; body: OpsResult } => ({
      status: 200,
      body: {
        revision: n, op_id: n, inverse: [{ type: 'restore_cells', sheet: 's-1', cells: [{ r, c: 0, input: null, style: null }] }],
        stale: false, new_sheet: null, refetch: [], sheets: [SHEET], names: [],
        cells: [{ sheet: 's-1', r, c: 0, i: input, v: input === null ? null : { t: 's', v: input }, s: null }],
      },
    });
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }),
      'POST /api/workbooks/wb-1/ops': (body) => {
        bodies.push(body as { ops: unknown[]; kind?: string });
        return new Promise((resolve) => answers.push(resolve));
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    const grid = await screen.findByRole('grid', { name: 'Cuadrícula de la hoja' });
    grid.focus();
    await user.keyboard('uno{Enter}');
    await waitFor(() => expect(bodies).toHaveLength(1));
    answers.shift()!(res(1, 0, 'uno'));
    expect(await screen.findByRole('gridcell', { name: 'uno' })).toBeInTheDocument();
    // «dos» sigue en camino cuando se pide deshacer: no se deshace «uno».
    await user.keyboard('dos{Enter}');
    await waitFor(() => expect(bodies).toHaveLength(2));
    await user.keyboard('{Control>}z{/Control}');
    expect(bodies).toHaveLength(2);
    answers.shift()!(res(2, 1, 'dos'));
    await waitFor(() => expect(bodies).toHaveLength(3));
    expect(bodies[2]!.ops).toEqual([{ type: 'restore_cells', sheet: 's-1', cells: [{ r: 1, c: 0, input: null, style: null }] }]);
    answers.shift()!(res(3, 1, null));
    await waitFor(() => expect(screen.queryByRole('gridcell', { name: 'dos' })).not.toBeInTheDocument());
    expect(screen.getByRole('gridcell', { name: 'uno' })).toBeInTheDocument();
  });

  it('Ctrl+Z that lands on the page (focus not yet back on the sheet after closing a dialog) still undoes', async () => {
    const bodies: { ops: unknown[]; kind?: string }[] = [];
    const res = (n: number, input: string | null): OpsResult => ({
      revision: n, op_id: n, inverse: [{ type: 'restore_cells', sheet: 's-1', cells: [{ r: 0, c: 0, input: null, style: null }] }],
      stale: false, new_sheet: null, refetch: [], sheets: [SHEET], names: [],
      cells: [{ sheet: 's-1', r: 0, c: 0, i: input, v: input === null ? null : { t: 's', v: input }, s: null }],
    });
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }),
      'POST /api/workbooks/wb-1/ops': (body) => {
        bodies.push(body as { ops: unknown[]; kind?: string });
        return { status: 200, body: res(bodies.length, bodies.length === 1 ? 'uno' : null) };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    const grid = await screen.findByRole('grid', { name: 'Cuadrícula de la hoja' });
    grid.focus();
    await user.keyboard('uno{Enter}');
    expect(await screen.findByRole('gridcell', { name: 'uno' })).toBeInTheDocument();
    (document.activeElement as HTMLElement).blur();
    expect(document.activeElement).toBe(document.body);
    await user.keyboard('{Control>}z{/Control}');
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]!.kind).toBe('undo');
    await waitFor(() => expect(screen.queryByRole('gridcell', { name: 'uno' })).not.toBeInTheDocument());
    expect(document.activeElement).toBe(grid);
    // Una letra sin Ctrl que cae en la página no escribe en la hoja.
    (document.activeElement as HTMLElement).blur();
    await user.keyboard('x');
    expect(bodies).toHaveLength(2);
  });

  it('closing a dialog gives the focus back to the sheet, but not if you already went to the name box', async () => {
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }),
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    const grid = await screen.findByRole('grid', { name: 'Cuadrícula de la hoja' });
    const frame = () => new Promise((r) => requestAnimationFrame(() => r(null)));
    const openManager = async () => {
      await user.click(screen.getByRole('button', { name: 'Fórmulas' }));
      await user.click(within(screen.getByRole('menu', { name: 'Fórmulas' })).getByRole('menuitem', { name: 'Administrador de nombres' }));
      expect(screen.getByRole('dialog', { name: 'Administrador de nombres' })).toBeInTheDocument();
    };
    await openManager();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(grid).toHaveFocus());
    await openManager();
    const box = screen.getByRole('textbox', { name: 'Celda o rango' });
    act(() => {
      fireEvent.keyDown(screen.getByRole('dialog', { name: 'Administrador de nombres' }), { key: 'Escape' });
    });
    box.focus(); // antes de que el foco vuelva a la hoja
    await frame();
    await frame();
    expect(box).toHaveFocus();
  });

  it('AutoSum with numbers selected writes one SUM per column in the first empty row, never over data', async () => {
    const bodies: { ops: unknown[] }[] = [];
    const num = (r: number, c: number, v: number) => ({ r, c, i: String(v), v: { t: 'n', v }, s: null });
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      // A1:B2 con números, A3 ocupada (texto) y A4:B4 libres; D1:D2 con números y D3 vacía.
      [BLOCK]: json(200, {
        revision: 0, used: [2, 3], truncated: false,
        cells: [num(0, 0, 1), num(1, 0, 2), num(0, 1, 3), num(1, 1, 4), { r: 2, c: 0, i: 'nota', v: { t: 's', v: 'nota' }, s: null }, num(0, 3, 5), num(1, 3, 6)],
      }),
      'POST /api/workbooks/wb-1/ops': (body) => {
        bodies.push(body as { ops: unknown[] });
        const res: OpsResult = {
          revision: bodies.length, op_id: bodies.length, inverse: [{ type: 'restore_cells', sheet: 's-1', cells: [{ r: 3, c: 0, input: null, style: null }] }],
          stale: false, new_sheet: null, refetch: [], sheets: [SHEET], names: [], cells: [],
        };
        return { status: 200, body: res };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByText('nota')).toBeInTheDocument();
    const box = screen.getByRole('textbox', { name: 'Celda o rango' });
    const grid = screen.getByRole('grid', { name: 'Cuadrícula de la hoja' });
    await user.clear(box);
    await user.type(box, 'A1:B2{Enter}');
    await waitFor(() => expect(grid).toHaveFocus()); // la cuadrícula toma el foco en el siguiente cuadro
    await user.keyboard('{Alt>}={/Alt}');
    await waitFor(() => expect(bodies).toHaveLength(1));
    // La fila 3 tiene datos en A3: la suma baja a la fila 4 y sigue sumando solo lo seleccionado.
    expect(bodies[0]!.ops).toEqual([{ type: 'set_cells', sheet: 's-1', cells: [{ r: 3, c: 0, input: '=SUMA(A1:A2)' }, { r: 3, c: 1, input: '=SUMA(B1:B2)' }] }]);
    // Si la última fila seleccionada está vacía, la suma va ahí (como Excel).
    await user.clear(box);
    await user.type(box, 'D1:D3{Enter}');
    await waitFor(() => expect(grid).toHaveFocus());
    await user.keyboard('{Alt>}={/Alt}');
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]!.ops).toEqual([{ type: 'set_cells', sheet: 's-1', cells: [{ r: 2, c: 3, input: '=SUMA(D1:D2)' }] }]);
  });

  it('downloads the current sheet as CSV from the File menu', async () => {
    const asked: string[] = [];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }),
      'GET /api/workbooks/wb-1/export?format=csv&sheet=s-1': () => {
        asked.push('csv');
        return { status: 200, body: 'Producto' };
      },
    }, editor);
    URL.createObjectURL = vi.fn(() => 'blob:hoja');
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    await user.click(await screen.findByRole('button', { name: 'Archivo' }));
    await user.click(within(screen.getByRole('menu', { name: 'Archivo' })).getByRole('menuitem', { name: 'Descargar' }));
    const dialog = screen.getByRole('dialog', { name: 'Descargar' });
    await user.click(within(dialog).getByRole('radio', { name: /CSV/ }));
    await user.click(within(dialog).getByRole('button', { name: 'Descargar' }));
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    expect(asked).toEqual(['csv']);
    expect(await screen.findByText('Descargado: descarga')).toBeInTheDocument();
    click.mockRestore();
  });

  it('defines a name from the Formulas menu, lists it and goes to it from the name box', async () => {
    const bodies: { ops: Record<string, unknown>[] }[] = [];
    const ventas = { name: 'Ventas', scope: null, formula: "='Hoja 1'!$A$1:$A$3", comment: 'Del mes' };
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }),
      'POST /api/workbooks/wb-1/ops': (body) => {
        bodies.push(body as { ops: Record<string, unknown>[] });
        const res: OpsResult = {
          revision: 1, op_id: 1, inverse: [{ type: 'name_delete', name: 'Ventas', scope: null }], stale: false, new_sheet: null, refetch: [],
          sheets: [SHEET], cells: [], names: [ventas],
        };
        return { status: 200, body: res };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    const box = await screen.findByRole('textbox', { name: 'Celda o rango' });
    await user.clear(box);
    await user.type(box, 'A1:A3{Enter}');
    const openFormulas = async (item: string) => {
      await user.click(screen.getByRole('button', { name: 'Fórmulas' }));
      await user.click(within(screen.getByRole('menu', { name: 'Fórmulas' })).getByRole('menuitem', { name: item }));
    };
    await openFormulas('Definir nombre');
    let dialog = screen.getByRole('dialog', { name: 'Definir nombre' });
    expect(within(dialog).getByRole('textbox', { name: 'Se refiere a' })).toHaveValue("='Hoja 1'!$A$1:$A$3"); // la selección
    // Un nombre que parece una celda no se envía: se explica ahí mismo.
    await user.type(within(dialog).getByRole('textbox', { name: 'Nombre' }), 'A1');
    await user.click(within(dialog).getByRole('button', { name: 'Guardar' }));
    expect(within(dialog).getByRole('alert')).toHaveTextContent('no puede parecer una celda');
    expect(bodies).toHaveLength(0);
    await user.clear(within(dialog).getByRole('textbox', { name: 'Nombre' }));
    await user.type(within(dialog).getByRole('textbox', { name: 'Nombre' }), 'Ventas');
    await user.type(within(dialog).getByRole('textbox', { name: 'Comentario' }), 'Del mes');
    await user.click(within(dialog).getByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(bodies).toHaveLength(1));
    expect(bodies[0]?.ops).toEqual([
      { type: 'name_put', name: 'Ventas', formula: "='Hoja 1'!$A$1:$A$3", comment: 'Del mes', scope: null, home: 's-1' },
    ]);
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());

    // El administrador lo muestra y lleva a su rango. (Después de ir a un rango, la cuadrícula toma el foco en el
    // siguiente cuadro de animación: se espera antes de volver a escribir en el cuadro de nombres.)
    const grid = screen.getByRole('grid', { name: 'Cuadrícula de la hoja' });
    const named = screen.getByRole('combobox', { name: 'Celda o rango' }); // ahora sugiere los nombres del libro
    const goTo = async (text: string) => {
      await user.clear(named);
      await user.type(named, `${text}{Enter}`);
      await waitFor(() => expect(grid).toHaveFocus());
    };
    await goTo('C5');
    expect(named).toHaveValue('C5');
    await openFormulas('Administrador de nombres');
    dialog = screen.getByRole('dialog', { name: 'Administrador de nombres' });
    expect(within(dialog).getByText("='Hoja 1'!$A$1:$A$3")).toBeInTheDocument();
    expect(within(dialog).getByText('Del mes')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Ir a Ventas' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await waitFor(() => expect(grid).toHaveFocus());
    expect(named).toHaveValue('A1:A3');
    // En el cuadro de nombres, escribir el nombre (sin importar mayúsculas) también lleva ahí.
    await goTo('C5');
    expect(named).toHaveValue('C5');
    await goTo('ventas');
    expect(named).toHaveValue('A1:A3');
    expect(bodies).toHaveLength(1); // ir a un nombre no cambia nada del libro
  });

  it('imports a file into the open workbook at the selected cell and lets you undo it', async () => {
    const sent: FormData[] = [];
    const report: ImportReport = {
      format: 'csv', sheets: [{ name: 'datos', cells: 4, formulas: 0, hidden: false }], warnings: [], details: { delimiter: ',', encoding: 'UTF-8' },
      checked: 0, unverified: 0, mismatch_count: 0, mismatches: [],
    };
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }),
      'POST /api/workbooks/wb-1/import': (body) => {
        sent.push(body as FormData);
        const res: OpsResult & { report: ImportReport } = {
          revision: 1, op_id: 1, inverse: [{ type: 'restore_cells', sheet: 's-1', cells: [{ r: 2, c: 1, input: null, style: null }] }],
          stale: false, new_sheet: null, refetch: [], sheets: [SHEET], names: [],
          cells: [{ sheet: 's-1', r: 2, c: 1, i: 'Producto', v: { t: 's', v: 'Producto' }, s: null }], report,
        };
        return { status: 200, body: res };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    const box = await screen.findByRole('textbox', { name: 'Celda o rango' });
    await user.clear(box);
    await user.type(box, 'B3{Enter}');
    await waitFor(() => expect(screen.getByRole('grid', { name: 'Cuadrícula de la hoja' })).toHaveFocus());
    await user.click(screen.getByRole('button', { name: 'Datos' }));
    await user.click(within(screen.getByRole('menu', { name: 'Datos' })).getByRole('menuitem', { name: 'Importar datos' }));
    const dialog = screen.getByRole('dialog', { name: 'Importar datos' });
    await user.upload(within(dialog).getByLabelText('Archivo'), new File(['Producto,Monto\n'], 'datos.csv', { type: 'text/csv' }));
    await user.click(within(dialog).getByRole('radio', { name: /En la celda seleccionada \(B3\)/ }));
    await user.click(within(dialog).getByRole('button', { name: 'Importar' }));
    expect(await within(dialog).findByText('Datos importados. Puedes deshacerlo con Deshacer.')).toBeInTheDocument();
    expect(within(dialog).getByText('Se importaron 1 hoja con 4 celdas y 0 fórmulas.')).toBeInTheDocument();
    const form = sent[0]!;
    expect([form.get('mode'), form.get('sheet'), form.get('r'), form.get('c'), form.get('base_revision')]).toEqual(['here', 's-1', '2', '1', '0']);
    expect((form.get('file') as File).name).toBe('datos.csv');
    await user.click(within(dialog).getAllByRole('button', { name: 'Cerrar' }).at(-1)!);
    expect(await screen.findByText('Producto')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Deshacer' })).toBeEnabled();
  });

  it('options that are not available yet are disabled and say so', async () => {
    mockSignedIn({ 'GET /api/workbooks/wb-1': json(200, WB), [BLOCK]: json(200, { revision: 0, cells: [], used: null, truncated: false }) }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    await user.click(await screen.findByRole('button', { name: 'Insertar' }));
    const menu = screen.getByRole('menu', { name: 'Insertar' });
    const soon = within(menu).getByRole('menuitem', { name: 'Ecuación Próximamente' });
    expect(soon).toBeDisabled();
    expect(soon).toHaveTextContent('Próximamente');
    expect(within(menu).getByRole('menuitem', { name: 'Nueva hoja' })).toBeEnabled();
    expect(within(menu).getByRole('menuitem', { name: 'Gráfico dinámico' })).toBeEnabled();
  });

  it('Ctrl+F busca en el servidor, recorre las coincidencias y Reemplazar todos es un cambio con deshacer', async () => {
    const finds: unknown[] = [];
    const ops: { ops: unknown[] }[] = [];
    const match = (r: number, c: number) => ({ sheet: 's-1', r, c, i: 'Martillo', d: 'Martillo' });
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, { revision: 0, cells: [{ r: 0, c: 0, i: 'Martillo', v: { t: 's', v: 'Martillo' }, s: null }], used: [4, 1], truncated: false }),
      'POST /api/workbooks/wb-1/find': (body) => {
        finds.push(body);
        return { status: 200, body: { revision: 0, matches: [match(0, 0), match(4, 1)], truncated: false, incomplete: false } };
      },
      'POST /api/workbooks/wb-1/ops': (body) => {
        ops.push(body as { ops: unknown[] });
        const res: OpsResult = {
          revision: 1, op_id: 1, inverse: [{ type: 'restore_cells', sheet: 's-1', cells: [{ r: 0, c: 0, input: 'Martillo', style: null }] }],
          stale: false, new_sheet: null, refetch: [], sheets: [SHEET], names: [], info: { replaced: 2, cells: 2 },
          cells: [{ sheet: 's-1', r: 0, c: 0, i: 'Pinza', v: { t: 's', v: 'Pinza' }, s: null }],
        };
        return { status: 200, body: res };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByText('Martillo')).toBeInTheDocument();
    screen.getByRole('grid', { name: 'Cuadrícula de la hoja' }).focus();
    await user.keyboard('{Control>}f{/Control}');
    const panel = await screen.findByRole('dialog', { name: 'Buscar' });
    const query = within(panel).getByRole('textbox', { name: 'Buscar' });
    await waitFor(() => expect(query).toHaveFocus());
    await user.type(query, 'martillo{Enter}');
    await waitFor(() => expect(within(panel).getByRole('status')).toHaveTextContent('2 de 2'));
    expect(finds).toEqual([{ query: 'martillo', sheet: 's-1', scope: 'sheet', look_in: 'formulas', match_case: false, whole_cell: false, by: 'rows' }]);
    // A1 ya era una coincidencia: «Buscar siguiente» fue a B5, y el panel conserva el foco.
    expect(screen.getByRole('textbox', { name: 'Celda o rango' })).toHaveValue('B5');
    expect(query).toHaveFocus();
    await user.keyboard('{Enter}');
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Celda o rango' })).toHaveValue('A1'));
    expect(within(panel).getByRole('status')).toHaveTextContent('1 de 2');
    expect(finds).toHaveLength(1); // sin cambios en el libro, no vuelve a buscar
    // Reemplazar todos.
    await user.click(within(panel).getByRole('tab', { name: 'Reemplazar' }));
    expect(screen.getByRole('dialog', { name: 'Buscar y reemplazar' })).toBe(panel);
    await user.type(within(panel).getByRole('textbox', { name: 'Reemplazar con' }), 'Pinza');
    await user.click(within(panel).getByRole('button', { name: 'Reemplazar todos' }));
    await waitFor(() => expect(within(panel).getByRole('status')).toHaveTextContent('Listo: 2 reemplazos en 2 celdas.'));
    expect(ops[0]!.ops).toEqual([{ type: 'replace', query: 'martillo', replacement: 'Pinza', match_case: false, whole_cell: false, sheet: 's-1' }]);
    expect(await screen.findByText('Pinza')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Deshacer' })).toBeEnabled();
    // Escape cierra el panel y la hoja recupera el foco.
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Buscar y reemplazar' })).not.toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole('grid', { name: 'Cuadrícula de la hoja' })).toHaveFocus());
  });

  it('Ordenar: de A a Z con una celda, el diálogo con dos niveles y la advertencia con datos junto a la selección', async () => {
    const ops: { ops: unknown[] }[] = [];
    const regions: string[] = [];
    const text = (r: number, c: number, v: string) => ({ r, c, i: v, v: { t: 's' as const, v }, s: null });
    const num = (r: number, c: number, v: number) => ({ r, c, i: String(v), v: { t: 'n' as const, v }, s: null });
    const region = (range: number[]) => ({ revision: 0, range, empty: false, header: true, labels: ['Producto', 'Precio'], kinds: ['text', 'number'], colors: {} });
    const regionRoute = (q: string, range: number[]) => ({
      [`GET /api/workbooks/wb-1/sheets/s-1/region?${q}`]: () => {
        regions.push(q);
        return { status: 200, body: region(range) };
      },
    });
    const moved = [3, 0, 2];
    const after = [text(1, 0, 'Clavos'), text(2, 0, 'Martillo'), text(3, 0, 'Pinza'), num(1, 1, 3), num(2, 1, 25), num(3, 1, 12)];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, {
        revision: 0, used: [3, 1], truncated: false,
        cells: [text(0, 0, 'Producto'), text(0, 1, 'Precio'), text(1, 0, 'Pinza'), num(1, 1, 12), text(2, 0, 'Clavos'), num(2, 1, 3), text(3, 0, 'Martillo'), num(3, 1, 25)],
      }),
      ...regionRoute('r0=0&c0=0&r1=0&c1=0&expand=true', [0, 0, 3, 1]),
      ...regionRoute('r0=0&c0=0&r1=3&c1=0&expand=true', [0, 0, 3, 1]),
      ...regionRoute('r0=0&c0=0&r1=3&c1=0&expand=false', [0, 0, 3, 0]),
      'POST /api/workbooks/wb-1/ops': (body) => {
        ops.push(body as { ops: unknown[] });
        const n = ops.length;
        const res: OpsResult = {
          revision: n, op_id: n, stale: false, new_sheet: null, refetch: [], sheets: [SHEET], names: [], info: { moved: moved[n - 1] },
          inverse: [{ type: 'permute', sheet: 's-1', range: [1, 0, 3, 1], orientation: 'rows', src: [1, 2, 3], dst: [3, 1, 2], exact: [] }],
          cells: n === 1 ? after.map((c) => ({ ...c, sheet: 's-1' })) : [],
        };
        return { status: 200, body: res };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByText('Pinza')).toBeInTheDocument();
    const box = screen.getByRole('textbox', { name: 'Celda o rango' });
    const openData = async (item: string) => {
      await user.click(screen.getByRole('button', { name: 'Datos' }));
      await user.click(within(screen.getByRole('menu', { name: 'Datos' })).getByRole('menuitem', { name: item }));
    };
    const sortOf = (range: number[], keys: unknown[]) => ({ type: 'sort', sheet: 's-1', range, header: true, orientation: 'rows', case_sensitive: false, keys });

    // 1) Con una sola celda (A1) se ordena todo el bloque de datos, sin el encabezado, por la columna de A1.
    await openData('Ordenar de A a Z');
    expect(await screen.findByText('Listo: se ordenó A2:B4.')).toBeInTheDocument();
    expect(regions).toEqual(['r0=0&c0=0&r1=0&c1=0&expand=true']);
    expect(ops[0]!.ops).toEqual([sortOf([0, 0, 3, 1], [{ index: 0, by: 'values', descending: false }])]);
    const cellAt = (r: number, c: number) =>
      screen.getAllByRole('gridcell').find((x) => x.getAttribute('aria-rowindex') === String(r + 1) && x.getAttribute('aria-colindex') === String(c + 1));
    expect(cellAt(1, 0)).toHaveTextContent('Clavos');
    expect(cellAt(3, 1)).toHaveTextContent('12');
    expect(box).toHaveValue('A1'); // la selección no cambia
    expect(screen.getByRole('button', { name: 'Deshacer' })).toBeEnabled();

    // 2) El diálogo marca el rango y agrega un segundo nivel (Precio, de mayor a menor).
    await openData('Ordenar');
    const dialog = await screen.findByRole('dialog', { name: 'Ordenar' });
    expect(box).toHaveValue('A1:B4');
    expect(within(dialog).getByRole('checkbox', { name: 'Mis datos tienen encabezados' })).toBeChecked();
    expect(within(dialog).getByText('Se ordenará A2:B4.')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Agregar nivel' }));
    const columns = within(dialog).getAllByRole('combobox', { name: 'Columna' });
    expect(columns.map((s) => (s as HTMLSelectElement).selectedOptions[0]!.textContent)).toEqual(['Producto', 'Precio']);
    await waitFor(() => expect(columns[1]).toHaveFocus()); // el foco va al nivel nuevo
    await user.selectOptions(within(dialog).getAllByRole('combobox', { name: 'Criterio de ordenación' })[1]!, 'De mayor a menor');
    await user.click(within(dialog).getByRole('button', { name: 'Aceptar' }));
    expect(await screen.findByText('Ya estaba en orden.')).toBeInTheDocument();
    expect(screen.queryByRole('dialog', { name: 'Ordenar' })).not.toBeInTheDocument();
    expect(ops[1]!.ops).toEqual([sortOf([0, 0, 3, 1], [{ index: 0, by: 'values', descending: false }, { index: 1, by: 'values', descending: true }])]);

    // 3) Solo A1:A4 con datos al lado: Excel pregunta antes de separar las columnas.
    await user.clear(box);
    await user.type(box, 'A1:A4{Enter}');
    await openData('Ordenar de Z a A');
    const warn = await screen.findByRole('dialog', { name: 'Advertencia antes de ordenar' });
    expect(within(warn).getByRole('radio', { name: 'Ampliar la selección' })).toBeChecked();
    await user.click(within(warn).getByRole('radio', { name: 'Continuar con la selección actual' }));
    await user.click(within(warn).getByRole('button', { name: 'Ordenar' }));
    expect(await screen.findByText('Listo: se ordenó A2:A4.')).toBeInTheDocument();
    expect(regions.slice(-2)).toEqual(['r0=0&c0=0&r1=3&c1=0&expand=true', 'r0=0&c0=0&r1=3&c1=0&expand=false']);
    expect(ops[2]!.ops).toEqual([sortOf([0, 0, 3, 0], [{ index: 0, by: 'values', descending: true }])]);
  });

  it('Filtrar: Ctrl+Mayús+L pone los botones, filtra por valores y por condición, cuenta los registros y se quita', async () => {
    const ops: { kind: string; ops: unknown[] }[] = [];
    const lists: string[] = [];
    const text = (r: number, c: number, v: string) => ({ r, c, i: v, v: { t: 's' as const, v }, s: null });
    const num = (r: number, c: number, v: number) => ({ r, c, i: String(v), v: { t: 'n' as const, v }, s: null });
    const range: [number, number, number, number] = [0, 0, 3, 1];
    // Lo que el servidor devuelve después de cada lote: el filtro de la hoja va en `sheets`.
    const states: SheetMeta['auto_filter'][] = [
      { range, columns: {}, hidden: [] },
      { range, columns: { 0: { kind: 'values', items: ['Martillo', 'Pinza'], blanks: true } }, hidden: [[2, 2]] },
      { range, columns: { 0: { kind: 'values', items: ['Martillo', 'Pinza'], blanks: true }, 1: { kind: 'custom', rules: [{ op: 'gt', value: '20' }], any: false } }, hidden: [[1, 2]] },
      { range, columns: {}, hidden: [] },
      {},
    ];
    const list = (col: number, body: unknown) => ({
      [`GET /api/workbooks/wb-1/sheets/s-1/filter/values?col=${col}`]: () => {
        lists.push(String(col));
        return { status: 200, body };
      },
    });
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, WB),
      [BLOCK]: json(200, {
        revision: 0, used: [3, 1], truncated: false,
        cells: [text(0, 0, 'Producto'), text(0, 1, 'Precio'), text(1, 0, 'Pinza'), num(1, 1, 12), text(2, 0, 'Clavos'), num(2, 1, 3), text(3, 0, 'Martillo'), num(3, 1, 25)],
      }),
      ...list(0, {
        revision: 1, items: [{ text: 'Clavos', count: 1 }, { text: 'Martillo', count: 1 }, { text: 'Pinza', count: 1 }], blanks: 0, kind: 'text',
        colors: { fill: [], font: [] }, truncated: false, rows: 3,
      }),
      ...list(1, { revision: 2, items: [{ text: '12', count: 1 }, { text: '25', count: 1 }], blanks: 0, kind: 'number', colors: { fill: [], font: [] }, truncated: false, rows: 2 }),
      'POST /api/workbooks/wb-1/ops': (body) => {
        ops.push(body as { kind: string; ops: unknown[] });
        const n = ops.length;
        const res: OpsResult = {
          revision: n, op_id: n, stale: false, new_sheet: null, refetch: [], names: [], cells: [],
          sheets: [{ ...SHEET, auto_filter: states[n - 1] }], inverse: [{ type: 'filter_restore', sheet: 's-1', state: null }],
        };
        return { status: 200, body: res };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByText('Clavos')).toBeInTheDocument();
    const grid = screen.getByRole('grid', { name: 'Cuadrícula de la hoja' });
    const status = () => document.querySelector('.rc-sheet-status__filter');

    // 1) Ctrl+Mayús+L con A1: el servidor toma el bloque de datos y la fila 1 recibe los botones.
    grid.focus();
    await user.keyboard('{Control>}{Shift>}L{/Shift}{/Control}');
    expect(await screen.findByText('Filtro activado en A1:B4.')).toBeInTheDocument();
    // (el servidor clasifica el lote como «filter» para el historial)
    expect(ops[0]).toEqual({ base_revision: 0, kind: 'edit', ops: [{ type: 'filter', sheet: 's-1', range: [0, 0, 0, 0] }] });
    expect(screen.getByRole('button', { name: 'Filtro de «Precio»' })).toBeInTheDocument();
    expect(status()).toBeNull(); // todavía no oculta nada

    // 2) Por valores: sin «Clavos».
    await user.click(screen.getByRole('button', { name: 'Filtro de «Producto»' }));
    let menu = await screen.findByRole('dialog', { name: 'Filtro de «Producto»' });
    expect(lists).toEqual(['0']);
    expect(within(menu).getByRole('tab', { name: 'Por valores' })).toHaveAttribute('aria-selected', 'true');
    expect(within(menu).getByRole('button', { name: 'Ordenar de A a Z' })).toBeInTheDocument();
    expect(within(menu).getByRole('button', { name: 'Borrar filtro de «Producto»' })).toBeDisabled();
    await user.click(within(menu).getByRole('checkbox', { name: /Clavos/ }));
    expect(within(menu).getByRole('checkbox', { name: '(Seleccionar todo)' })).toHaveProperty('indeterminate', true);
    await user.click(within(menu).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(ops[1]!.ops).toEqual([{ type: 'filter_column', sheet: 's-1', col: 0, criteria: { kind: 'values', items: ['Martillo', 'Pinza'], blanks: true } }]);
    await waitFor(() => expect(screen.queryByText('Clavos')).not.toBeInTheDocument());
    expect(screen.getByText('Pinza')).toBeInTheDocument();
    expect(status()).toHaveTextContent('2 de 3 registros');
    expect(screen.getByRole('button', { name: 'Filtro de «Producto» (filtrando)' })).toBeInTheDocument();

    // 3) Por condición en la columna de números: «Mayor que 20»; marcar todo sin elegir nada avisa en vez de enviar.
    await user.click(screen.getByRole('button', { name: 'Filtro de «Precio»' }));
    menu = await screen.findByRole('dialog', { name: 'Filtro de «Precio»' });
    expect(within(menu).getByRole('button', { name: 'Ordenar de menor a mayor' })).toBeInTheDocument();
    await user.click(within(menu).getByRole('checkbox', { name: '(Seleccionar todo)' }));
    await user.click(within(menu).getByRole('button', { name: 'Aceptar' }));
    expect(within(menu).getByRole('alert')).toHaveTextContent('Marca al menos un valor.');
    await user.click(within(menu).getByRole('tab', { name: 'Por condición' }));
    await user.selectOptions(within(menu).getByRole('combobox', { name: 'Condición' }), 'Mayor que');
    await user.click(within(menu).getByRole('button', { name: 'Aceptar' }));
    expect(within(menu).getByRole('alert')).toHaveTextContent('Escribe el valor de la condición.');
    await user.type(within(menu).getByRole('textbox', { name: 'Valor' }), '20');
    await user.click(within(menu).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(ops[2]!.ops).toEqual([{ type: 'filter_column', sheet: 's-1', col: 1, criteria: { kind: 'custom', rules: [{ op: 'gt', value: '20' }], any: false } }]);
    await waitFor(() => expect(screen.queryByText('Pinza')).not.toBeInTheDocument());
    expect(screen.getByText('Martillo')).toBeInTheDocument();
    expect(status()).toHaveTextContent('1 de 3 registros');

    // 4) Datos → Borrar filtro deja los botones y vuelve a mostrar todo; Ctrl+Mayús+L lo quita.
    await user.click(screen.getByRole('button', { name: 'Datos' }));
    await user.click(within(screen.getByRole('menu', { name: 'Datos' })).getByRole('menuitem', { name: 'Borrar filtro' }));
    expect(await screen.findByText('Se borraron los criterios del filtro.')).toBeInTheDocument();
    expect(ops[3]!.ops).toEqual([{ type: 'filter_apply', sheet: 's-1', clear: true }]);
    expect(await screen.findByText('Clavos')).toBeInTheDocument();
    expect(status()).toBeNull();
    grid.focus();
    await user.keyboard('{Control>}{Shift>}L{/Shift}{/Control}');
    expect(await screen.findByText('Se quitó el filtro.')).toBeInTheDocument();
    expect(ops[4]!.ops).toEqual([{ type: 'filter', sheet: 's-1', range: null }]);
    expect(screen.queryByRole('button', { name: /^Filtro de/ })).not.toBeInTheDocument();
  });

  it('Filtro de una tabla: sus botones filtran solo la tabla, Borrar filtro y Ctrl+Mayús+L son de la tabla', async () => {
    const ops: { kind: string; ops: unknown[] }[] = [];
    const lists: string[] = [];
    const text = (r: number, c: number, v: string) => ({ r, c, i: v, v: { t: 's' as const, v }, s: null });
    const num = (r: number, c: number, v: number) => ({ r, c, i: String(v), v: { t: 'n' as const, v }, s: null });
    const values = { kind: 'values' as const, items: ['Martillo', 'Pinza'], blanks: true };
    const table = (over: Partial<NonNullable<SheetMeta['tables']>[number]> = {}) => ({
      id: 't-1', name: 'Tabla1', range: [0, 0, 3, 1] as [number, number, number, number], header: true, totals: false, style: 'TableStyleMedium2',
      banded_rows: true, banded_cols: false, first_col: false, last_col: false, filter_button: true,
      columns: [{ name: 'Producto', total: null, label: null, formula: null }, { name: 'Precio', total: null, label: null, formula: null }],
      autofilter: { columns: {}, hidden: [] as [number, number][] }, ...over,
    });
    // Lo que devuelve el servidor después de cada lote: el filtro va dentro de la tabla.
    const states = [
      table({ autofilter: { columns: { 0: values }, hidden: [[2, 2]] } }),
      table(),
      table({ filter_button: false }),
      table(),
    ];
    mockSignedIn({
      'GET /api/workbooks/wb-1': json(200, { ...WB, sheets: [{ ...SHEET, tables: [table()] }] }),
      [BLOCK]: json(200, {
        revision: 0, used: [3, 1], truncated: false,
        cells: [text(0, 0, 'Producto'), text(0, 1, 'Precio'), text(1, 0, 'Pinza'), num(1, 1, 12), text(2, 0, 'Clavos'), num(2, 1, 3), text(3, 0, 'Martillo'), num(3, 1, 25)],
      }),
      'GET /api/workbooks/wb-1/sheets/s-1/filter/values?col=0&table=t-1': () => {
        lists.push('0');
        const body = {
          revision: 0, items: [{ text: 'Clavos', count: 1 }, { text: 'Martillo', count: 1 }, { text: 'Pinza', count: 1 }], blanks: 0, kind: 'text',
          colors: { fill: [], font: [] }, truncated: false, rows: 3,
        };
        return { status: 200, body };
      },
      'POST /api/workbooks/wb-1/ops': (body) => {
        ops.push(body as { kind: string; ops: unknown[] });
        const n = ops.length;
        const res: OpsResult = {
          revision: n, op_id: n, stale: false, new_sheet: null, refetch: [], names: [], cells: [],
          sheets: [{ ...SHEET, tables: [states[n - 1]!] }], inverse: [{ type: 'table_filter_restore', sheet: 's-1', id: 't-1', autofilter: {} }],
        };
        return { status: 200, body: res };
      },
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets/wb-1');
    expect(await screen.findByText('Clavos')).toBeInTheDocument();
    const grid = screen.getByRole('grid', { name: 'Cuadrícula de la hoja' });
    const status = () => document.querySelector('.rc-sheet-status__filter');

    // 1) La tabla ya trae botones en sus encabezados: por valores, sin «Clavos». La lista y el criterio son de la tabla.
    expect(screen.getByRole('button', { name: 'Filtro de «Precio»' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Filtro de «Producto»' }));
    const menu = await screen.findByRole('dialog', { name: 'Filtro de «Producto»' });
    expect(lists).toEqual(['0']);
    await user.click(within(menu).getByRole('checkbox', { name: /Clavos/ }));
    await user.click(within(menu).getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(ops[0]!.ops).toEqual([{ type: 'filter_column', sheet: 's-1', col: 0, criteria: values, table: 't-1' }]);
    await waitFor(() => expect(screen.queryByText('Clavos')).not.toBeInTheDocument());
    expect(status()).toHaveTextContent('2 de 3 registros');
    expect(screen.getByRole('button', { name: 'Filtro de «Producto» (filtrando)' })).toBeInTheDocument();

    // 2) Con la celda activa en la tabla, Datos → Borrar filtro borra los criterios de la tabla.
    await user.click(screen.getByRole('button', { name: 'Datos' }));
    await user.click(within(screen.getByRole('menu', { name: 'Datos' })).getByRole('menuitem', { name: 'Borrar filtro' }));
    expect(await screen.findByText('Se borraron los criterios del filtro.')).toBeInTheDocument();
    expect(ops[1]!.ops).toEqual([{ type: 'filter_apply', sheet: 's-1', clear: true, table: 't-1' }]);
    expect(await screen.findByText('Clavos')).toBeInTheDocument();
    expect(status()).toBeNull();

    // 3) Ctrl+Mayús+L dentro de la tabla quita sus botones (Diseño de tabla → Botón de filtro) y los vuelve a poner.
    grid.focus();
    await user.keyboard('{Control>}{Shift>}L{/Shift}{/Control}');
    expect(await screen.findByText('Botón de filtro: desactivado en la tabla Tabla1.')).toBeInTheDocument();
    expect(ops[2]!.ops).toEqual([{ type: 'table_update', sheet: 's-1', id: 't-1', filter_button: false }]);
    await waitFor(() => expect(screen.queryByRole('button', { name: /^Filtro de/ })).not.toBeInTheDocument());
    grid.focus();
    await user.keyboard('{Control>}{Shift>}L{/Shift}{/Control}');
    expect(await screen.findByText('Botón de filtro: activado en la tabla Tabla1.')).toBeInTheDocument();
    expect(ops[3]!.ops).toEqual([{ type: 'table_update', sheet: 's-1', id: 't-1', filter_button: true }]);
    expect(await screen.findByRole('button', { name: 'Filtro de «Producto»' })).toBeInTheDocument();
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
    // Texto que llega sin tecla: no edita la celda ni cae en el cuadro de nombre.
    const typed = new InputEvent('beforeinput', { data: 'x', inputType: 'insertText', bubbles: true, cancelable: true });
    fireEvent(screen.getByRole('grid'), typed);
    expect(typed.defaultPrevented).toBe(true);
    expect(screen.queryByRole('textbox', { name: 'A1' })).not.toBeInTheDocument();
  });

  it('imports a file from the list, explains what was kept and opens the new workbook', async () => {
    const report: ImportReport = {
      format: 'xlsx', sheets: [{ name: 'Ventas', cells: 120, formulas: 8, hidden: false }], details: {},
      warnings: [
        { code: 'chartsheets', count: 2, sheets: [], items: [] },
        { code: 'unknown_functions', count: 1, sheets: ['Ventas'], items: ['FOOBAR'] },
      ],
      checked: 7, unverified: 1, mismatch_count: 1,
      mismatches: [{ sheet: 'Ventas', cell: 'B5', formula: '=SUM(B2:B3)', file: '999', requiem: '1200.65' }],
    };
    let sent: unknown = null;
    const imported = { ...WB, id: 'wb-9', name: 'Ventas 2026' };
    mockSignedIn({
      'GET /api/workbooks': json(200, []),
      'POST /api/workbooks/import': (body) => {
        sent = body;
        return { status: 201, body: { workbook: imported, report } };
      },
      'GET /api/workbooks/wb-9': json(200, imported),
      'GET /api/workbooks/wb-9/sheets/s-1/cells?r0=0&c0=0&r1=99&c1=25': json(200, { revision: 0, cells: [], used: null, truncated: false }),
    }, editor);
    const user = userEvent.setup();
    renderApp('/sheets');
    await user.click(await screen.findByRole('button', { name: 'Importar' }));
    const dialog = screen.getByRole('dialog', { name: 'Importar archivo' });
    await user.upload(within(dialog).getByLabelText('Archivo'), new File(['x'], 'Ventas 2026.xlsx'));
    await user.click(within(dialog).getByRole('button', { name: 'Importar' }));
    expect(await within(dialog).findByText('Se importaron 1 hoja con 120 celdas y 8 fórmulas.')).toBeInTheDocument();
    expect((sent as FormData).get('file')).toBeInstanceOf(File);
    expect(within(dialog).getByText(/En 1 de 7 fórmulas, REQUIEM calcula un resultado distinto/)).toBeInTheDocument();
    expect(within(dialog).getByText('Archivo: 999 · REQUIEM: 1200.65')).toBeInTheDocument();
    expect(within(dialog).getByText('Hojas de gráfico (2): no se importaron; los gráficos dentro de las hojas, sí.')).toBeInTheDocument();
    expect(within(dialog).getByText('FOOBAR')).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Abrir libro' }));
    expect(await screen.findByRole('heading', { level: 1, name: 'Ventas 2026' })).toBeInTheDocument();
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
