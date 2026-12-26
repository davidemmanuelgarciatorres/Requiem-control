import { useId, useState } from 'react';
import { usePreferences } from '../../app/preferences';
import { interpolate } from '../../lib/format';
import { Modal } from './Chrome';
import { guessDelimiter, parseBreaks, splitDelimited, splitFixed, type ColumnFormat } from './model/textcols';

export type SplitOptions = {
  mode: 'delimited' | 'fixed'; delimiters: string; consecutive: boolean; qualifier: '"' | "'" | ''; widths: number[]; formats: ColumnFormat[]; dest: string; replace: boolean;
};
/** null = listo; `overwrite`: hay datos en el destino y se pide confirmar. */
export type ToolAnswer = null | { error: string } | { overwrite: true };

const DELIMITERS = [['tab', '\t'], ['semicolon', ';'], ['comma', ','], ['space', ' ']] as const;
const PREVIEW_COLS = 20;

/** Datos → Texto en columnas y Dividir texto en columnas: el asistente de Excel en un solo cuadro, con la vista previa. */
export function TextToColumnsDialog({ title, texts, dest, run, onClose }: {
  title: string;
  /** Las primeras celdas con texto de la columna, como se ven. */
  texts: string[];
  dest: string;
  run: (o: SplitOptions) => Promise<ToolAnswer>;
  onClose: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets.textcols;
  const id = useId();
  const [mode, setMode] = useState<'delimited' | 'fixed'>('delimited');
  const [guess] = useState(() => guessDelimiter(texts));
  const [marks, setMarks] = useState<ReadonlySet<string>>(new Set(DELIMITERS.some(([, d]) => d === guess) ? [guess] : []));
  const [other, setOther] = useState(DELIMITERS.some(([, d]) => d === guess) ? '' : guess);
  const [consecutive, setConsecutive] = useState(false);
  const [qualifier, setQualifier] = useState<'"' | "'" | ''>('"');
  const [breaks, setBreaks] = useState('');
  const [formats, setFormats] = useState<ColumnFormat[]>([]);
  const [to, setTo] = useState(dest);
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);

  const delimiters = [...marks].join('') + other;
  const widths = parseBreaks(breaks);
  const pieces = texts.map((x) => (mode === 'delimited' ? splitDelimited(x, delimiters, consecutive, qualifier) : splitFixed(x, widths ?? [])));
  const width = Math.min(PREVIEW_COLS, Math.max(1, ...pieces.map((p) => p.length)));
  const edited = () => {
    setError(null);
    setAsking(false);
  };
  const submit = async (replace: boolean) => {
    if (mode === 'fixed' && !widths) return setError(s.badBreaks);
    if (mode === 'delimited' && !delimiters) return setError(s.noDelimiter);
    setBusy(true);
    edited();
    const answer = await run({ mode, delimiters: delimiters || '\t', consecutive, qualifier, widths: widths ?? [], formats: Array.from(formats, (f) => f ?? 'general'), dest: to, replace });
    setBusy(false);
    if (answer && 'error' in answer) setError(answer.error);
    else if (answer) setAsking(true);
  };
  return (
    <Modal title={title} onClose={onClose} wide>
      <form className="rc-form" noValidate onSubmit={(e) => { e.preventDefault(); void submit(false); }}>
        <fieldset className="rc-sheet-fieldset">
          <legend className="rc-field__label">{s.mode}</legend>
          {(['delimited', 'fixed'] as const).map((m) => (
            <label key={m} className="rc-sheet-check">
              <input type="radio" name={`${id}-mode`} checked={mode === m} onChange={() => { setMode(m); edited(); }} />{s[m]}
            </label>
          ))}
        </fieldset>
        {mode === 'delimited' ? (
          <>
            <fieldset className="rc-sheet-fieldset">
              <legend className="rc-field__label">{s.delimiters}</legend>
              <div className="rc-sheet-textcols__marks">
                {DELIMITERS.map(([k, d]) => (
                  <label key={k} className="rc-sheet-check">
                    <input type="checkbox" checked={marks.has(d)} onChange={(e) => {
                      setMarks(new Set(e.target.checked ? [...marks, d] : [...marks].filter((x) => x !== d)));
                      edited();
                    }} />{s.names[k]}
                  </label>
                ))}
                <label className="rc-sheet-check">
                  {s.other}
                  <input className="rc-input rc-sheet-textcols__other" value={other} maxLength={1} onChange={(e) => { setOther(e.target.value); edited(); }} />
                </label>
              </div>
              <label className="rc-sheet-check">
                <input type="checkbox" checked={consecutive} onChange={(e) => { setConsecutive(e.target.checked); edited(); }} />{s.consecutive}
              </label>
            </fieldset>
            <label className="rc-field">
              <span className="rc-field__label">{s.qualifier}</span>
              <select className="rc-input" value={qualifier} onChange={(e) => { setQualifier(e.target.value as '"' | "'" | ''); edited(); }}>
                <option value={'"'}>&quot;</option>
                <option value="'">&#39;</option>
                <option value="">{s.none}</option>
              </select>
            </label>
          </>
        ) : (
          <label className="rc-field">
            <span className="rc-field__label">{s.breaks}</span>
            <input className="rc-input" value={breaks} inputMode="numeric" placeholder="5, 12" onChange={(e) => { setBreaks(e.target.value); edited(); }} />
          </label>
        )}
        <div className="rc-sheet-textcols" role="region" aria-label={s.preview} tabIndex={0}>
          <table>
            <thead>
              <tr>
                {Array.from({ length: width }, (_, k) => (
                  <th key={k} scope="col">
                    <select className="rc-input" aria-label={interpolate(s.format, { n: k + 1 })} value={formats[k] ?? 'general'}
                      onChange={(e) => {
                        const next = Array.from({ length: Math.max(formats.length, k + 1) }, (_x, i) => formats[i] ?? 'general');
                        next[k] = e.target.value as ColumnFormat;
                        setFormats(next);
                      }}>
                      {(['general', 'text', 'skip'] as const).map((f) => <option key={f} value={f}>{s.formats[f]}</option>)}
                    </select>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {pieces.map((row, r) => (
                <tr key={r}>
                  {Array.from({ length: width }, (_, k) => <td key={k} className={formats[k] === 'skip' ? 'is-skipped' : undefined}>{row[k] ?? ''}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <label className="rc-field">
          <span className="rc-field__label">{s.dest}</span>
          <input className="rc-input" value={to} spellCheck={false} autoComplete="off" onChange={(e) => { setTo(e.target.value); edited(); }} />
        </label>
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        {asking ? (
          <div role="alertdialog" aria-label={title} className="rc-sheet-tool-ask">
            <p>{t.sheets.replaceAsk}</p>
            <div className="rc-row">
              <button type="button" className="rc-btn rc-btn--danger rc-btn--sm" disabled={busy} onClick={() => void submit(true)}>{t.sheets.replaceOk}</button>
              <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={() => setAsking(false)}>{t.sheets.cancel}</button>
            </div>
          </div>
        ) : (
          <div className="rc-row">
            <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{s.ok}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{t.sheets.cancel}</button>
          </div>
        )}
      </form>
    </Modal>
  );
}
