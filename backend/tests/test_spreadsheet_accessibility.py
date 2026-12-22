"""Revisar → Comprobar accesibilidad: errores, advertencias y sugerencias del libro, con el lugar de cada caso."""

from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_drawings import image_obj, png, send_image, shape
from tests.test_spreadsheet_links import link
from tests.test_spreadsheet_tables import add as table
from tests.test_spreadsheet_tables import tables, update


def check(client, wb, status=200):
    r = client.get(f"/api/workbooks/{wb['id']}/accessibility")
    assert r.status_code == status, r.text
    return r.json()


def codes(report):
    return [(x["code"], x["severity"], x.get("r"), x.get("c")) for x in report["issues"]]


def test_a_clean_workbook_only_suggests_naming_the_sheet(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(client, wb, put(s, (0, 0, "Producto"), (1, 0, "Uno")))
    report = check(client, wb)
    assert codes(report) == [("sheet_name", "tip", None, None)]
    assert report["counts"] == {"error": 0, "warning": 0, "tip": 1}
    apply(client, wb, {"type": "sheet_rename", "sheet": s, "name": "Ventas de enero"})
    assert check(client, wb)["issues"] == []


def test_finds_alt_text_headers_contrast_merges_and_link_text(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    apply(client, wb, {"type": "sheet_rename", "sheet": s, "name": "Datos"})
    img = send_image(client, wb, png()).json()["id"]
    apply(
        client,
        wb,
        {
            "type": "objects_put",
            "sheet": s,
            "objects": [image_obj(img, name="Imagen 1"), shape(alt="Flecha a la meta")],
        },
        {"type": "style", "sheet": s, "ranges": [[5, 5, 5, 5]], "patch": {"im": {"id": img}}},
        put(s, (10, 0, "Gris claro"), (10, 1, "Negro"), (11, 0, "Grande"), (20, 0, "https://example.com")),
        {"type": "style", "sheet": s, "ranges": [[10, 0, 10, 0]], "patch": {"fc": "#BBBBBB"}},
        {"type": "style", "sheet": s, "ranges": [[10, 1, 10, 1]], "patch": {"fc": "#000000", "bg": "#FFFF00"}},
        {"type": "style", "sheet": s, "ranges": [[11, 0, 11, 0]], "patch": {"fc": "#888888", "fs": 20}},
        link(s, (20, 0, 20, 0), target={"u": "https://example.com"}),
        {"type": "merge", "sheet": s, "range": [30, 0, 30, 3]},
        put(s, (40, 0, "1"), (41, 0, "2")),
        table(s, (40, 0, 41, 0)),
    )
    # Diseño de tabla → sin «Fila de encabezado».
    apply(client, wb, update(s, tables(client, wb, s)[0]["id"], header=False))
    report = check(client, wb)
    got = codes(report)
    # Errores primero: la imagen sin texto alternativo (la forma sí lo tiene), la de la celda F6 y la tabla.
    assert got[:3] == [("alt_text", "error", 1, 1), ("table_header", "error", 41, 0), ("alt_text", "error", 5, 5)]
    assert ("contrast", "warning", 10, 0) in got  # gris claro sobre blanco
    assert ("contrast", "warning", 10, 1) not in got  # negro sobre amarillo se lee bien
    assert ("contrast", "warning", 11, 0) not in got  # texto grande: basta 3:1
    assert ("merged", "warning", 30, 0) in got and ("link_text", "warning", 20, 0) in got
    assert report["counts"] == {"error": 3, "warning": 3, "tip": 0}
    obj = next(x for x in report["issues"] if x.get("object"))
    assert obj["name"] == "Imagen 1" and obj["sheet"] == s and obj["sheet_name"] == "Datos"


def test_other_organizations_cannot_check(client, make_client):
    client.register("ana@example.com")
    wb, _ = new_book(client)
    other = make_client()
    other.register("eve@example.com")
    check(other, wb, status=404)
