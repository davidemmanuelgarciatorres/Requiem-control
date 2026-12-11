import type { CSSProperties, ReactNode } from 'react';
import { shrinkScale, textBox } from './measure';
import type { CellStyle } from './model/types';

type Options = {
  /** Clase del texto («rc-cell__text» en la hoja, «rc-print-text» al imprimir); se le suma --turned o --stacked. */
  className: string;
  zoom: number;
  /** Espacio libre de la celda (ya con el zoom), para «Reducir hasta ajustar». */
  room: { w: number; h: number };
  style?: CSSProperties;
};

/**
 * El texto de una celda con su formato de texto: subíndice o superíndice, girado (la caja que ocupa ya girado se
 * alinea en la celda, como en Excel), vertical (letras una debajo de otra) y reducido hasta que quepa.
 */
export function cellText(text: string, s: CellStyle | null | undefined, o: Options): ReactNode {
  const content = s?.ts === 'super' ? <sup>{text}</sup> : s?.ts === 'sub' ? <sub>{text}</sub> : text;
  const k = shrinkScale(text, s, o.room, o.zoom);
  const fontSize = k < 1 ? `${(k * 100).toFixed(2)}%` : undefined;
  if (s?.vt) {
    return <span className={`${o.className} ${o.className}--stacked`} style={{ ...o.style, fontSize }}>{content}</span>;
  }
  if (s?.rot) {
    const box = textBox(text, s);
    return (
      <span className={`${o.className} ${o.className}--turned`}
        style={{ ...o.style, fontSize, width: Math.ceil(box.w * o.zoom * k), height: Math.ceil(box.h * o.zoom * k) }}>
        <span className="rc-turned" style={{ transform: `translate(-50%, -50%) rotate(${-s.rot}deg)`, textAlign: s.ha === 'right' ? 'right' : s.ha === 'center' ? 'center' : 'left' }}>
          {content}
        </span>
      </span>
    );
  }
  return <span className={o.className} style={fontSize ? { ...o.style, fontSize } : o.style}>{content}</span>;
}
