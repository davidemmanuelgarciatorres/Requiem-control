import { useState, type KeyboardEvent, type ReactNode, type RefObject } from 'react';
import { acceptSuggestion, activeFunction, findFunction, fragmentAt, suggestions, toggleRefAt, type FunctionInfo } from './model/formula';
import { nameSuggestions } from './model/names';
import type { DefinedName } from './model/types';
import { rememberFunction } from './useFunctions';

type Field = HTMLInputElement | HTMLTextAreaElement;
type Suggestion = { kind: 'fn'; fn: FunctionInfo } | { kind: 'name'; name: DefinedName };

/**
 * Ayuda al escribir una fórmula (en la celda o en la barra de fórmulas): sugiere nombres definidos y funciones mientras se escribe
 * (flechas para elegir, Tab o Enter para usar, Escape para cerrar), muestra la sintaxis de la función en la que está
 * el cursor y F4 cambia la referencia entre relativa y absoluta.
 */
export function useFormulaAssist(o: {
  value: string; onChange: (v: string) => void; fns: FunctionInfo[]; lang: 'es' | 'en'; field: RefObject<Field | null>; listId: string; label: string;
  /** Nombres definidos que valen en la hoja (se sugieren antes que las funciones). */
  names?: DefinedName[];
}) {
  const [caret, setCaret] = useState(o.value.length);
  const [active, setActive] = useState(0);
  const [dismissed, setDismissed] = useState<string | null>(null);
  // Solo el campo que tiene el foco muestra la ayuda (la celda y la barra de fórmulas editan el mismo texto).
  const [focused, setFocused] = useState(false);
  const frag = fragmentAt(o.value, Math.min(caret, o.value.length));
  const items: Suggestion[] = frag && dismissed !== o.value
    ? [
      ...nameSuggestions(o.names ?? [], frag.word).map((name) => ({ kind: 'name' as const, name })),
      ...suggestions(o.fns, frag.word, o.lang).map((fn) => ({ kind: 'fn' as const, fn })),
    ].slice(0, 8)
    : [];
  const current = Math.min(active, Math.max(0, items.length - 1));
  const fnName = activeFunction(o.value, Math.min(caret, o.value.length));
  const fn = fnName ? findFunction(o.fns, fnName) : undefined;

  const sync = () => setCaret(o.field.current?.selectionStart ?? o.value.length);
  const place = (text: string, pos: number) => {
    o.onChange(text);
    setCaret(pos);
    requestAnimationFrame(() => o.field.current?.setSelectionRange(pos, pos));
  };
  const accept = (item: Suggestion) => {
    if (!frag) return;
    let r: { text: string; caret: number };
    if (item.kind === 'name') r = acceptSuggestion(o.value, frag, item.name.name, false);
    else {
      r = acceptSuggestion(o.value, frag, o.lang === 'es' ? item.fn.es : item.fn.name);
      rememberFunction(item.fn.name);
    }
    setActive(0);
    place(r.text, r.caret);
  };

  /** Devuelve true si la tecla fue para la ayuda (y no debe hacer nada más). */
  const onKeyDown = (e: KeyboardEvent<Field>): boolean => {
    if (e.key === 'F4') {
      const r = toggleRefAt(o.value, e.currentTarget.selectionStart ?? o.value.length);
      e.preventDefault();
      if (r) place(r.text, r.caret);
      return true;
    }
    if (!items.length) return false;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((current + (e.key === 'ArrowDown' ? 1 : items.length - 1)) % items.length);
      return true;
    }
    if (e.key === 'Tab' || e.key === 'Enter') {
      e.preventDefault();
      const f = items[current];
      if (f) accept(f);
      return true;
    }
    if (e.key === 'Escape') {
      e.preventDefault();
      setDismissed(o.value);
      return true;
    }
    return false;
  };

  const optionId = (i: number) => `${o.listId}-${i}`;
  const panel: ReactNode = focused && (items.length || fn) ? (
    <div className="rc-fx-assist" onPointerDown={(e) => e.preventDefault()}>
      {items.length > 0 && (
        <ul id={o.listId} role="listbox" aria-label={o.label} className="rc-fx-assist__list">
          {items.map((item, i) => (
            <li key={item.kind === 'fn' ? item.fn.name : `name:${item.name.scope ?? ''}|${item.name.name}`} id={optionId(i)} role="option"
              aria-selected={i === current} className={`${i === current ? 'is-on' : ''}${item.kind === 'name' ? ' is-name' : ''}`.trim() || undefined}
              onClick={() => accept(item)}>
              {item.kind === 'fn' ? (
                <>
                  <b>{o.lang === 'es' ? item.fn.es : item.fn.name}</b>
                  <span>{item.fn.description[o.lang]}</span>
                </>
              ) : (
                <>
                  <b>{item.name.name}</b>
                  <span>{item.name.comment || item.name.formula}</span>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {fn && !items.length && (
        <p className="rc-fx-assist__syntax">
          <b>{o.lang === 'es' ? fn.es : fn.name}</b>({fn.args[o.lang]})<span> — {fn.description[o.lang]}</span>
        </p>
      )}
    </div>
  ) : null;

  return {
    onKeyDown, sync, panel,
    onFocus: () => {
      setFocused(true);
      sync();
    },
    onBlur: () => setFocused(false),
    // Atributos válidos para un cuadro de texto (role=textbox): sin aria-expanded, que axe no permite ahí.
    a11y: focused && items.length
      ? { 'aria-autocomplete': 'list' as const, 'aria-controls': o.listId, 'aria-activedescendant': optionId(current) }
      : { 'aria-autocomplete': 'list' as const },
  };
}
