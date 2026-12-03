"""REQUIEM Spreadsheet — fase 4: buscar y reemplazar (Inicio → Buscar y seleccionar).

Buscar es una lectura (en lo escrito o en lo que se ve, en la hoja, la selección o el libro); reemplazar es una
operación más del libro, con deshacer. Ambos usan los comodines de Excel: ? * y ~.
"""

import time

import pytest

from app.sheets.search import WildcardPattern
from tests.test_billing import org_id
from tests.test_spreadsheet import apply, cells, new_book, put


def find(client, wb, sheet, query, status=200, **opts):
    r = client.send("POST", f"/api/workbooks/{wb['id']}/find", json={"query": query, "sheet": sheet, **opts})
    assert r.status_code == status, r.text
    return r.json()


def spots(result):
    return [(m["r"], m["c"]) for m in result["matches"]]


def replace(sheet, query, replacement, **opts):
    return {"type": "replace", "sheet": sheet, "query": query, "replacement": replacement, **opts}


# --------------------------------------------------------------------------- comodines


@pytest.mark.parametrize(
    ("query", "text", "found"),
    [
        ("mart", "Martillo", True),  # sin «coincidir mayúsculas»
        ("m?rt", "Martillo", True),  # ? = un carácter
        ("m*o", "Martillo", True),  # * = varios
        ("m*z", "Martillo", False),
        ("~*", "2*3", True),  # ~ busca el comodín tal cual
        ("~*", "23", False),
        ("~?", "¿Qué?", True),
        ("~~", "a~b", True),
        ("*", "cualquier cosa", True),
        ("é", "café", True),
        ("e", "café", False),  # los acentos cuentan, como en Excel
    ],
)
def test_wildcards_like_excel(query, text, found):
    assert WildcardPattern(query).matches(text) is found


def test_match_case_whole_cell_and_replace():
    assert not WildcardPattern("MART", match_case=True).matches("Martillo")
    assert WildcardPattern("martillo", whole_cell=True).matches("MARTILLO")
    assert not WildcardPattern("martillo", whole_cell=True).matches("martillo rojo")
    assert WildcardPattern("m*o", whole_cell=True).matches("martillo")
    assert not WildcardPattern("m*o", whole_cell=True).matches("martillos")
    assert WildcardPattern("a").replace("banana", "o") == ("bonono", 3)
    assert WildcardPattern("A", match_case=True).replace("aAa", "x") == ("axa", 1)
    # El * toma todo lo que puede, como en Excel: «(*)» quita del primer «(» al último «)».
    assert WildcardPattern("(*)").replace("a (b) c (d) e", "") == ("a  e", 1)
    assert WildcardPattern("*").replace("abc", "X") == ("X", 1)
    assert WildcardPattern("~*").replace("2*3*4", "x") == ("2x3x4", 2)
    assert WildcardPattern("x").replace("abc", "y") == ("abc", 0)


def test_wildcards_never_take_too_long():
    # Con expresiones regulares ingenuas (.*) estos patrones tardarían muchísimo en una celda de 32 767 caracteres.
    text = "a" * 32_767
    start = time.perf_counter()
    for query in ["*a*a*a*a*a*b", "a?a?a?a*a*a*c", "*" + "a*" * 100 + "b", "b*a*a*a"]:
        assert WildcardPattern(query).search(text) is None
        assert not WildcardPattern(query, whole_cell=True).matches(text)
    assert WildcardPattern("*a*a*a").replace(text, "x") == ("x", 1)
    assert time.perf_counter() - start < 2


# --------------------------------------------------------------------------- buscar


def book_with_data(client):
    wb, s1 = new_book(client)
    apply(
        client,
        wb,
        put(s1, (0, 0, "Martillo"), (0, 1, "10"), (1, 0, "martillo rojo"), (1, 1, "20"), (2, 0, "Pinza")),
        put(s1, (3, 1, "=SUMA(B1:B2)"), (4, 0, "1234.5"), (5, 0, "'00123"), (6, 2, "Martillo")),
        {"type": "style", "sheet": s1, "ranges": [[4, 0, 4, 0]], "patch": {"nf": "#,##0.00"}},
    )
    return wb, s1


