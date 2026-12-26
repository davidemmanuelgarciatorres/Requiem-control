"""Revisar → Ortografía."""

from app.sheets import spelling
from tests.test_spreadsheet import apply, new_book, put


def check(client, wb, s, language="es", ignore=(), status=200):
    url = f"/api/workbooks/{wb['id']}/sheets/{s}/spelling"
    res = client.send("POST", url, json={"language": language, "ignore": list(ignore)})
    assert res.status_code == status, res.text
    return res.json()


def test_unknown_words_with_their_place_and_nothing_else(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    cells = [
        (0, 0, "Ventas de cliemtes"), (0, 1, "Facturacion"), (1, 0, "IVA CDMX"), (1, 1, "hola@corrreo.com www.sitiio.mx"),
        (2, 0, '="mall"&"o"'), (2, 1, "'cotizaciones y devoluciones"), (3, 0, "folio A12xz"), (3, 1, "125"),
    ]  # fmt: skip
    apply(client, wb, put(s, *cells))
    out = check(client, wb, s)
    assert [(x["r"], x["c"], x["word"], x["start"]) for x in out["issues"]] == [
        (0, 0, "cliemtes", 10),
        (0, 1, "Facturacion", 0),
    ]
    assert not out["truncated"]
    assert [x["word"] for x in check(client, wb, s, ignore=["CLIEMTES"])["issues"]] == ["Facturacion"]
    assert "Ventas" in [x["word"] for x in check(client, wb, s, "en")["issues"]]
    check(client, wb, s, "fr", status=422)


def test_suggestions_put_the_accent_first(client):
    client.register("ana@example.com")
    url = "/api/workbooks/spelling/suggestions"
    assert client.get(f"{url}?word=telefono&language=es").json()["suggestions"][0] == "teléfono"
    assert client.get(f"{url}?word=Facturacion&language=es").json()["suggestions"][0] == "Facturación"
    assert client.get(f"{url}?word=recieve&language=en").json()["suggestions"][0] == "receive"
    assert client.get(f"{url}?word={'a' * 41}&language=es").status_code == 422


def test_compound_words_and_long_lists_stop_at_the_limit(client, monkeypatch):
    assert spelling.known("físico-químico", "es") and not spelling.known("físico-qimico", "es")
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(client, wb, put(s, *((r, 0, "malla errror") for r in range(5))))
    monkeypatch.setattr(spelling, "MAX_ISSUES", 3)
    out = check(client, wb, s)
    assert len(out["issues"]) == 3 and out["truncated"]


def test_other_companies_cannot_check_the_sheet(client, make_client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    other = make_client()
    other.register("otra@example.com")
    check(other, wb, s, status=404)
