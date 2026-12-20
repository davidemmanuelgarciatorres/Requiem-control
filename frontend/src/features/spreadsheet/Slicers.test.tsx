import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { objectsOf, type SlicerDrawing } from './model/drawings';
import { newPivot, type Pivot } from './model/pivots';
import {
  pickKeys, selectOp, SLICER_STYLES, slicerColors, slicerFields, slicerName, slicerOf, type SlicerData, type SlicerItem,
} from './model/slicers';
import type { Table } from './model/tables';
import { SlicerInsertDialog, SlicerItemsDialog, SlicerSettingsDialog, styleLabel } from './SlicerDialogs';
import { SlicerView, type SlicerCtx } from './SlicerView';

const wrap = (ui: React.ReactNode) => render(<PreferencesProvider initialLang="es">{ui}</PreferencesProvider>);
const item = (key: string, selected = true, data = true): SlicerItem => ({ key, label: key, selected, data });
const slicer = (x: Partial<SlicerDrawing> = {}): SlicerDrawing => ({
  id: 'sl1', name: 'Región', alt: '', r: 0, c: 5, x: 0, y: 0, w: 180, h: 250, rot: 0, fh: false, fv: false, hidden: false, group: null,
  ...slicerOf({ pivot: 'p1', field: 'Región' }), kind: 'slicer', ...x,
});
const DATA: SlicerData = {
  id: 'sl1', items: [item('Norte'), item('Sur', false), item('Este', false, false)], truncated: false, filtered: true, missing: null,
};

describe('segmentaciones: modelo', () => {
  it('un clic elige solo ese elemento; con selección múltiple se agrega o se quita; todos o ninguno = sin filtro', () => {
    const all = [item('A'), item('B'), item('C')];
    expect(pickKeys(all, 'B', false)).toEqual(['B']);
    expect(pickKeys(all, 'B', true)).toEqual(['A', 'C']);
    const one = [item('A'), item('B', false), item('C', false)];
    expect(pickKeys(one, 'A', false)).toBeUndefined(); // ya era lo único elegido
    expect(pickKeys(one, 'C', true)).toEqual(['A', 'C']);
    expect(pickKeys(one, 'A', true)).toBeNull(); // quitar el último muestra todo (como Excel)
    expect(pickKeys([item('A'), item('B'), item('C', false)], 'C', true)).toBeNull(); // con todos queda sin filtro
    expect(pickKeys(all, 'A', true)).toEqual(['B', 'C']);
    expect(selectOp('s1', 'sl1', ['A'])).toEqual({ type: 'slicer_select', sheet: 's1', id: 'sl1', keys: ['A'] });
    expect(selectOp('s1', 'sl1', null, true)).toEqual({ type: 'slicer_select', sheet: 's1', id: 'sl1', keys: null, overwrite: true });
  });

  it('los campos: los de la tabla, o los del origen de la tabla dinámica menos los agrupados por fechas en un área', () => {
    const table = { columns: [{ name: 'Producto' }, { name: 'Ventas' }] } as unknown as Table;
    expect(slicerFields({ table })).toEqual(['Producto', 'Ventas']);
    const pivot = {
      ...newPivot('=Datos!$A$1:$C$9', 0, 0, 'TablaDinámica1'), heads: ['Región', 'Fecha', 'Ventas'], rows: ['Fecha'],
      fields: { Fecha: { group: { kind: 'date', parts: ['years'] } } },
    } as unknown as Pivot;
    expect(slicerFields({ pivot })).toEqual(['Región', 'Ventas']);
  });

  it('nombres como Excel, valores predeterminados y los doce estilos', () => {
    expect(slicerName([], 'Producto')).toBe('Producto');
    expect(slicerName(['Producto', 'Producto 1'], 'Producto')).toBe('Producto 2');
    const [o] = objectsOf([{ id: 'x', kind: 'slicer', name: 'S', r: 0, c: 0, w: 10, h: 10, table: 'Tabla1', field: 'A' }]);
    expect(o).toMatchObject({ kind: 'slicer', caption: '', header: true, cols: 1, sort: 'asc', style: 'SlicerStyleLight1', pivot: null, table: 'Tabla1' });
    expect(SLICER_STYLES).toHaveLength(12);
    expect(slicerColors('SlicerStyleLight1').on.bg).toBe('#B4C7E7'); // azul suave
    expect(slicerColors('SlicerStyleDark2').on).toMatchObject({ bg: '#ED7D31', fg: '#FFFFFF' });
    expect(slicerColors('SlicerStyleDark4').on.fg).toBe('#000000'); // sobre amarillo, letra negra
    expect(styleLabel('SlicerStyleDark3', { styleLight: 'claro {n}', styleDark: 'oscuro {n}' })).toBe('oscuro 3');
  });
});