def test_find_in_formulas_and_values(client, make_client):
    client.register("ana@example.com")
    wb, s1 = book_with_data(client)
    assert spots(find(client, wb, s1, "martillo")) == [(0, 0), (1, 0), (6, 2)]  # por filas
    assert spots(find(client, wb, s1, "martillo", by="cols")) == [(0, 0), (1, 0), (6, 2)]
    assert spots(find(client, wb, s1, "o", by="cols"))[:2] == [(0, 0), (1, 0)]
    assert spots(find(client, wb, s1, "Martillo", match_case=True)) == [(0, 0), (6, 2)]
    assert spots(find(client, wb, s1, "martillo", whole_cell=True)) == [(0, 0), (6, 2)]
    assert spots(find(client, wb, s1, "m?rt*rojo")) == [(1, 0)]
    # «Fórmulas» busca lo escrito; «Valores», lo que se ve (con su formato).
    assert spots(find(client, wb, s1, "SUMA")) == [(3, 1)]
    assert spots(find(client, wb, s1, "SUMA", look_in="values")) == []
    assert spots(find(client, wb, s1, "30", look_in="values")) == [(3, 1)]
    assert spots(find(client, wb, s1, "1,234.50", look_in="values")) == [(4, 0)]
    assert spots(find(client, wb, s1, "1,234")) == []
    hit = find(client, wb, s1, "1234")["matches"][0]
    assert hit["i"] == "1234.5" and hit["d"] == "1,234.50"
    # El apóstrofo que obliga a texto no es parte del contenido (como en Excel).
    assert spots(find(client, wb, s1, "00123", whole_cell=True)) == [(5, 0)]
    # Solo en la selección.
    assert spots(find(client, wb, s1, "martillo", range=[1, 0, 10, 1])) == [(1, 0)]
    # Errores y permisos.
    assert find(client, wb, s1, "", status=422)
    assert find(client, wb, s1, "x" * 256, status=422)
    assert find(client, wb, s1, "x", range=[0, 0, 1], status=422)["error"]["code"] == "sheet.invalid_range"
    missing = "00000000-0000-0000-0000-000000000000"
    assert find(client, wb, missing, "x", status=404)["error"]["code"] == "sheet.not_found"
    other = make_client()
    other.register("beto@example.com")
    assert find(other, wb, s1, "martillo", status=404)
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert spots(find(viewer, wb, s1, "pinza")) == [(2, 0)]  # buscar es leer
    assert (
        viewer.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [replace(s1, "pinza", "x")]}).status_code
        == 403
    )


