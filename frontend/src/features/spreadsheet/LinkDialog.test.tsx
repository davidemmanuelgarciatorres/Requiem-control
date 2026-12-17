import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { PreferencesProvider } from '../../app/preferences';
import { ApiError } from '../../lib/api';
import LinkDialog, { draftFrom, type LinkDraft } from './LinkDialog';
import { linkAddress, linkLabel, mailto, placeTarget, safeHref } from './model/links';
import type { DefinedName, SheetMeta } from './model/types';

const sheet = (id: string, name: string, hidden = false): SheetMeta => ({
  id, name, position: 0, color: null, hidden, row_count: 1000, col_count: 26, frozen_rows: 0, frozen_cols: 0,
  col_widths: {}, row_heights: {}, hidden_rows: [], hidden_cols: [], merges: [],
});
const SHEETS = [sheet('s1', 'Ventas'), sheet('s2', "Hoja de O'Neil")];
const NAMES: DefinedName[] = [{ name: 'Pagos', formula: '=Ventas!$B$2:$C$9', scope: null, comment: '' }];

describe('hipervínculos: direcciones (las mismas reglas que el servidor)', () => {
  it.each([
    ['https://ejemplo.com/a b', 'https://ejemplo.com/a%20b'],
    ['HTTP://ejemplo.com', 'http://ejemplo.com'],
    ['www.ejemplo.com/precios?x=1', 'https://www.ejemplo.com/precios?x=1'],
    ['ejemplo.com.mx', 'https://ejemplo.com.mx'],
    ['ana@ejemplo.com', 'mailto:ana@ejemplo.com'],
    ['mailto:ana@ejemplo.com?subject=Hola', 'mailto:ana@ejemplo.com?subject=Hola'],
    ['tel:+525512345678', 'tel:+525512345678'],
    ['ftp://archivos.ejemplo.com', 'ftp://archivos.ejemplo.com'],
    ['javascript:alert(1)', null],
    ['vbscript:x', null],
    ['http:ejemplo.com', null],
    ['ejemplo', null],
    ['C:\\datos\\libro.xlsx', null],
    ['\\\\servidor\\carpeta', null],
    ['https://a.mx/\nb', null],
  ])('%s → %s', (raw, saved) => {
    expect(linkAddress(raw)).toBe(saved);
  });

  it('only opens what passes the rules again, and writes emails with their subject', () => {
    expect(safeHref({ u: 'https://ejemplo.com' })).toBe('https://ejemplo.com');
    expect(safeHref({ u: 'javascript:alert(1)' })).toBeNull();
    expect(safeHref({ u: 'www.ejemplo.com' })).toBeNull(); // sin normalizar: no se abre tal cual
    expect(safeHref({ l: 'Ventas!A1' })).toBeNull();
    expect(mailto(' ana@ejemplo.com ', 'Pedido 12 & más')).toBe('mailto:ana@ejemplo.com?subject=Pedido%2012%20%26%20m%C3%A1s');
    expect(mailto('mailto:ana@ejemplo.com', '')).toBe('mailto:ana@ejemplo.com');
    expect(mailto('ana', '')).toBeNull();
    expect(linkLabel({ u: 'mailto:ana@ejemplo.com' })).toBe('ana@ejemplo.com');
    expect(linkLabel({ l: "'Hoja de O''Neil'!B3" })).toBe("'Hoja de O''Neil'!B3");
  });

  it('finds the place a link points to: a sheet and cell, a cell here or a defined name', () => {
    const [ventas, oneil] = SHEETS as [SheetMeta, SheetMeta];
    expect(placeTarget("'Hoja de O''Neil'!B3:c4", SHEETS, NAMES, ventas)).toEqual({ sheet: oneil, rect: { r0: 2, c0: 1, r1: 3, c1: 2 } });
    expect(placeTarget('#$D$7', SHEETS, NAMES, oneil)).toEqual({ sheet: oneil, rect: { r0: 6, c0: 3, r1: 6, c1: 3 } });
    expect(placeTarget('pagos', SHEETS, NAMES, oneil)).toEqual({ sheet: ventas, rect: { r0: 1, c0: 1, r1: 8, c1: 2 } });
    expect(placeTarget('Borrada!A1', SHEETS, NAMES, ventas)).toBeNull();
    expect(placeTarget('Nada', SHEETS, NAMES, ventas)).toBeNull();
  });

  it('opens the dialog with what the cell already has', () => {
    const [ventas, oneil] = SHEETS as [SheetMeta, SheetMeta];
    expect(draftFrom({ u: 'https://n.mx', t: 'Ver' }, 'Sitio', SHEETS, ventas, NAMES)).toMatchObject({ kind: 'web', address: 'https://n.mx', tip: 'Ver', text: 'Sitio', editing: true });
    expect(draftFrom({ u: 'mailto:ana@ejemplo.com?subject=Hola%20t%C3%BA' }, null, SHEETS, ventas, NAMES))
      .toMatchObject({ kind: 'email', email: 'ana@ejemplo.com', subject: 'Hola tú', text: null });
    expect(draftFrom({ l: "'Hoja de O''Neil'!B3" }, '', SHEETS, ventas, NAMES)).toMatchObject({ kind: 'place', sheet: oneil.id, ref: 'B3' });
    expect(draftFrom({ l: 'Pagos' }, '', SHEETS, ventas, NAMES)).toMatchObject({ kind: 'place', sheet: '', name: 'Pagos' });
    expect(draftFrom(undefined, 'Hola', SHEETS, ventas, NAMES)).toMatchObject({ kind: 'web', address: '', editing: false, sheet: ventas.id, ref: 'A1' });
  });
});

