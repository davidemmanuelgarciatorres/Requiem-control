import { describe, expect, it } from 'vitest';
import { codesToLabels, fullSetup, labelsToCodes, paginate, paperSize, parseSpan, printRange, renderCodes, spanText, type CodeLabels } from './print';

const width = (c: number) => (c === 20 ? 0 : 100); // la columna U está oculta
const height = () => 24;
const rows = (p: { rows: [number, number] }[]) => p.map((x) => x.rows);
const cols = (p: { cols: [number, number] }[]) => p.map((x) => x.cols);

describe('printing', () => {
  it('fills the defaults and knows the paper', () => {
    const s = fullSetup({ orientation: 'landscape', margins: { top: 1 } as never });
    expect(s.paper).toBe('letter');
    expect(s.margins).toEqual({ top: 1, bottom: 0.75, left: 0.7, right: 0.7, header: 0.3, footer: 0.3 });
    expect(paperSize(s)).toEqual({ w: 11, h: 8.5 });
    expect(printRange(s, [9, 3])).toEqual({ r0: 0, c0: 0, r1: 9, c1: 3 });
    expect(printRange(fullSetup({ print_area: [2, 1, 5, 4] }), [99, 99])).toEqual({ r0: 2, c0: 1, r1: 5, c1: 4 });
    expect(printRange(fullSetup({}), null)).toBeNull();
  });

  it('splits the sheet like Excel: down, then across', () => {
    // Carta vertical con márgenes normales: 681.6 × 912 px → 6 columnas de 100 px y 38 filas de 24 px por página.
    const p = paginate(fullSetup({}), { r0: 0, c0: 0, r1: 99, c1: 9 }, width, height);
    expect(p.scale).toBe(1);
    expect(rows(p.pages)).toEqual([[0, 37], [38, 75], [76, 99], [0, 37], [38, 75], [76, 99]]);
    expect(cols(p.pages)).toEqual([[0, 5], [0, 5], [0, 5], [6, 9], [6, 9], [6, 9]]);
    // Horizontal: 9 columnas y 28 filas por página.
    const land = paginate(fullSetup({ orientation: 'landscape' }), { r0: 0, c0: 0, r1: 99, c1: 9 }, width, height);
    expect(cols(land.pages).slice(0, 1)).toEqual([[0, 8]]);
    expect(rows(land.pages).slice(0, 2)).toEqual([[0, 27], [28, 55]]);
    // Una columna oculta no ocupa lugar.
    const hidden = paginate(fullSetup({}), { r0: 0, c0: 15, r1: 0, c1: 21 }, width, height);
    expect(cols(hidden.pages)).toEqual([[15, 21]]);
  });

  it('fits to one page wide, honors manual breaks and repeats titles', () => {
    const fit = paginate(fullSetup({ fit: true, fit_width: 1, fit_height: 0 }), { r0: 0, c0: 0, r1: 99, c1: 9 }, width, height);
    expect(fit.scale).toBeCloseTo(0.6816, 4);
    expect(cols(fit.pages)).toEqual([[0, 9], [0, 9]]);
    expect(rows(fit.pages)).toEqual([[0, 54], [55, 99]]); // filas de 16.36 px: caben 55 en 912 px
    const one = paginate(fullSetup({ fit: true, fit_width: 1, fit_height: 1 }), { r0: 0, c0: 0, r1: 99, c1: 9 }, width, height);
    expect(one.pages).toHaveLength(1);
    expect(paginate(fullSetup({ fit: true }), { r0: 0, c0: 0, r1: 3, c1: 1 }, width, height).scale).toBe(1); // nunca agranda
    const breaks = paginate(fullSetup({ row_breaks: [10] }), { r0: 0, c0: 0, r1: 40, c1: 2 }, width, height);
    expect(rows(breaks.pages)).toEqual([[0, 9], [10, 40]]);
    const titled = paginate(fullSetup({ title_rows: [0, 0] }), { r0: 0, c0: 0, r1: 99, c1: 2 }, width, height);
    expect(titled.titleRows).toEqual([0]);
    expect(rows(titled.pages)).toEqual([[0, 37], [38, 74], [75, 99]]); // desde la 2.ª página se repite la fila 1
  });

  it('resolves header and footer codes', () => {
    const ctx = { page: 2, pages: 5, date: '02/12/2026', time: '10:30', sheet: 'Ventas', book: 'Cierre' };
    expect(renderCodes('Página &P de &N', ctx)).toBe('Página 2 de 5');
    expect(renderCodes('&A · &F · &D &T', ctx)).toBe('Ventas · Cierre · 02/12/2026 10:30');
    expect(renderCodes('Tom && Jerry', ctx)).toBe('Tom & Jerry');
    expect(renderCodes('&"Arial,Bold"&14Ventas&B', ctx)).toBe('Ventas'); // códigos de fuente: no se muestran
    const labels: CodeLabels = { page: 'Página', pages: 'Páginas', date: 'Fecha', time: 'Hora', sheet: 'Hoja', book: 'Libro' };
    const shown = codesToLabels('Página &P de &N && más', labels);
    expect(shown).toBe('Página &[Página] de &[Páginas] & más');
    expect(labelsToCodes(shown, labels)).toBe('Página &P de &N && más');
    expect(labelsToCodes('&[Otro] y &[hoja]', labels)).toBe('&&[Otro] y &A');
  });

  it('reads print titles typed by a person', () => {
    expect(parseSpan('1:2', 'rows')).toEqual([0, 1]);
    expect(parseSpan('$3', 'rows')).toEqual([2, 2]);
    expect(parseSpan('B:a', 'cols')).toEqual([0, 1]);
    expect(parseSpan('A1', 'rows')).toBeNull();
    expect(parseSpan('1:2', 'cols')).toBeNull();
    expect(spanText([0, 1], 'rows')).toBe('1:2');
    expect(spanText([0, 27], 'cols')).toBe('A:AB');
  });
});
