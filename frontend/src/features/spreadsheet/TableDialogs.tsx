import { useId, useState, type CSSProperties, type FormEvent, type KeyboardEvent } from 'react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import { absRange, parseTableRange, styleParts, TABLE_STYLE_GROUPS, tableLook, type Table } from './model/tables';
import type { Rect } from './model/types';

/** Las opciones de estilo con las que se dibujan las muestras (las de la tabla, si la celda activa está en una). */
export type PreviewOptions = Pick<Table, 'header' | 'totals' | 'banded_rows' | 'banded_cols' | 'first_col' | 'last_col'>;
export const NEW_TABLE_OPTIONS: PreviewOptions = { header: true, totals: false, banded_rows: true, banded_cols: false, first_col: false, last_col: false };

/** El nombre de un estilo en pantalla: «Estilo de tabla medio 2» (null = «Ninguno»). */
export function useStyleName(): (style: string | null) => string {
  const { t } = usePreferences();
  const s = t.sheets.tables;
  return (style) => {
    const parts = style ? styleParts(style) : null;
    return parts ? interpolate(s.styleNames[parts[0]], { n: parts[1] }) : style ?? s.none;
  };
}

const SIZE = 5;

/** Una tabla en miniatura (5 × 5) con el estilo, como las de la galería de Excel. */
export function TableStylePreview({ style, options }: { style: string | null; options: PreviewOptions }) {
  const paint = usePreferences().theme === 'light' ? 'paper' : 'screen';
  const { header, totals, banded_rows, banded_cols, first_col, last_col } = options;
  const table: Table = {
    id: '', name: '', range: [0, 0, SIZE - 1, SIZE - 1], style, filter_button: false, columns: [],
    header, totals, banded_rows, banded_cols, first_col, last_col,
  };
  const cells = [];
  for (let r = 0; r < SIZE; r++) {
    for (let c = 0; c < SIZE; c++) {
      const look = tableLook(table, r, c, { paint });
      // En miniatura todas las líneas miden 1 px (una doble o gruesa taparía la celda).
      const css: CSSProperties = { background: look?.bg };
      if (look?.bt) css.borderTop = `1px solid ${look.bt.c}`;
      if (look?.bb) css.borderBottom = `1px solid ${look.bb.c}`;
      if (look?.bl) css.borderLeft = `1px solid ${look.bl.c}`;
      if (look?.br) css.borderRight = `1px solid ${look.br.c}`;
      cells.push(<span key={`${r}:${c}`} style={css} />);
    }
  }
  return <span className={`rc-tstyle${style ? '' : ' rc-tstyle--none'}`} aria-hidden="true">{cells}</span>;
}

/** Flechas, Inicio y Fin recorren las muestras (arriba y abajo, una fila de la cuadrícula). */
export function galleryKeys(e: KeyboardEvent<HTMLDivElement>) {
  const items = [...e.currentTarget.querySelectorAll<HTMLButtonElement>('button[data-style]')];
  const i = items.indexOf(document.activeElement as HTMLButtonElement);
  if (i < 0) return;
  const top = items[i]!.offsetTop;
  const perRow = Math.max(1, items.filter((b) => b.offsetTop === top).length);
  const to: Record<string, number> = { ArrowRight: i + 1, ArrowLeft: i - 1, ArrowDown: i + perRow, ArrowUp: i - perRow, Home: 0, End: items.length - 1 };
  const next = to[e.key];
  if (next === undefined) return;
  e.preventDefault();
  items[Math.max(0, Math.min(items.length - 1, next))]?.focus();
}

/**
 * Inicio → Dar formato como tabla: la galería de estilos de Excel (claros, medios y oscuros). Si la celda activa está
 * en una tabla, el estilo elegido se le aplica; si no, después se pregunta dónde están los datos de la tabla nueva.
 */
