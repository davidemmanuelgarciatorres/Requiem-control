import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Copy, FileSpreadsheet, Pencil, Plus, RotateCcw, Trash2, Upload } from 'lucide-react';
import { useAuth } from '../../app/auth';
import { usePreferences } from '../../app/preferences';
import { Card } from '../../components/ui/Card';
import { EmptyState, ErrorState, Skeleton } from '../../components/ui/States';
import { ApiError } from '../../lib/api';
import { formatDate, interpolate } from '../../lib/format';
import { useApiResource } from '../../lib/useApi';
import { errorMessage } from '../auth/errors';
import { PageHeader } from '../modules/PageHeader';
import { sheetsApi } from './api';
import { PromptDialog } from './Chrome';
import { ConfirmDialog } from './Dialogs';
import { ImportDialog } from './FileDialogs';
import type { WorkbookSummary } from './model/types';

/** Ruta /sheets: los libros de la organización y su papelera. */
export function WorkbooksPage() {
  const { t, lang } = usePreferences();
  const s = t.sheets;
  const { can, session } = useAuth();
  const navigate = useNavigate();
  const canWrite = can('data.write');
  const orgId = session?.active_organization?.id;
  const [trash, setTrash] = useState(false);
  const list = useApiResource<WorkbookSummary[]>(trash ? '/workbooks?trash=true' : '/workbooks', orgId);
  const items = list.data;
  const error = list.error;
  const load = list.reload;
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [dialog, setDialog] = useState<
    | { kind: 'rename'; item: WorkbookSummary }
    | { kind: 'purge'; item: WorkbookSummary }
    | { kind: 'import' }
    | null
  >(null);

  const run = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    setNotice(null);
    try {
      await fn();
      load();
    } catch (e) {
      setNotice(e instanceof ApiError ? ((s.errors as Record<string, string>)[e.code] ?? errorMessage(t, e)) : errorMessage(t, e));
    } finally {
      setBusy(false);
    }
  };

  const create = () =>
    void run(async () => {
      const wb = await sheetsApi.create(s.untitled);
      navigate(`/sheets/${wb.id}`);
    });

  const demo = error instanceof ApiError && error.code === 'demo.server_only';
  const when = (iso: string) => formatDate(new Date(iso), lang, { dateStyle: 'medium', timeStyle: 'short' });

  return (
    <>
      <PageHeader
        title={s.title}
        lead={s.lead}
        aside={
          <div className="rc-row">
            {canWrite && !trash && !demo && (
              <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={create} disabled={busy}>
                <Plus size={14} aria-hidden="true" /> {s.newBook}
              </button>
            )}
            {canWrite && !trash && !demo && (
              <button type="button" className="rc-btn rc-btn--glass rc-btn--sm" onClick={() => setDialog({ kind: 'import' })} disabled={busy}>
                <Upload size={14} aria-hidden="true" /> {s.importButton}
              </button>
            )}
            {!demo && (
              <button type="button" className="rc-btn rc-btn--glass rc-btn--sm" aria-pressed={trash} onClick={() => setTrash(!trash)}>
                {trash ? s.hideTrash : s.showTrash}
              </button>
            )}
          </div>
        }
      />
      {notice && <p className="rc-form__error" role="alert">{notice}</p>}
      <Card title={trash ? s.trashTitle : s.title}>
        {!items && error == null && <Skeleton height={120} />}
        {error != null && (demo ? (
          <EmptyState icon={<FileSpreadsheet size={22} />} title={s.title} body={s.demoOnly} />
        ) : (
          <ErrorState title={errorMessage(t, error)} onRetry={load} />
        ))}
        {items && items.length === 0 && (trash ? (
          <p className="rc-list__meta">{s.trashEmpty}</p>
        ) : (
          <EmptyState icon={<FileSpreadsheet size={22} />} title={s.empty} body={s.emptyBody}
            action={canWrite ? <button type="button" className="rc-btn rc-btn--primary rc-btn--sm" onClick={create} disabled={busy}>{s.newBook}</button> : undefined} />
        ))}
        {items && items.length > 0 && (
          <ul className="rc-list">
            {items.map((w) => (
              <li key={w.id} className="rc-list__item rc-sheet-book">
                <FileSpreadsheet size={20} aria-hidden="true" className="rc-sheet-book__icon" />
                <div className="rc-list__main">
                  {trash ? <span className="rc-list__title">{w.name}</span> : <Link className="rc-list__title" to={`/sheets/${w.id}`}>{w.name}</Link>}
                  <span className="rc-list__meta">
                    {interpolate(s.sheetsCount, { n: w.sheet_count })} · {interpolate(s.edited, { date: when(w.updated_at) })}
                    {w.updated_by ? ` ${interpolate(s.by, { name: w.updated_by })}` : ''}
                  </span>
                </div>
                {canWrite && (
                  <div className="rc-row rc-list__side">
                    {trash ? (
                      <>
                        <button type="button" className="rc-btn rc-btn--glass rc-btn--sm" disabled={busy} onClick={() => void run(() => sheetsApi.restore(w.id))}>
                          <RotateCcw size={14} aria-hidden="true" /> {s.restore}
                        </button>
                        <button type="button" className="rc-btn rc-btn--ghost rc-btn--sm" disabled={busy} onClick={() => setDialog({ kind: 'purge', item: w })}>
                          <Trash2 size={14} aria-hidden="true" /> {s.purge}
                        </button>
                      </>
                    ) : (
                      <>
                        <button type="button" className="rc-icon-btn" aria-label={`${s.cmd.rename}: ${w.name}`} title={s.cmd.rename} disabled={busy}
                          onClick={() => setDialog({ kind: 'rename', item: w })}>
                          <Pencil size={16} />
                        </button>
                        <button type="button" className="rc-icon-btn" aria-label={`${s.duplicate}: ${w.name}`} title={s.duplicate} disabled={busy}
                          onClick={() => void run(() => sheetsApi.duplicate(w.id))}>
                          <Copy size={16} />
                        </button>
                        <button type="button" className="rc-icon-btn" aria-label={`${s.moveToTrash}: ${w.name}`} title={s.moveToTrash} disabled={busy}
                          onClick={() => void run(() => sheetsApi.trash(w.id))}>
                          <Trash2 size={16} />
                        </button>
                      </>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>
      {dialog?.kind === 'rename' && (
        <PromptDialog label={s.renamePrompt} initial={dialog.item.name} onClose={() => setDialog(null)}
          onOk={(v) => {
            const name = v.trim();
            if (name && name !== dialog.item.name) void run(() => sheetsApi.update(dialog.item.id, { name }));
          }} />
      )}
      {dialog?.kind === 'purge' && (
        <ConfirmDialog message={interpolate(s.purgeConfirm, { name: dialog.item.name })} onClose={() => setDialog(null)}
          onOk={() => void run(() => sheetsApi.purge(dialog.item.id))} />
      )}
      {dialog?.kind === 'import' && (
        <ImportDialog onClose={() => { setDialog(null); load(); }} onOpen={(res) => navigate(`/sheets/${res.workbook.id}`)} />
      )}
    </>
  );
}
