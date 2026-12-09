BASE = {
    "claim": "La tasa de homicidios ficticia bajó 20% en 2025 respecto a 2024.",
    "speaker": "Persona ficticia",
    "speaker_role": "Cargo ficticio",
    "claim_date": "2026-01-10",
    "venue_type": "conferencia_matutina",
    "original_source_url": "https://example.org/version-estenografica",
    "original_source_title": "Versión estenográfica ficticia",
    "claim_kind": "factual",
}
SOURCE = {"title": "Informe ficticio", "url": "https://example.org/informe.pdf", "publisher": "Instituto ficticio",
          "source_type": "oficial", "locator": "p. 4, cuadro 2", "accessed_on": "2026-01-11"}
COMPLETE = {
    "period_checked": "Enero-diciembre de 2024 y 2025.",
    "statistics_compared": "Tasa por 100 mil en el informe ficticio: 25.0 (2024) y 21.5 (2025): -14%.",
    "contradictions": "La afirmación dice 20%; el informe muestra 14%.",
    "rating": "enganoso",
    "summary": "Hubo una baja, pero fue de 14%, no de 20% como se afirmó.",
    "analysis": "Análisis ficticio. " * 15,
}


def _create(client, editor, **kw):
    r = client.post("/api/staff/verifications", json={**BASE, **kw}, headers=editor)
    assert r.status_code == 201, r.text
    return r.json()


def test_full_process_and_publication(client, editor):
    v = _create(client, editor)
    assert v["status"] == "borrador"
    r = client.post(f"/api/staff/verifications/{v['id']}/publish", headers=editor)
    assert r.status_code == 422 and r.json()["detail"]["missing"]
    client.put(f"/api/staff/verifications/{v['id']}", json=COMPLETE, headers=editor)
    r = client.post(f"/api/staff/verifications/{v['id']}/publish", headers=editor)
    assert r.status_code == 422  # aún sin fuentes
    assert any("Documentos oficiales" in m for m in r.json()["detail"]["missing"])
    client.post(f"/api/staff/verifications/{v['id']}/sources", json=SOURCE, headers=editor)
    r = client.post(f"/api/staff/verifications/{v['id']}/publish", headers=editor)
    assert r.status_code == 200, r.text
    pub = client.get(f"/api/verifications/{v['slug']}").json()
    assert pub["rating_label"] == "Engañoso" and pub["sources"][0]["locator"] == "p. 4, cuadro 2"
    assert len(pub["revisions"]) >= 3


def test_drafts_are_not_public(client, editor):
    v = _create(client, editor)
    assert client.get(f"/api/verifications/{v['slug']}").status_code == 404
    assert all(i["status"] == "publicada" for i in client.get("/api/verifications").json()["items"])


def test_opinions_are_not_rated(client, editor):
    v = _create(client, editor, claim_kind="opinion", claim="Considero que la estrategia es la mejor de la historia.")
    client.put(f"/api/staff/verifications/{v['id']}", json=COMPLETE, headers=editor)
    client.post(f"/api/staff/verifications/{v['id']}/sources", json=SOURCE, headers=editor)
    r = client.post(f"/api/staff/verifications/{v['id']}/publish", headers=editor)
    assert r.status_code == 422 and "opiniones" in r.json()["detail"]


def test_insufficient_evidence_needs_no_official_source(client, editor):
    v = _create(client, editor)
    data = {**COMPLETE, "rating": "evidencia_insuficiente", "statistics_compared": ""}
    client.put(f"/api/staff/verifications/{v['id']}", json=data, headers=editor)
    client.post(f"/api/staff/verifications/{v['id']}/sources",
                json={**SOURCE, "source_type": "periodistico"}, headers=editor)  # fmt: skip
    assert client.post(f"/api/staff/verifications/{v['id']}/publish", headers=editor).status_code == 200


def test_corrections_to_published_require_public_note_and_are_kept(client, editor):
    v = _create(client, editor)
    client.put(f"/api/staff/verifications/{v['id']}", json=COMPLETE, headers=editor)
    client.post(f"/api/staff/verifications/{v['id']}/sources", json=SOURCE, headers=editor)
    client.post(f"/api/staff/verifications/{v['id']}/publish", headers=editor)
    r = client.put(f"/api/staff/verifications/{v['id']}", json={"summary": "Resumen corregido con más detalle ficticio."},
                   headers=editor)
    assert r.status_code == 422
    r = client.put(f"/api/staff/verifications/{v['id']}",
                   json={"summary": "Resumen corregido con más detalle ficticio.", "change_note": "Se precisó el resumen."},
                   headers=editor)  # fmt: skip
    assert r.status_code == 200
    assert client.delete(f"/api/staff/verifications/{v['id']}/sources/1", headers=editor).status_code == 409
    revs = client.get(f"/api/verifications/{v['slug']}").json()["revisions"]
    assert revs[-1]["note"] == "Se precisó el resumen."


def test_https_sources_only_and_valid_catalogs(client, editor):
    r = client.post("/api/staff/verifications", json={**BASE, "original_source_url": "http://example.org"}, headers=editor)
    assert r.status_code == 422
    assert client.post("/api/staff/verifications", json={**BASE, "venue_type": "mitin"}, headers=editor).status_code == 422
    v = _create(client, editor)
    r = client.put(f"/api/staff/verifications/{v['id']}", json={"rating": "verdad_a_medias"}, headers=editor)
    assert r.status_code == 422


def test_no_political_party_field(client, editor):
    v = _create(client, editor)
    assert not any("part" in k.lower() for k in v)  # se evalúan afirmaciones, no afiliaciones


def test_assist_finds_evidence_in_documents(client, editor):
    r = client.post("/api/staff/verifications/assist",
                    json={"claim": "En el año 2025 se registraron 1,100 víctimas de homicidio doloso."}, headers=editor)
    body = r.json()
    assert body["passages"] and all("page" in p for p in body["passages"])
    assert any(c["kind"] == "possible_inconsistencies" for c in body["comparisons"])
    assert "revise" in body["disclaimer"]
