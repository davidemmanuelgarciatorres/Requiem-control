from datetime import timedelta

from app.core.retention import purge_expired
from app.core.security import iso, utcnow
from conftest import submit


def test_closed_reports_are_purged_after_retention(client, ctx, moderator, admin, settings):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8)).save(buf, format="PNG")
    submit(client, files=[("files", ("a.png", buf.getvalue(), "image/png"))])
    submit(client)
    items = client.get("/api/staff/reports", headers=moderator).json()["items"]
    target = min(i["id"] for i in items)  # el primero creado es el que tiene evidencia
    client.post(f"/api/staff/reports/{target}/status", json={"status": "cerrada"}, headers=moderator)
    old = iso(utcnow() - timedelta(days=settings.retention_days + 1))
    with ctx.db.transaction() as conn:
        conn.execute("UPDATE reports SET closed_at = ? WHERE id = ?", (old, target))
    assert any(settings.storage_dir.iterdir())
    result = client.post("/api/admin/retention/purge", headers=admin).json()
    assert result["reports_deleted"] == 1 and result["evidence_deleted"] == 1
    assert not any(settings.storage_dir.iterdir())
    with ctx.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM reports").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM report_history WHERE report_id = ?", (target,)).fetchone()[0] == 0


def test_idle_reports_are_purged(client, ctx, settings):
    submit(client)
    old = iso(utcnow() - timedelta(days=2 * settings.retention_days + 1))
    with ctx.db.transaction() as conn:
        conn.execute("UPDATE reports SET updated_at = ?", (old,))
    assert purge_expired(ctx)["reports_deleted"] == 1


def test_open_recent_reports_are_kept(client, ctx):
    submit(client)
    assert purge_expired(ctx)["reports_deleted"] == 0