export function TableStyleGallery({ table, onPick, onClose }: { table: Table | null; onPick: (style: string | null) => void; onClose: () => void }) {
  const { t } = usePreferences();
  const s = t.sheets.tables;
  const name = useStyleName();
  const options = table ?? NEW_TABLE_OPTIONS;
  const sample = (style: string | null) => {
    const label = name(style);
    const on = !!table && table.style === style;
    return (
      <button key={style ?? 'none'} type="button" data-style={style ?? ''} className={`rc-tstyle-pick${on ? ' is-on' : ''}`} aria-label={label} title={label}
        aria-pressed={table ? on : undefined} onClick={() => onPick(style)}>
        <TableStylePreview style={style} options={options} />
      </button>
    );
  };
  return (
    <Modal title={s.galleryTitle} onClose={onClose} wide>
      <p className="rc-field__hint">{table ? interpolate(s.galleryTable, { name: table.name }) : s.galleryNew}</p>
      <div className="rc-tstyle-gallery" onKeyDown={galleryKeys}>
        {TABLE_STYLE_GROUPS.map((g) => (
          <section key={g.family} aria-label={s.families[g.family]}>
            <h3 className="rc-tstyle-gallery__title">{s.families[g.family]}</h3>
            <div className="rc-tstyle-gallery__grid" role="group" aria-label={s.families[g.family]}>
              {/* Como en Excel, «Ninguno» es la primera muestra de los claros (solo para cambiar el de una tabla). */}
              {g.family === 'light' && table && sample(null)}
              {g.names.map((n) => sample(n))}
            </div>
          </section>
        ))}
      </div>
    </Modal>
  );
}

/** El rango de una tabla, escrito como en Excel («=$A$1:$C$7»), con su error en línea y, si se pide, la casilla de
 * encabezados. */
function TableRangeDialog({ title, label, note, range, header, sheetName, rows, cols, describeError, save, onClose }: {
  title: string;
  label: string;
  note?: string;
  range: Rect;
  /** null: sin la casilla «La tabla tiene encabezados». */
  header: boolean | null;
  sheetName: string;
  rows: number;
  cols: number;
  describeError: (e: unknown) => string;
  save: (range: Rect, header: boolean) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.tables;
  const fieldId = useId();
  const noteId = useId();
  const errorId = useId();
  const [text, setText] = useState(`=${absRange(range)}`);
  const [headers, setHeaders] = useState(header ?? true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    const rect = parseTableRange(text, sheetName, rows, cols);
    if (!rect) return setError(s.invalidRange);
    setBusy(true);
    setError(null);
    try {
      await save(rect, headers);
      onClose();
    } catch (err) {
      setError(describeError(err));
      setBusy(false);
    }
  };
  const described = [note ? noteId : '', error ? errorId : ''].filter(Boolean).join(' ') || undefined;
  return (
    <Modal title={title} onClose={onClose}>
      <form className="rc-form" noValidate onSubmit={(e) => void submit(e)}>
        <label className="rc-field" htmlFor={fieldId}>
          <span className="rc-field__label">{label}</span>
          <input id={fieldId} className="rc-input" value={text} spellCheck={false} autoComplete="off" aria-invalid={!!error || undefined}
            aria-describedby={described} onChange={(e) => { setText(e.target.value); setError(null); }}
            onFocus={(e) => e.currentTarget.select()} />
        </label>
        {note && <p id={noteId} className="rc-field__hint">{note}</p>}
        {header !== null && (
          <label className="rc-sheet-check">
            <input type="checkbox" checked={headers} onChange={(e) => setHeaders(e.target.checked)} />
            {s.hasHeaders}
          </label>
        )}
        {error && <p id={errorId} className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}

type RangeDialogProps = {
  range: Rect;
  sheetName: string;
  rows: number;
  cols: number;
  describeError: (e: unknown) => string;
  onClose: () => void;
};

/**
 * Insertar → Tabla y el segundo paso de «Dar formato como tabla», como el cuadro «Crear tabla» de Excel: el rango (la
 * región de datos de la celda activa, o la selección) y si su primera fila son encabezados (se adivina como Excel).
 */
export function CreateTableDialog({ title, header, save, ...rest }: RangeDialogProps & {
  title: string;
  header: boolean;
  save: (range: Rect, header: boolean) => Promise<void>;
}) {
  const { t } = usePreferences();
  return <TableRangeDialog title={title} label={t.sheets.tables.where} header={header} save={save} {...rest} />;
}

/** Diseño de tabla → Cambiar tamaño de la tabla, como Excel: el rango nuevo, con los encabezados en la misma fila. */
export function ResizeTableDialog({ save, ...rest }: RangeDialogProps & { save: (range: Rect) => Promise<void> }) {
  const { t } = usePreferences();
  const s = t.sheets.tables;
  return <TableRangeDialog title={s.resizeTitle} label={s.resizeWhere} note={s.resizeNote} header={null} save={(range) => save(range)} {...rest} />;
}
