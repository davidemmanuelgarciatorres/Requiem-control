REC = {"entity": "Dependencia ficticia Z", "concept": "Presupuesto aprobado", "category": "presupuesto", "period": "2024",
       "amount": 100.0, "unit": "pesos", "source_title": "Fuente ficticia", "source_url": "https://example.org/a"}


def test_compare_periods_with_disclaimer(client):
    r = client.get("/api/transparency/compare", params={"entity": "Dependencia ficticia A", "concept": "Presupuesto aprobado",
                                                        "period_a": "2024", "period_b": "2025"})  # fmt: skip
    body = r.json()
    assert body["difference"] == 150_000_000
    assert body["change_pct"] == 12.5
    assert "no implica" in body["note"]


def test_add_records_requires_editor_and_validates(client, editor, moderator):
    assert client.post("/api/staff/transparency/records", json=[REC], headers=moderator).status_code == 403
    assert client.post("/api/staff/transparency/records", json=[{**REC, "period": "24"}], headers=editor).status_code == 422
    assert client.post("/api/staff/transparency/records", json=[{**REC, "category": "x"}], headers=editor).status_code == 422
    r = client.post("/api/staff/transparency/records", json=[REC, {**REC, "period": "2025", "amount": 90}], headers=editor)
    assert r.json()["inserted"] == 2
    cmp = client.get("/api/transparency/compare", params={"entity": REC["entity"], "concept": REC["concept"],
                                                          "period_a": "2024", "period_b": "2025"}).json()  # fmt: skip
    assert cmp["change_pct"] == -10.0


def test_csv_import_is_all_or_nothing(client, editor):
    good = "entity,concept,category,period,amount,unit,source_title,source_url\nEntidad E,Concepto C,contrato,2024,3,contratos,Fuente ficticia,https://example.org/f\n"
    bad = good + "Entidad E,Concepto C,contrato,2025,tres,contratos,Fuente ficticia,https://example.org/f\n"
    r = client.post("/api/staff/transparency/import-csv", files={"file": ("b.csv", bad.encode(), "text/csv")}, headers=editor)
    assert r.status_code == 422 and r.json()["detail"]["errors"][0]["row"] == 3
    r = client.post("/api/staff/transparency/import-csv", files={"file": ("g.csv", good.encode(), "text/csv")}, headers=editor)
    assert r.json()["inserted"] == 1


def test_mismatched_units_not_compared(client, editor):
    client.post("/api/staff/transparency/records",
                json=[REC, {**REC, "period": "2025", "unit": "dólares", "source_url": "https://example.org/b"}], headers=editor)
    body = client.get("/api/transparency/compare", params={"entity": REC["entity"], "concept": REC["concept"],
                                                           "period_a": "2024", "period_b": "2025"}).json()  # fmt: skip
    assert "difference" not in body and body["warnings"]
