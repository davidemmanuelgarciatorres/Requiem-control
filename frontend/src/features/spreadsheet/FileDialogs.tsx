import { useId, useState, type FormEvent } from 'react';
import { usePreferences } from '../../app/preferences';
import { ApiError, saveBlob } from '../../lib/api';
import { formatNumber, interpolate } from '../../lib/format';
import { errorMessage } from '../auth/errors';
import { sheetsApi } from './api';
import { Modal } from './Chrome';
import { BOOK_FORMATS, type ExportFormat, type ImportReport, type ImportResult } from './model/types';

/** Formatos que se pueden importar (el servidor valida el contenido, no la extensión). */
export const IMPORT_ACCEPT = '.xlsx,.xlsm,.xltx,.xltm,.xls,.xlt,.ods,.ots,.xml,.htm,.html,.csv,.tsv,.txt';

function useErrorText() {
  const { t } = usePreferences();
  return (e: unknown) =>
    e instanceof ApiError ? ((t.sheets.errors as Record<string, string>)[e.code] ?? errorMessage(t, e)) : errorMessage(t, e);
}

/** Importar un archivo a un libro nuevo (o, con `into`, al libro abierto) y ver qué se conservó y qué no. */
export function ImportDialog({ onOpen, onClose, into }: {
  onOpen?: (result: ImportResult) => void;
  onClose: () => void;
  /** Datos → Importar datos: al libro abierto, como hojas nuevas o en la celda seleccionada (`address`). */
  into?: { address: string; run: (file: File, mode: 'sheets' | 'here') => Promise<ImportReport> };
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const fileId = useId();
  const errorText = useErrorText();
  const [file, setFile] = useState<File | null>(null);
  const [mode, setMode] = useState<'sheets' | 'here'>('sheets');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [report, setReport] = useState<ImportReport | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!file || busy) return;
    setBusy(true);
    setError(null);
    try {
      if (into) setReport(await into.run(file, mode));
      else setResult(await sheetsApi.importFile(file));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const done = result?.report ?? report;
  return (
    <Modal title={into ? s.importDataTitle : s.importTitle} onClose={onClose}>
      {done ? (
        <>
          {into && <p className="rc-field__hint" role="status">{s.importedInto}</p>}
          <ImportSummary report={done} />
          <div className="rc-row">
            {result && onOpen && (
              <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={() => onOpen(result)}>{s.openImported}</button>
            )}
            <button type="button" className={`rc-btn ${into ? 'rc-btn--primary' : 'rc-btn--ghost'} rc-btn--sm`} onClick={onClose}>{s.close}</button>
          </div>
        </>
      ) : (
        <form className="rc-form" onSubmit={(e) => void submit(e)} aria-busy={busy}>
          <p className="rc-field__hint">{into ? s.importDataHint : s.importHint}</p>
          <label className="rc-field" htmlFor={fileId}>
            <span className="rc-field__label">{s.importFile}</span>
            <input id={fileId} className="rc-input" type="file" accept={IMPORT_ACCEPT} disabled={busy}
              onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError(null); }} />
          </label>
          {into && (
            <fieldset className="rc-sheet-choices">
              <legend className="rc-field__label">{s.importWhere}</legend>
              {([['sheets', s.importAsSheets, s.importAsSheetsHint], ['here', interpolate(s.importHere, { ref: into.address }), s.importHereHint]] as const).map(([value, label, hint]) => (
                <label key={value} className={`rc-sheet-choice${mode === value ? ' is-on' : ''}`}>
                  <input type="radio" name="import-place" value={value} checked={mode === value} disabled={busy} onChange={() => setMode(value)} />
                  <span>
                    <b>{label}</b>
                    <span className="rc-list__meta">{hint}</span>
                  </span>
                </label>
              ))}
            </fieldset>
          )}
          {error && <p className="rc-form__error" role="alert">{error}</p>}
          {busy && <p className="rc-field__hint" role="status">{s.importing}</p>}
          <div className="rc-row">
            <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={!file || busy}>{s.importAction}</button>
            <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.cancel}</button>
          </div>
        </form>
      )}
    </Modal>
  );
}

