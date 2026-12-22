import { useCallback, useEffect, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { Skeleton } from '../../components/ui/States';
import { sheetsApi } from './api';
import { Modal } from './Chrome';
import { a1 } from './model/a1';
import type { A11yCode, A11yIssue, A11yReport } from './model/types';

const SEVERITIES = ['error', 'warning', 'tip'] as const;

/** Dónde está el caso: la hoja y la celda o el rango (y el nombre del objeto o de la tabla). */
export function issuePlace(x: A11yIssue): string {
  const cell = x.r === undefined || x.c === undefined ? ''
    : x.r1 !== undefined && x.c1 !== undefined && (x.r1 !== x.r || x.c1 !== x.c) ? `${a1(x.r, x.c)}:${a1(x.r1, x.c1)}` : a1(x.r, x.c);
  return [x.sheet_name, cell, x.name].filter(Boolean).join(' · ');
}

/** Revisar → Comprobar accesibilidad, como el comprobador de Excel: errores, advertencias y sugerencias de todo el
 * libro, agrupados por clase con por qué importa y cómo arreglarlo, e «Ir» a cada caso. Solo informa: nada cambia. */
export function AccessibilityDialog({ workbookId, onGo, onClose }: {
  workbookId: string;
  onGo: (x: A11yIssue) => void;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.a11y;
  const [report, setReport] = useState<A11yReport | null>(null);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => {
    sheetsApi.accessibility(workbookId).then((r) => { setReport(r); setFailed(false); }, () => setFailed(true));
  }, [workbookId]);
  useEffect(load, [load]);

  const groups = (sev: (typeof SEVERITIES)[number]) => {
    const by = new Map<A11yCode, A11yIssue[]>();
    for (const x of report?.issues ?? []) if (x.severity === sev) by.set(x.code, [...(by.get(x.code) ?? []), x]);
    return [...by.entries()];
  };

  return (
    <Modal title={s.title} onClose={onClose} wide>
      {!report && !failed && <Skeleton height={120} />}
      {failed && <p className="rc-form__error" role="alert">{s.failed}</p>}
      {report && report.issues.length === 0 && <p role="status">{s.none}</p>}
      {report && report.issues.length > 0 && (
        <div className="rc-sheet-a11y">
          <p role="status" className="rc-sheet-a11y__summary">
            {SEVERITIES.map((k) => `${s[k]}: ${report.counts[k]}`).join(' · ')}
          </p>
          {report.truncated && <p className="rc-sheet-a11y__hint">{s.truncated}</p>}
          {SEVERITIES.map((sev) => {
            const list = groups(sev);
            if (!list.length) return null;
            return (
              <section key={sev} className="rc-sheet-a11y__group" aria-label={s[sev]}>
                <h3 className={`rc-sheet-a11y__head is-${sev}`}>{s[sev]}</h3>
                {list.map(([code, items]) => (
                  <details key={code} className="rc-sheet-a11y__kind" open={sev === 'error'}>
                    <summary>{s.codes[code].title} ({items.length})</summary>
                    <p className="rc-sheet-a11y__why">{s.codes[code].why}</p>
                    <ul className="rc-list">
                      {items.map((x, i) => (
                        <li key={i} className="rc-list__item">
                          <span className="rc-list__main"><span className="rc-list__title">{issuePlace(x)}</span></span>
                          {(x.r !== undefined || x.code === 'sheet_name') && (
                            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" aria-label={`${s.go}: ${issuePlace(x)}`}
                              onClick={() => onGo(x)}>{s.go}</button>
                          )}
                        </li>
                      ))}
                    </ul>
                  </details>
                ))}
              </section>
            );
          })}
        </div>
      )}
      <div className="rc-row">
        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => { setReport(null); load(); }}>{s.recheck}</button>
      </div>
    </Modal>
  );
}
