/**
 * Dibuja una segmentación de datos: su encabezado (título, «Selección múltiple» y «Borrar filtro») y un botón por
 * elemento, con los colores de su estilo; los elegidos resaltados y los que no tienen datos con los demás filtros,
 * atenuados y al final (como Excel). Va dentro de la capa de objetos, oculta para los lectores de pantalla: con el
 * teclado se usa la pestaña «Segmentación» (su lista de elementos es un cuadro con casillas).
 */
import type { CSSProperties, PointerEvent } from 'react';
import { FilterX, ListChecks } from 'lucide-react';
import type { SlicerDrawing } from './model/drawings';
import { slicerColors, type SlicerData } from './model/slicers';

export type SlicerText = { clear: string; multi: string; missingTarget: string; missingField: string; failed: string; empty: string };

/** Lo que hace falta para dibujar y usar las segmentaciones: sus botones (del servidor), cuáles están en «Selección
 * múltiple» y qué pasa al hacer clic. */
export type SlicerCtx = {
  data: Readonly<Record<string, SlicerData>>;
  text: SlicerText;
  multi: ReadonlySet<string>;
  readOnly: boolean;
  pick: (o: SlicerDrawing, key: string, multi: boolean) => void;
  clear: (o: SlicerDrawing) => void;
  toggleMulti: (o: SlicerDrawing) => void;
};

const HEAD = 30;
const ITEM = 26;
const GAP = 4;
const PAD = 6;

/** Se dibuja con su tamaño al 100 % y se escala a `width` × `height` (el zoom de la hoja o la miniatura del panel). */
export function SlicerView({ slicer: o, width, height, ctx, interactive = false }: {
  slicer: SlicerDrawing; width: number; height: number; ctx: SlicerCtx; interactive?: boolean;
}) {
  const data = ctx.data[o.id];
  const colors = slicerColors(o.style);
  const live = interactive && !ctx.readOnly;
  const multi = ctx.multi.has(o.id);
  // Un clic en un botón no elige ni mueve el objeto: filtra (el encabezado sí sirve para moverlo).
  const hold = (e: PointerEvent<HTMLElement>) => {
    if (live && e.button === 0) e.stopPropagation();
  };
  const sx = o.w > 0 ? width / o.w : 1;
  const sy = o.h > 0 ? height / o.h : 1;
  const items = data ? [...data.items.filter((x) => x.data), ...data.items.filter((x) => !x.data)] : [];
  const note = !data ? '' : data.missing === 'target' ? ctx.text.missingTarget : data.missing === 'field' ? ctx.text.missingField
    : data.error ? ctx.text.failed : !items.length ? ctx.text.empty : '';
  const box: CSSProperties = {
    width: o.w, height: o.h, transform: sx !== 1 || sy !== 1 ? `scale(${sx}, ${sy})` : undefined,
    background: colors.bg, borderColor: colors.border, padding: PAD,
  };
  return (
    <div className="rc-slicer" style={box} data-slicer={o.id}>
      {o.header && (
        <div className="rc-slicer__head" style={{ height: HEAD, color: colors.head }}>
          <span className="rc-slicer__title">{o.caption || o.field}</span>
          <span className={`rc-slicer__btn${multi ? ' is-on' : ''}`} title={ctx.text.multi} data-action="multi" onPointerDown={hold}
            onClick={(e) => {
              if (!live) return;
              e.stopPropagation();
              ctx.toggleMulti(o);
            }}>
            <ListChecks size={14} aria-hidden="true" />
          </span>
          <span className={`rc-slicer__btn${data?.filtered ? '' : ' is-off'}`} title={ctx.text.clear} data-action="clear" onPointerDown={hold}
            onClick={(e) => {
              if (!live || !data?.filtered) return;
              e.stopPropagation();
              ctx.clear(o);
            }}>
            <FilterX size={14} aria-hidden="true" />
          </span>
        </div>
      )}
      {note ? <div className="rc-slicer__note">{note}</div> : (
        <div className="rc-slicer__items" style={{ gridTemplateColumns: `repeat(${o.cols}, minmax(0, 1fr))`, gap: GAP, gridAutoRows: ITEM }}>
          {items.map((x) => {
            // Sin datos: atenuado (si está elegido, con el borde de los elegidos).
            const look = !x.data ? { ...colors.empty, border: x.selected ? colors.on.border : colors.empty.border } : x.selected ? colors.on : colors.off;
            return (
              <div key={x.key} className={`rc-slicer__item${x.selected ? ' is-on' : ''}${x.data ? '' : ' is-empty'}`} title={x.label} data-key={x.key}
                style={{ background: look.bg, color: look.fg, borderColor: look.border }}
                onPointerDown={hold}
                onClick={(e) => {
                  if (!live) return;
                  e.stopPropagation();
                  ctx.pick(o, x.key, multi || e.ctrlKey || e.metaKey);
                }}>
                {x.label}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
