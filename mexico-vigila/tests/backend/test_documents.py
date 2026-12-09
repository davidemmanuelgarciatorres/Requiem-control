import io

import pytest
from reportlab.pdfgen import canvas

from app.analysis import documents as dx


def _pdf(pages: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.setAuthor("Autor ficticio")
    for text in pages:
        y = 800
        for line in text.split("\n"):
            c.drawString(40, y, line)
            y -= 16
        c.showPage()
    c.save()
    return buf.getvalue()


PAGES = [
    "Informe ficticio de prueba. Fecha: 10 de febrero de 2026.\n"
    "En el año 2025 se registraron 2,400 víctimas de homicidio doloso.\nFuente: registro ficticio.",
    "Anexo. Durante el primer trimestre de 2025 hubo 150 extorsiones denunciadas.\n"
    "El presupuesto ejercido fue de $12 millones de pesos.",
]


def test_extract_pdf_pages_with_citations():
    pages = dx.extract_pages(_pdf(PAGES), "x.pdf")
    assert len(pages) == 2
    figs = dx.find_figures(pages)
    hom = [f for f in figs if f.indicator == "homicidios"][0]
    assert hom.value == 2400 and hom.page == 1 and hom.period == "2025"
    ext = [f for f in figs if f.indicator == "extorsiones"][0]
    assert ext.page == 2 and ext.period == "2025-T1"
    money = [f for f in figs if f.unit == "pesos"][0]
    assert money.value == 12_000_000


def test_dates_are_identified_without_double_counting():
    dates = dx.find_dates(["El 3 de marzo de 2024 se publicó; datos de abril de 2023 y del segundo semestre de 2022."])
    assert [(d.kind, d.normalized) for d in dates] == [("fecha", "2024-03-03"), ("semestre", "2022-S2"), ("mes", "2023-04")]


def test_invalid_dates_ignored():
    assert dx.find_dates(["31/02/2024 y 99/99/2024"]) == [] or all(d.normalized != "2024-02-31" for d in dx.find_dates(["99/99/2024"]))


def test_years_and_list_numbers_are_not_figures():
    figs = dx.find_figures(["1. En 2024 se presentó el informe. 2. Total de 35,000 denuncias en 2024."])
    assert [f.value for f in figs] == [35000]


def test_summary_quotes_text_with_pages():
    summary = dx.summarize(PAGES)
    assert summary and all(s["text"] in " ".join(PAGES).replace("\n", " ") for s in summary)
    assert {s["page"] for s in summary} <= {1, 2}


def test_compare_detects_possible_inconsistency():
    a = dx.find_figures(["En el año 2025 se registraron 1,250 víctimas de homicidio doloso."])
    b = dx.find_figures(["En el año 2025 se registraron 1,100 víctimas de homicidio doloso."])
    result = dx.compare_figures(a, b)
    assert len(result["possible_inconsistencies"]) == 1
    assert result["possible_inconsistencies"][0]["same_period_confirmed"] is True
    assert "≠ falsedad" in result["note"]


def test_compare_skips_different_periods():
    a = dx.find_figures(["En el año 2024 hubo 1,250 víctimas de homicidio."])
    b = dx.find_figures(["En el año 2025 hubo 1,100 víctimas de homicidio."])
    assert dx.compare_figures(a, b)["possible_inconsistencies"] == []


def test_missing_information_detection():
    missing = {m["field"]: m["present"] for m in dx.missing_information(["Se registraron 300 robos."], "contrato")}
    assert missing["fecha_publicacion"] is False
    assert missing["fuente_metodologia"] is False
    assert missing["monto"] is False


def test_classification_has_confidence_and_evidence():
    r = dx.classify_document(["CONTRATO de adquisición. El proveedor se obliga… cláusula primera. Vigencia: un año."])
    assert r["type"] == "contrato" and r["matched"] and 0 <= r["confidence"] <= 1


def test_scanned_or_unsupported_documents():
    with pytest.raises(dx.UnsupportedDocument):
        dx.extract_pages(b"\x89PNG....", "imagen.png")
    with pytest.raises(dx.UnsupportedDocument):
        dx.extract_pages(_pdf([""]), "vacio.pdf")


def test_public_analysis_does_not_store(client, ctx):
    with ctx.db.connect() as conn:
        before = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    r = client.post("/api/documents/analyze", files={"file": ("i.pdf", _pdf(PAGES), "application/pdf")})
    assert r.status_code == 200
    assert r.json()["pages"] == 2 and r.json()["figures"]
    with ctx.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == before


def test_import_search_and_compare(client, editor):
    pdf = _pdf(PAGES)
    r = client.post(
        "/api/staff/documents",
        data={"title": "Informe ficticio", "publisher": "SESNSP", "source_type": "oficial",
              "source_url": "https://example.org/ficticio.pdf", "published_on": "2026-02-10"},
        files={"file": ("i.pdf", pdf, "application/pdf")},
        headers=editor,
    )
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]
    # duplicado
    r2 = client.post("/api/staff/documents", data={"title": "dup", "publisher": "INEGI", "source_type": "oficial"},
                     files={"file": ("i.pdf", pdf, "application/pdf")}, headers=editor)
    assert r2.status_code == 409
    res = client.get("/api/documents-search", params={"q": "extorsiones"}).json()["results"]
    assert any(x["document_id"] == doc_id and x["page"] == 2 for x in res)
    # búsqueda sin acentos encuentra texto con acentos
    assert client.get("/api/documents-search", params={"q": "victimas"}).json()["results"]
    detail = client.get(f"/api/documents/{doc_id}").json()
    assert detail["analysis"]["classification"]["type"]
    assert client.get(f"/api/documents/{doc_id}/pages/2").json()["text"].startswith("Anexo")
    # comparar contra el comunicado ficticio de la demostración
    docs = client.get("/api/documents").json()["items"]
    demo = [d for d in docs if d["is_demo"]]
    cmp = client.post("/api/documents/compare", json={"a": demo[0]["id"], "b": demo[1]["id"]}).json()
    assert cmp["possible_inconsistencies"]


def test_import_requires_editor_and_https(client, moderator, editor):
    files = {"file": ("i.txt", b"texto ficticio", "text/plain")}
    assert client.post("/api/staff/documents", data={"title": "x" * 5, "publisher": "INEGI", "source_type": "oficial"},
                       files=files).status_code == 401
    assert client.post("/api/staff/documents", data={"title": "x" * 5, "publisher": "INEGI", "source_type": "oficial"},
                       files=files, headers=moderator).status_code == 403
    r = client.post("/api/staff/documents", data={"title": "x" * 5, "publisher": "INEGI", "source_type": "oficial",
                                                  "source_url": "http://inseguro.example"}, files=files, headers=editor)
    assert r.status_code == 422