/** Informe de importación: hojas y celdas, comparación de fórmulas y lo que no se pudo conservar. */
export function ImportSummary({ report }: { report: ImportReport }) {
  const { t, lang } = usePreferences();
  const s = t.sheets;
  const n = (x: number) => formatNumber(x, lang);
  const cells = report.sheets.reduce((a, x) => a + x.cells, 0);
  const formulas = report.sheets.reduce((a, x) => a + x.formulas, 0);
  const warnings = s.importWarnings as Record<string, string>;
  const items = s.importItems as Record<string, string>;
  // Los avisos de objetos nombran qué no se trajo con un código (`slicer`, `shape:cloudCallout`…): se traduce.
  const itemText = (code: string, item: string) => {
    if (code !== 'objects' && code !== 'images_invalid') return item;
    const [kind = item, detail] = item.split(':');
    return detail ? `${items.preset} (${detail})` : (items[kind] ?? item);
  };
  return (
    <div className="rc-sheet-import" role="status">
      <p>{interpolate(s.importDone, { sheets: n(report.sheets.length), cells: n(cells), formulas: n(formulas) })}</p>
      {report.details.delimiter && (
        <p className="rc-list__meta">
          {interpolate(s.importDetails, {
            delimiter: report.details.delimiter === '\t' ? s.tabCharacter : report.details.delimiter,
            encoding: report.details.encoding ?? 'UTF-8',
          })}
        </p>
      )}
      {report.checked > 0 && report.mismatch_count === 0 && <p className="rc-sheet-import__ok">{interpolate(s.importChecked, { n: n(report.checked) })}</p>}
      {report.mismatch_count > 0 && (
        <>
          <p className="rc-sheet-import__warn">{interpolate(s.importMismatch, { n: n(report.mismatch_count), checked: n(report.checked) })}</p>
          <ul className="rc-list rc-sheet-import__list">
            {report.mismatches.map((m) => (
              <li key={`${m.sheet}!${m.cell}`} className="rc-list__item">
                <div className="rc-list__main">
                  <span className="rc-list__title">{m.sheet}!{m.cell} · <code>{m.formula}</code></span>
                  <span className="rc-list__meta">{interpolate(s.importMismatchItem, { file: m.file, requiem: m.requiem })}</span>
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
      {report.unverified > 0 && <p className="rc-list__meta">{interpolate(s.importUnverified, { n: n(report.unverified) })}</p>}
      {report.warnings.length > 0 && (
        <>
          <h3 className="rc-card__title">{s.importNotKept}</h3>
          <ul className="rc-list rc-sheet-import__list">
            {report.warnings.map((w) => (
              <li key={w.code} className="rc-list__item">
                <div className="rc-list__main">
                  <span className="rc-list__title">{interpolate(warnings[w.code] ?? s.importOther, { n: n(w.count) })}</span>
                  {(w.items.length > 0 || w.sheets.length > 0) && (
                    <span className="rc-list__meta">{w.items.length > 0 ? w.items.map((x) => itemText(w.code, x)).join(', ') : interpolate(s.importInSheets, { sheets: w.sheets.join(', ') })}</span>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

/** Descargar el libro completo (XLSX, ODS, XML 2003) o la hoja actual (CSV, TSV, TXT, JSON, HTML o SQL). */
export function ExportDialog({ workbookId, sheetId, initialFormat = 'xlsx', beforeExport, onDone, onClose, onPdf }: {
  workbookId: string; sheetId: string; initialFormat?: ExportFormat; beforeExport: () => Promise<boolean>;
  onDone: (filename: string) => void; onClose: () => void;
  /** PDF: lo hace el navegador desde Imprimir (se abre la vista previa). */
  onPdf?: () => void;
}) {
  const { t } = usePreferences();
  const s = t.sheets;
  const errorText = useErrorText();
  const [format, setFormat] = useState<ExportFormat | 'pdf'>(initialFormat);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const groups: { legend: string; options: { value: ExportFormat | 'pdf'; label: string; hint: string }[] }[] = [
    {
      legend: s.exportBook,
      options: [
        { value: 'xlsx', label: s.exportXlsx, hint: s.exportXlsxHint },
        { value: 'ods', label: s.exportOds, hint: s.exportOdsHint },
        { value: 'xml', label: s.exportXml, hint: s.exportXmlHint },
      ],
    },
    {
      legend: s.exportSheet,
      options: [
        { value: 'csv', label: s.exportCsv, hint: s.exportSheetHint },
        { value: 'tsv', label: s.exportTsv, hint: s.exportSheetHint },
        { value: 'txt', label: s.exportTxt, hint: s.exportTxtHint },
        { value: 'json', label: s.exportJson, hint: s.exportJsonHint },
        { value: 'html', label: s.exportHtml, hint: s.exportHtmlHint },
        { value: 'sql', label: s.exportSql, hint: s.exportSqlHint },
        ...(onPdf ? [{ value: 'pdf' as const, label: s.exportPdf, hint: s.exportPdfHint }] : []),
      ],
    },
  ];

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (format === 'pdf') {
      onPdf?.();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      if (!(await beforeExport())) {
        setError(s.exportWaitSave);
        return;
      }
      const { blob, filename } = await sheetsApi.exportFile(workbookId, format, BOOK_FORMATS.has(format) ? undefined : sheetId);
      saveBlob(blob, filename);
      onDone(filename);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal title={s.exportTitle} onClose={onClose}>
      <form className="rc-form" onSubmit={(e) => void submit(e)} aria-busy={busy}>
        {groups.map((g) => (
          <fieldset key={g.legend} className="rc-sheet-choices">
            <legend className="rc-field__label">{g.legend}</legend>
            {g.options.map((o) => (
              <label key={o.value} className={`rc-sheet-choice${format === o.value ? ' is-on' : ''}`}>
                <input type="radio" name="export-format" value={o.value} checked={format === o.value} onChange={() => setFormat(o.value)} />
                <span>
                  <b>{o.label}</b>
                  <span className="rc-list__meta">{o.hint}</span>
                </span>
              </label>
            ))}
          </fieldset>
        ))}
        {error && <p className="rc-form__error" role="alert">{error}</p>}
        <div className="rc-row">
          <button type="submit" className="rc-btn rc-btn--primary rc-btn--sm" disabled={busy}>{busy ? s.exporting : s.exportAction}</button>
          <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" onClick={onClose}>{s.cancel}</button>
        </div>
      </form>
    </Modal>
  );
}