describe('segmentaciones: dibujo y diálogos', () => {
  const ctx = (x: Partial<SlicerCtx> = {}): SlicerCtx => ({
    data: { sl1: DATA }, multi: new Set(), readOnly: false, pick: vi.fn(), clear: vi.fn(), toggleMulti: vi.fn(),
    text: { clear: 'Borrar filtro', multi: 'Selección múltiple', missingTarget: 'sin tabla', missingField: 'sin campo', failed: 'falló', empty: 'vacío' },
    ...x,
  });

  it('dibuja los botones (los que no tienen datos al final) y un clic filtra; Ctrl + clic agrega', () => {
    const c = ctx();
    const { container } = render(<SlicerView slicer={slicer()} width={180} height={250} ctx={c} interactive />);
    const items = [...container.querySelectorAll<HTMLElement>('.rc-slicer__item')];
    expect(items.map((x) => x.textContent)).toEqual(['Norte', 'Sur', 'Este']);
    expect(items[0]).toHaveClass('is-on');
    expect(items[2]).toHaveClass('is-empty');
    fireEvent.click(items[1]!);
    expect(c.pick).toHaveBeenLastCalledWith(expect.objectContaining({ id: 'sl1' }), 'Sur', false);
    fireEvent.click(items[1]!, { ctrlKey: true });
    expect(c.pick).toHaveBeenLastCalledWith(expect.objectContaining({ id: 'sl1' }), 'Sur', true);
    fireEvent.click(container.querySelector('[data-action="clear"]')!);
    expect(c.clear).toHaveBeenCalledTimes(1);
    fireEvent.click(container.querySelector('[data-action="multi"]')!);
    expect(c.toggleMulti).toHaveBeenCalledTimes(1);
  });

  it('solo lectura o en miniatura: no filtra; sin su tabla dinámica lo dice', () => {
    const c = ctx({ readOnly: true });
    const { container, rerender } = render(<SlicerView slicer={slicer()} width={90} height={125} ctx={c} interactive />);
    fireEvent.click(container.querySelector('.rc-slicer__item')!);
    expect(c.pick).not.toHaveBeenCalled();
    expect((container.querySelector('.rc-slicer') as HTMLElement).style.transform).toMatch(/^scale\(0\.5/);
    rerender(<SlicerView slicer={slicer()} width={180} height={250} ctx={ctx({ data: { sl1: { ...DATA, items: [], missing: 'target' } } })} />);
    expect(screen.getByText('sin tabla')).toBeTruthy();
  });

  it('Insertar segmentación: una casilla por campo; sin elegir avisa', async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    const onClose = vi.fn();
    wrap(<SlicerInsertDialog fields={['Región', 'Producto', 'Ventas']} save={save} onClose={onClose} />);
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Elige al menos un campo.');
    fireEvent.click(screen.getByRole('checkbox', { name: 'Ventas' }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'Región' }));
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await vi.waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(save).toHaveBeenCalledWith(['Región', 'Ventas']); // en el orden de los campos
  });

  it('Configuración: título, encabezado, orden, columnas y estilo; revisa las columnas', async () => {
    const save = vi.fn().mockResolvedValue(undefined);
    wrap(<SlicerSettingsDialog slicer={slicer()} source="Origen: tabla dinámica TD · campo Región" save={save} describeError={() => 'error'} onClose={vi.fn()} />);
    fireEvent.change(screen.getByLabelText('Título'), { target: { value: ' Zona ' } });
    fireEvent.click(screen.getByLabelText('Mostrar encabezado'));
    fireEvent.click(screen.getByLabelText('Descendente (de Z a A)'));
    fireEvent.change(screen.getByLabelText('Columnas de botones'), { target: { value: '30' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Las columnas van de 1 a 20.');
    fireEvent.change(screen.getByLabelText('Columnas de botones'), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('radio', { name: 'Estilo de segmentación oscuro 2' }));
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await vi.waitFor(() => expect(save).toHaveBeenCalledWith({ name: 'Región', caption: 'Zona', header: false, sort: 'desc', cols: 2, style: 'SlicerStyleDark2' }));
  });

  it('la lista de elementos con casillas: elegir con el teclado; todos = sin filtro; ninguno avisa', async () => {
    const save = vi.fn();
    const onClose = vi.fn();
    wrap(<SlicerItemsDialog slicer={slicer()} data={DATA} save={save} onClose={onClose} />);
    expect(screen.getByRole('checkbox', { name: 'Norte' })).toBeChecked();
    expect(screen.getByRole('checkbox', { name: 'Este (sin datos con los demás filtros)' })).not.toBeChecked();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Sur' }));
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(save).toHaveBeenLastCalledWith(['Norte', 'Sur']);
    expect(onClose).toHaveBeenCalled();
  });

  it('la lista de elementos: (Seleccionar todo) quita el filtro y sin ninguno no deja aceptar', async () => {
    const save = vi.fn();
    wrap(<SlicerItemsDialog slicer={slicer()} data={DATA} save={save} onClose={vi.fn()} />);
    const all = screen.getByRole('checkbox', { name: '(Seleccionar todo)' });
    fireEvent.click(all);
    fireEvent.click(all);
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Elige al menos un elemento.');
    fireEvent.click(all);
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(save).toHaveBeenCalledWith(null);
  });
});
