"""Política de retención: la información sensible no se conserva más de lo necesario."""

from __future__ import annotations

from datetime import timedelta

from .context import AppContext
from .evidence import secure_delete
from .security import audit, iso, utcnow


def purge_expired(c: AppContext, actor_id: int | None = None) -> dict:
    """Elimina reportes cerrados hace más de MV_RETENTION_DAYS y reportes sin actividad por el doble
    de ese plazo, junto con sus evidencias cifradas. Las sesiones vencidas también se borran."""
    now = utcnow()
    closed_cutoff = iso(now - timedelta(days=c.settings.retention_days))
    idle_cutoff = iso(now - timedelta(days=2 * c.settings.retention_days))
    with c.db.transaction() as conn:
        ids = [
            r[0]
            for r in conn.execute(
                "SELECT id FROM reports WHERE (status = 'cerrada' AND closed_at < ?) OR updated_at < ?",
                (closed_cutoff, idle_cutoff),
            )
        ]
        files = []
        for rid in ids:
            files += [r[0] for r in conn.execute("SELECT stored_name FROM evidence WHERE report_id = ?", (rid,))]
            conn.execute("DELETE FROM reports WHERE id = ?", (rid,))
        sessions = conn.execute("DELETE FROM sessions WHERE expires_at < ?", (iso(now),)).rowcount
        audit(conn, actor_id, "retention.purge", detail=f"reportes={len(ids)} evidencias={len(files)}")
    for name in files:
        secure_delete(c.settings.storage_dir, name)
    return {"reports_deleted": len(ids), "evidence_deleted": len(files), "sessions_deleted": sessions}
