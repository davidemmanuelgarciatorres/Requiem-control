"""Carga el contenido de DEMOSTRACIÓN (ficticio y marcado is_demo=1) cuando MV_DEMO_DATA=true."""

from __future__ import annotations

import json
import secrets

import pandas as pd

from .context import AppContext
from .security import iso, utcnow


def seed_demo(c: AppContext) -> None:
    if not c.settings.demo_data:
        return
    demo = c.data_dir / "demo"
    now = iso(utcnow())
    with c.db.transaction() as conn:
        if conn.execute("SELECT COUNT(*) FROM alerts WHERE is_demo = 1").fetchone()[0] == 0:
            for a in json.loads((demo / "alertas_demo.json").read_text("utf-8")):
                conn.execute(
                    "INSERT INTO alerts(title, issuer, kind, state_code, issued_on, expires_on, url, summary, is_demo,"
                    " created_at) VALUES (?,?,?,?,?,?,?,?,1,?)",
                    (a["title"], a["issuer"], a["kind"], a["state_code"], a["issued_on"], a["expires_on"], a["url"],
                     a["summary"], now),
                )  # fmt: skip
        if conn.execute("SELECT COUNT(*) FROM transparency_records WHERE is_demo = 1").fetchone()[0] == 0:
            df = pd.read_csv(demo / "transparencia_demo.csv", dtype=str)
            for r in df.to_dict("records"):
                conn.execute(
                    "INSERT INTO transparency_records(entity, concept, category, period, amount, unit, source_title,"
                    " source_url, locator, notes, is_demo, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,1,?)",
                    (r["entity"], r["concept"], r["category"], r["period"], float(r["amount"]), r["unit"],
                     r["source_title"], r["source_url"], r["locator"], r["notes"], now),
                )  # fmt: skip
        if conn.execute("SELECT COUNT(*) FROM verifications WHERE is_demo = 1").fetchone()[0] == 0:
            for v in json.loads((demo / "verificaciones_demo.json").read_text("utf-8")):
                cur = conn.execute(
                    "INSERT INTO verifications(slug, claim, speaker, speaker_role, claim_date, venue_type,"
                    " original_source_url, original_source_title, claim_kind, period_checked, statistics_compared,"
                    " contradictions, rating, summary, analysis, status, is_demo, created_at, updated_at, published_at)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'publicada',1,?,?,?)",
                    (f"demo-{v['claim_date']}-{secrets.token_hex(2)}", v["claim"], v["speaker"], v["speaker_role"],
                     v["claim_date"], v["venue_type"], v["original_source_url"], v["original_source_title"],
                     v["claim_kind"], v["period_checked"], v["statistics_compared"], v["contradictions"], v["rating"],
                     v["summary"], v["analysis"], now, now, now),
                )  # fmt: skip
                for s in v["sources"]:
                    conn.execute(
                        "INSERT INTO verification_sources(verification_id, title, url, publisher, source_type, locator,"
                        " accessed_on, excerpt) VALUES (?,?,?,?,?,?,?,?)",
                        (cur.lastrowid, s["title"], s["url"], s["publisher"], s["source_type"], s["locator"],
                         s["accessed_on"], s["excerpt"]),
                    )  # fmt: skip
        if conn.execute("SELECT COUNT(*) FROM documents WHERE is_demo = 1").fetchone()[0] == 0:
            from ..api.documents import store_document

            docs = [
                ("informe_ficticio_2025.txt", "[DEMOSTRACIÓN] Informe estadístico ficticio 2025",
                 "Instituto Ficticio de Estadística de Seguridad", "oficial", "2026-01-15"),
                ("comunicado_ficticio_2026.txt", "[DEMOSTRACIÓN] Comunicado ficticio",
                 "Oficina Ficticia de Comunicación", "declaracion", "2026-02-02"),
            ]  # fmt: skip
            for fname, title, publisher, stype, published in docs:
                store_document(c, conn, data=(demo / "documentos" / fname).read_bytes(), filename=fname, title=title,
                               publisher=publisher, source_type=stype, source_url=None, published_on=published,
                               doc_type=None, actor_id=None, is_demo=True)  # fmt: skip
