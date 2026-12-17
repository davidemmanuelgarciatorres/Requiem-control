"""REQUIEM Spreadsheet — fase 4: hipervínculos (Insertar → Vínculo, Ctrl+K).

El vínculo vive en el formato de la celda (`lk`), así viaja con ella como en Excel; solo se aceptan direcciones que el
navegador abre sin riesgo, y quitarlo devuelve la celda a como se veía sin el azul subrayado.
"""

import pytest

from app.sheets import links
from tests.test_ai_gateway import org_id
from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_filter import col, on, values
from tests.test_spreadsheet_sort import key, sort

LOOK = {"fc": "#0563C1", "u": "single"}


def link(sheet, *ranges, target=None, **extra):
    return {"type": "link", "sheet": sheet, "ranges": [list(x) for x in ranges], "link": target, **extra}


def cell_at(client, wb, sheet, r, c):
    return cells(client, wb, sheet, (r, c, r, c)).get((r, c)) or {}


def test_insert_a_web_link_with_its_text_and_tip_undo_and_remove(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 1, "=A1")))
    apply(client, wb, {"type": "style", "sheet": s1, "ranges": [[0, 0, 0, 0]], "patch": {"b": True}})
    res = apply(client, wb, link(s1, (0, 0, 0, 0), target={"u": "www.ejemplo.com", "t": "La página"}, text="Sitio"))
    a1 = cell_at(client, wb, s1, 0, 0)
    assert a1["i"] == "Sitio"
    assert a1["s"] == {"b": True, **LOOK, "lk": {"u": "https://www.ejemplo.com", "t": "La página"}}
    assert cell_at(client, wb, s1, 0, 1)["v"] == {"t": "s", "v": "Sitio"}  # el texto nuevo se recalcula
    assert client.get(f"/api/workbooks/{wb['id']}/history").json()[0]["kind"] == "link"
    # Deshacer devuelve la celda exacta de antes.
    apply(client, wb, *res["inverse"], kind="undo")
    assert cell_at(client, wb, s1, 0, 0) == {"r": 0, "c": 0, "i": None, "v": None, "s": {"b": True}}

    # Sin texto deja el contenido; un texto que parece fórmula o número queda como texto.
    apply(client, wb, put(s1, (2, 0, "Precio")), link(s1, (2, 0, 2, 0), target={"u": "ana@ejemplo.com"}))
    assert cell_at(client, wb, s1, 2, 0)["i"] == "Precio"
    assert cell_at(client, wb, s1, 2, 0)["s"]["lk"] == {"u": "mailto:ana@ejemplo.com"}
    apply(client, wb, link(s1, (3, 0, 3, 0), target={"u": "https://x.mx"}, text="=1+1"))
    assert cell_at(client, wb, s1, 3, 0)["v"] == {"t": "s", "v": "=1+1"}

    # Quitar el vínculo quita también su azul subrayado, y deja lo demás (otro color de letra se queda).
    apply(client, wb, link(s1, (0, 0, 0, 0), target={"u": "https://ejemplo.com"}))
    apply(client, wb, link(s1, (0, 0, 0, 0), target=None))
    assert cell_at(client, wb, s1, 0, 0)["s"] == {"b": True}
    apply(client, wb, {"type": "style", "sheet": s1, "ranges": [[2, 0, 2, 0]], "patch": {"fc": "#FF0000"}})
    apply(client, wb, link(s1, (2, 0, 2, 0), target=None))
    assert cell_at(client, wb, s1, 2, 0)["s"] == {"fc": "#FF0000"}