def test_find_in_the_whole_workbook_skips_hidden_sheets(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Abril"})["new_sheet"]
    s3 = apply(client, wb, {"type": "sheet_add", "name": "Oculta"})["new_sheet"]
    apply(client, wb, put(s1, (5, 5, "total")), put(s2, (0, 0, "Total")), put(s3, (0, 0, "total")))
    apply(client, wb, {"type": "sheet_update", "sheet": s3, "hidden": True})
    found = find(client, wb, s2, "total", scope="workbook")
    assert [(m["sheet"], m["r"], m["c"]) for m in found["matches"]] == [(s1, 5, 5), (s2, 0, 0)]
    assert spots(find(client, wb, s2, "total")) == [(0, 0)]  # solo la hoja activa
    assert found["truncated"] is False and found["incomplete"] is False


# --------------------------------------------------------------------------- reemplazar


def test_replace_all_with_undo_and_redo(client):
    client.register("ana@example.com")
    wb, s1 = book_with_data(client)
    before = cells(client, wb, s1)
    out = apply(client, wb, replace(s1, "martillo", "Pinza"))
    assert out["info"] == {"replaced": 3, "cells": 3}
    got = cells(client, wb, s1)
    assert got[(0, 0)]["i"] == "Pinza" and got[(1, 0)]["i"] == "Pinza rojo" and got[(6, 2)]["i"] == "Pinza"
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert history[0]["kind"] == "cells"
    undo = apply(client, wb, *out["inverse"], kind="undo")
    assert cells(client, wb, s1) == before
    apply(client, wb, *undo["inverse"], kind="redo")
    assert cells(client, wb, s1)[(1, 0)]["i"] == "Pinza rojo"


def test_replace_retypes_the_cell_and_recalculates(client):
    client.register("ana@example.com")
    wb, s1 = book_with_data(client)
    # En una fórmula: se vuelve a calcular. En un número: se interpreta como si se escribiera.
    apply(client, wb, replace(s1, "B2", "B1"))
    got = cells(client, wb, s1)
    assert got[(3, 1)]["i"] == "=SUMA(B1:B1)" and got[(3, 1)]["v"] == {"t": "n", "v": 10}
    apply(client, wb, replace(s1, "1234", "99"))
    assert cells(client, wb, s1)[(4, 0)]["v"] == {"t": "n", "v": 99.5}
    # El apóstrofo se conserva: sigue siendo texto.
    apply(client, wb, replace(s1, "0", "", range=[5, 0, 5, 0]))
    assert cells(client, wb, s1)[(5, 0)]["i"] == "'123" and cells(client, wb, s1)[(5, 0)]["v"] == {"t": "s", "v": "123"}
    # Como Excel, no rompe una fórmula: esa celda se salta y se avisa.
    out = apply(client, wb, replace(s1, "(", ""))
    assert out["info"] == {"skipped": 1}
    assert cells(client, wb, s1)[(3, 1)]["i"] == "=SUMA(B1:B1)"
    # Todo el contenido de la celda, y solo la coincidencia actual («Reemplazar»).
    apply(client, wb, replace(s1, "pinza", "Llave", whole_cell=True))
    assert cells(client, wb, s1)[(2, 0)]["i"] == "Llave"
    apply(client, wb, replace(s1, "martillo", "Mazo", cells=[{"r": 6, "c": 2}]))
    got = cells(client, wb, s1)
    assert got[(6, 2)]["i"] == "Mazo" and got[(0, 0)]["i"] == "Martillo"


def test_replace_in_the_whole_workbook_and_without_matches(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    s2 = apply(client, wb, {"type": "sheet_add", "name": "Abril"})["new_sheet"]
    s3 = apply(client, wb, {"type": "sheet_add", "name": "Oculta"})["new_sheet"]
    apply(client, wb, put(s1, (0, 0, "IVA 16%")), put(s2, (1, 1, "iva")), put(s3, (0, 0, "IVA")))
    apply(client, wb, {"type": "sheet_update", "sheet": s3, "hidden": True})
    op = {"type": "replace", "query": "iva", "replacement": "Impuesto"}
    out = apply(client, wb, op)
    assert out["info"] == {"replaced": 2, "cells": 2}
    assert cells(client, wb, s1)[(0, 0)]["i"] == "Impuesto 16%"
    assert cells(client, wb, s2)[(1, 1)]["i"] == "Impuesto"
    assert cells(client, wb, s3)[(0, 0)]["i"] == "IVA"  # las hojas ocultas no se tocan
    apply(client, wb, *out["inverse"], kind="undo")
    assert cells(client, wb, s1)[(0, 0)]["i"] == "IVA 16%" and cells(client, wb, s2)[(1, 1)]["i"] == "iva"
    # Sin coincidencias no hay cambio: la revisión no sube y no queda en el historial.
    revision = client.get(f"/api/workbooks/{wb['id']}").json()["revision"]
    none = apply(client, wb, {"type": "replace", "query": "no existe", "replacement": "x"})
    assert none["revision"] == revision and none["inverse"] == [] and none["info"] == {}
    # Una selección necesita su hoja; textos demasiado largos se rechazan.
    bad = apply(client, wb, op | {"range": [0, 0, 1, 1]}, status=422)
    assert bad["error"]["code"] == "sheet.invalid_range"
    apply(client, wb, op | {"replacement": "x" * 256}, status=422)
