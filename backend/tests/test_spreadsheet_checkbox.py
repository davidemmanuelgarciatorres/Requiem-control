"""Insertar → Casilla e Imagen en celda: dos claves del formato de la celda (`cb` e `im`)."""

import io

from openpyxl import load_workbook

from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_drawings import png, send_image, undo
from tests.test_spreadsheet_files import export


def style(sheet, rng, **patch):
    return {"type": "style", "sheet": sheet, "ranges": [list(rng)], "patch": patch}


def test_checkboxes_are_a_format_with_true_and_false_values(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    # Las casillas son formato; las celdas vacías quedan en FALSO (lo manda la página en el mismo cambio).
    res = apply(client, wb, style(s, (0, 0, 2, 0), cb=True), put(s, (0, 0, "FALSO"), (1, 0, "FALSO"), (2, 0, "FALSO")))
    got = cells(client, wb, s, (0, 0, 2, 0))
    assert all(got[(r, 0)]["s"] == {"cb": True} and got[(r, 0)]["v"] == {"t": "b", "v": False} for r in range(3))
    # Marcar es escribir VERDADERO; las fórmulas las cuentan como cualquier lógico.
    apply(client, wb, put(s, (1, 0, "VERDADERO")), put(s, (0, 1, "=CONTAR.SI(A1:A3,VERDADERO)")))
    assert cells(client, wb, s, (0, 1, 0, 1))[(0, 1)]["v"]["v"] == 1
    # Quitarla (`false` o null) deja el valor; deshacer el primer cambio quita casillas y valores juntos.
    apply(client, wb, style(s, (2, 0, 2, 0), cb=False))
    assert cells(client, wb, s, (2, 0, 2, 0))[(2, 0)].get("s") is None
    undo(client, wb, res)
    assert (0, 0) not in cells(client, wb, s, (0, 0, 0, 0))
    assert apply(client, wb, style(s, (0, 0, 0, 0), cb="sí"), status=422)["error"]["code"]


def test_checkboxes_and_images_in_cells_export_their_values(client):
    client.register("ana@example.com")
    wb, s = new_book(client)
    img = send_image(client, wb, png()).json()["id"]
    apply(
        client,
        wb,
        style(s, (0, 0, 0, 0), cb=True),
        put(s, (0, 0, "VERDADERO")),
        style(s, (1, 1, 1, 1), im={"id": img, "alt": "Logo"}),
    )
    got = cells(client, wb, s, (1, 1, 1, 1))
    assert got[(1, 1)]["s"]["im"] == {"id": img, "alt": "Logo"}
    # Un identificador que no es de imagen se rechaza.
    assert apply(client, wb, style(s, (2, 2, 2, 2), im={"id": "x"}), status=422)["error"]["code"]
    # En XLSX van los valores (la casilla como VERDADERO); el archivo se abre sin problemas.
    book = load_workbook(io.BytesIO(export(client, wb["id"]).content))
    assert book.active["A1"].value is True