def test_places_in_the_workbook_ranges_and_unsafe_addresses(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    place = {"l": "'Hoja 2'!B3:C4", "t": "Ir al resumen"}
    apply(client, wb, link(s1, (0, 0, 1, 1), (5, 5, 5, 5), target=place))
    got = cells(client, wb, s1, (0, 0, 5, 5))
    assert {k: v["s"]["lk"] for k, v in got.items()} == {k: place for k in [(0, 0), (0, 1), (1, 0), (1, 1), (5, 5)]}
    # Un texto solo va con una celda; las direcciones que no se abren sin riesgo se rechazan sin cambios.
    apply(client, wb, link(s1, (0, 0, 1, 1), target=place, text="Varios"), status=422)
    for bad in (
        {"u": "javascript:alert(1)"},
        {"u": "file:///C:/datos.xlsx"},
        {"u": "data:text/html,hola"},
        {"u": "../otro.xlsx"},
        {"u": "https://a.mx", "l": "A1"},
        {},
        {"l": "A1\x07"},
        {"u": "https://a.mx", "t": "x" * 256},
    ):
        apply(client, wb, link(s1, (9, 0, 9, 0), target=bad), status=422)
    assert cell_at(client, wb, s1, 9, 0) == {}
    # Tampoco por la vía del formato.
    patch = {"type": "style", "sheet": s1, "ranges": [[9, 0, 9, 0]], "patch": {"lk": {"u": "javascript:x"}}}
    apply(client, wb, patch, status=422)


@pytest.mark.parametrize(
    ("raw", "saved"),
    [
        ("https://ejemplo.com/a b", "https://ejemplo.com/a%20b"),
        ("HTTP://ejemplo.com", "http://ejemplo.com"),
        ("www.ejemplo.com/precios?x=1", "https://www.ejemplo.com/precios?x=1"),
        ("ejemplo.com.mx", "https://ejemplo.com.mx"),
        ("ana@ejemplo.com", "mailto:ana@ejemplo.com"),
        ("mailto:ana@ejemplo.com?subject=Hola", "mailto:ana@ejemplo.com?subject=Hola"),
        ("tel:+525512345678", "tel:+525512345678"),
        ("ftp://archivos.ejemplo.com", "ftp://archivos.ejemplo.com"),
        ("javascript:alert(1)", None),
        ("vbscript:x", None),
        ("http:ejemplo.com", None),
        ("ejemplo", None),
        ("C:\\datos\\libro.xlsx", None),
        ("\\\\servidor\\carpeta", None),
        ("https://a.mx/\nb", None),
    ],
)
def test_addresses_like_excel_but_only_safe_ones(raw, saved):
    assert links.address(raw) == saved


def test_links_move_with_their_cells_and_how_clearing_and_pasting_treat_them(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "Nombre"), (1, 0, "b"), (2, 0, "a")))
    apply(client, wb, link(s1, (1, 0, 1, 0), target={"u": "https://b.mx"}))
    # Ordenar y luego insertar una fila arriba: el vínculo sigue a su celda.
    apply(client, wb, sort(s1, [0, 0, 2, 0], key(0), header=True))
    apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 1})
    assert cell_at(client, wb, s1, 3, 0)["i"] == "b"
    assert cell_at(client, wb, s1, 3, 0)["s"]["lk"] == {"u": "https://b.mx"}
    # Copiar todo lo lleva; pegar solo formatos (y la brocha) no, y deja el vínculo que ya tenía el destino.
    apply(client, wb, {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [3, 0, 3, 0], "dst": [3, 2, 3, 2]})
    assert cell_at(client, wb, s1, 3, 2)["s"]["lk"] == {"u": "https://b.mx"}
    apply(client, wb, link(s1, (6, 0, 6, 0), target={"u": "https://destino.mx"}))
    fmt = {"type": "copy", "sheet": s1, "src_sheet": s1, "src": [3, 0, 3, 0], "what": "formats"}
    apply(client, wb, {**fmt, "dst": [6, 0, 6, 0]}, {**fmt, "dst": [7, 0, 7, 0]})
    assert cell_at(client, wb, s1, 6, 0)["s"] == {**LOOK, "lk": {"u": "https://destino.mx"}}
    assert cell_at(client, wb, s1, 7, 0)["s"] == LOOK
    # Borrar formatos conserva el vínculo (se va el azul); borrar el contenido también; borrar todo lo quita.
    apply(client, wb, {"type": "clear", "sheet": s1, "range": [3, 0, 3, 0], "what": "formats"})
    assert cell_at(client, wb, s1, 3, 0)["s"] == {"lk": {"u": "https://b.mx"}}
    apply(client, wb, {"type": "clear", "sheet": s1, "range": [3, 0, 3, 0], "what": "contents"})
    assert cell_at(client, wb, s1, 3, 0) == {"r": 3, "c": 0, "i": None, "v": None, "s": {"lk": {"u": "https://b.mx"}}}
    apply(client, wb, {"type": "clear", "sheet": s1, "range": [3, 0, 3, 2], "what": "all"})
    assert cells(client, wb, s1, (3, 0, 3, 2)) == {}


def test_only_the_visible_rows_and_the_viewer_cannot(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "Tipo"), (1, 0, "a"), (2, 0, "b"), (3, 0, "a")))
    apply(client, wb, on(s1, (0, 0, 3, 0)), col(s1, 0, values("a")))
    apply(client, wb, link(s1, (1, 0, 3, 0), target={"u": "https://a.mx"}, visible=True))
    assert [bool((cell_at(client, wb, s1, r, 0).get("s") or {}).get("lk")) for r in (1, 2, 3)] == [True, False, True]

    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    r = viewer.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [link(s1, (5, 5, 5, 5), target=None)]})
    assert r.status_code == 403
    r = viewer.send(
        "POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [link(s1, (6, 6, 6, 6), target={"u": "https://a.mx"})]}
    )
    assert r.status_code == 403
    assert cell_at(client, wb, s1, 6, 6) == {}
