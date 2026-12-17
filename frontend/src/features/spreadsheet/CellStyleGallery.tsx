import type { CSSProperties } from 'react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import { galleryKeys } from './TableDialogs';
import { accentParts, CELL_STYLE_GROUPS, cellStylesIn, type CellStyleDef } from './model/cellStyles';
import { autoTextColor, readableOn, SCREEN_PAGE } from './model/color';
import { formatValue } from './model/numfmt';
import type { TablePaint } from './model/tables';
import type { BorderSide, WorkbookSettings } from './model/types';

/** El nombre de un estilo de celda en pantalla: «Bueno», «20% - Énfasis3», «Millares [0]»… */
export function useCellStyleName(): (name: string) => string {
  const { t } = usePreferences();
  const s = t.sheets.cellStyles;
  return (name) => {
    const accent = accentParts(name);
    if (accent) {
      const label = interpolate(s.accent, { n: accent[1] });
      return accent[0] ? `${accent[0]} - ${label}` : label;
    }
    return s.names[name] ?? name;
  };
}

const LINE: Record<BorderSide['s'], string> = { thin: '1px solid', medium: '2px solid', thick: '3px solid', dashed: '1px dashed', dotted: '1px dotted', double: '3px double' };

/** Cómo se ve la muestra: el nombre del estilo con su fuente, su relleno y sus bordes, sobre el fondo de la hoja. */
export function swatchCss(def: CellStyleDef, paint: TablePaint): CSSProperties {
  const look = def.look;
  const css: CSSProperties = {};
  if (look.bg) css.background = look.bg;
  if (look.fc) css.color = paint === 'screen' && !look.bg ? readableOn(look.fc, SCREEN_PAGE) : look.fc;
  else if (look.bg) css.color = autoTextColor(look.bg);
  if (look.b) css.fontWeight = 700;
  if (look.i) css.fontStyle = 'italic';
  if (look.fs) css.fontSize = `${Math.round(look.fs * 1.1)}px`;
  for (const [side, prop] of [['bt', 'borderTop'], ['bb', 'borderBottom'], ['bl', 'borderLeft'], ['br', 'borderRight']] as const) {
    const b = look[side];
    if (b) css[prop] = `${LINE[b.s]} ${b.c}`;
  }
  return css;
}

const DEFAULT_SETTINGS: Pick<WorkbookSettings, 'locale' | 'decimal'> = { locale: 'es-MX', decimal: '.' };

/** El texto de muestra: «Abc», o un número con el formato del estilo (los de formato de número). */
export function sampleText(def: CellStyleDef, settings: Pick<WorkbookSettings, 'locale' | 'decimal'> = DEFAULT_SETTINGS): string {
  const nf = def.look.nf;
  if (!nf) return 'Abc';
  return formatValue({ t: 'n', v: nf.includes('%') ? 0.25 : 1234.5 }, nf, settings).trim();
}

/**
 * Inicio → Estilos de celda: la galería de Excel (bueno, malo y neutral; datos y modelo; títulos y encabezados;
 * temáticos; formato de número). El estilo elegido se aplica a las celdas seleccionadas y cambia solo las partes del
 * formato que incluye. `current` es el de la celda activa (resaltado como en Excel).
 *
 * Cada muestra se dibuja con los colores exactos del estilo (algunos de Excel, como el blanco sobre «Énfasis4», casi
 * no se leen): es decorativa y el nombre va debajo, siempre legible.
 */
export function CellStyleGallery({ current, settings, onPick, onClose }: {
  current: string; settings?: Pick<WorkbookSettings, 'locale' | 'decimal'>; onPick: (name: string) => void; onClose: () => void;
}) {
  const { t, theme } = usePreferences();
  const s = t.sheets.cellStyles;
  const label = useCellStyleName();
  const paint: TablePaint = theme === 'light' ? 'paper' : 'screen';
  return (
    <Modal title={s.title} onClose={onClose} wide>
      <p className="rc-field__hint">{s.hint}</p>
      <div className="rc-tstyle-gallery" onKeyDown={galleryKeys}>
        {CELL_STYLE_GROUPS.map((g) => (
          <section key={g} aria-label={s.groups[g]}>
            <h3 className="rc-tstyle-gallery__title">{s.groups[g]}</h3>
            <div className="rc-tstyle-gallery__grid rc-cstyle-gallery__grid" role="group" aria-label={s.groups[g]}>
              {cellStylesIn(g).map((def) => {
                const on = def.name === current;
                const name = label(def.name);
                return (
                  <button key={def.name} type="button" data-style={def.name} className={`rc-tstyle-pick rc-cstyle-pick${on ? ' is-on' : ''}`}
                    aria-pressed={on} title={name} onClick={() => onPick(def.name)}>
                    <span className="rc-cstyle" style={swatchCss(def, paint)} data-sample={sampleText(def, settings)} aria-hidden="true" />
                    <span className="rc-cstyle-pick__name">{name}</span>
                  </button>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    </Modal>
  );
}