describe('cuadro «Insertar hipervínculo»', () => {
  const open = (initial: LinkDraft, save = vi.fn().mockResolvedValue(undefined), lang: 'es' | 'en' = 'es') => {
    const onClose = vi.fn();
    const remove = vi.fn();
    render(
      <PreferencesProvider initialLang={lang}>
        <LinkDialog initial={initial} sheets={SHEETS} current={SHEETS[0]!} names={NAMES} save={save} remove={remove} onClose={onClose}
          describeError={(e) => (e instanceof Error ? e.message : 'error')} />
      </PreferencesProvider>,
    );
    return { save, onClose, remove };
  };
  const blank = (text: string | null) => draftFrom(undefined, text, SHEETS, SHEETS[0]!, NAMES);

  it('inserts a web page: an empty cell shows the address; www gets https', async () => {
    const { save, onClose } = open(blank(''));
    expect(screen.getByRole('dialog', { name: 'Insertar hipervínculo' })).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Dirección'), { target: { value: 'www.ejemplo.com' } });
    fireEvent.change(screen.getByLabelText('Información en pantalla'), { target: { value: '  Abrir el sitio ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(save).toHaveBeenCalledWith({ u: 'https://www.ejemplo.com', t: 'Abrir el sitio' }, 'www.ejemplo.com'));
    expect(onClose).toHaveBeenCalled();
    expect(screen.queryByRole('button', { name: 'Quitar vínculo' })).toBeNull();
  });

  it('keeps the text when it did not change, and refuses unsafe addresses', async () => {
    const { save } = open(blank('Ventas de enero'));
    fireEvent.change(screen.getByLabelText('Dirección'), { target: { value: 'javascript:alert(1)' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('no se puede abrir de forma segura');
    expect(screen.getByLabelText('Dirección')).toHaveAttribute('aria-invalid', 'true');
    expect(save).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText('Dirección'), { target: { value: 'https://ejemplo.com/enero' } });
    expect(screen.queryByRole('alert')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(save).toHaveBeenCalledWith({ u: 'https://ejemplo.com/enero' }, null));
  });

  it('links to a place in this workbook: a sheet and its cell, or a defined name', async () => {
    const { save } = open(blank('Ir'));
    fireEvent.click(screen.getByRole('radio', { name: 'Lugar de este libro' }));
    fireEvent.change(screen.getByLabelText('Hoja o nombre definido'), { target: { value: 's:s2' } });
    fireEvent.change(screen.getByLabelText('Referencia de celda'), { target: { value: 'zzz9' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('no existe en este libro');
    fireEvent.change(screen.getByLabelText('Referencia de celda'), { target: { value: 'b3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(save).toHaveBeenLastCalledWith({ l: "'Hoja de O''Neil'!B3" }, null));
  });

  it('a defined name needs no cell reference', async () => {
    const { save } = open(blank('Ir'));
    fireEvent.click(screen.getByRole('radio', { name: 'Lugar de este libro' }));
    fireEvent.change(screen.getByLabelText('Hoja o nombre definido'), { target: { value: 'n:Pagos' } });
    expect(screen.getByLabelText('Referencia de celda')).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(save).toHaveBeenCalledWith({ l: 'Pagos' }, null));
  });

  it('writes an email with its subject; several cells keep their own text', async () => {
    const { save } = open(blank(null));
    expect(screen.getByLabelText('Texto que se muestra')).toBeDisabled();
    expect(screen.getByText('Cada celda conserva su texto.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', { name: 'Correo electrónico' }));
    fireEvent.change(screen.getByLabelText('Dirección de correo'), { target: { value: 'ana' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('correo válido');
    fireEvent.change(screen.getByLabelText('Dirección de correo'), { target: { value: 'ana@ejemplo.com' } });
    fireEvent.change(screen.getByLabelText('Asunto'), { target: { value: 'Pedido' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    await waitFor(() => expect(save).toHaveBeenCalledWith({ u: 'mailto:ana@ejemplo.com?subject=Pedido' }, null));
  });

  it('a formula keeps its result as the text', () => {
    open({ ...blank(null), formula: '1,250.00' });
    expect(screen.getByLabelText('Texto que se muestra')).toHaveValue('1,250.00');
    expect(screen.getByLabelText('Texto que se muestra')).toBeDisabled();
    expect(screen.getByText('La celda tiene una fórmula: muestra su resultado.')).toBeInTheDocument();
  });

  it('edits or removes the link the cell has, and shows server errors', async () => {
    const save = vi.fn().mockRejectedValue(new ApiError(422, 'sheet.link_text', 'Ese texto solo se puede poner en una celda.'));
    const { remove, onClose } = open(draftFrom({ u: 'https://n.mx', t: 'Ver' }, 'Sitio', SHEETS, SHEETS[0]!, NAMES), save);
    expect(screen.getByRole('dialog', { name: 'Modificar hipervínculo' })).toBeInTheDocument();
    expect(screen.getByLabelText('Dirección')).toHaveValue('https://n.mx');
    fireEvent.click(screen.getByRole('button', { name: 'Aceptar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Ese texto solo se puede poner en una celda.');
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Quitar vínculo' }));
    expect(remove).toHaveBeenCalledTimes(1);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('speaks English', () => {
    open(blank(''), undefined, 'en');
    expect(screen.getByRole('dialog', { name: 'Insert hyperlink' })).toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Place in this workbook' })).toBeInTheDocument();
    expect(screen.getByLabelText('ScreenTip')).toBeInTheDocument();
  });
});
