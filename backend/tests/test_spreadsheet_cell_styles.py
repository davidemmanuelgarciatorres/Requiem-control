"""REQUIEM Spreadsheet — fase 4: estilos de celda integrados de Excel (Inicio → Estilos de celda).

Aplicar un estilo cambia solo las partes del formato que incluye (y con lo que dice el estilo; lo que no dice vuelve a
lo predeterminado), deja las demás como estaban y la celda recuerda el estilo; «Normal» deja la celda sin formato.
"""

from pathlib import Path

import pytest

from app.sheets import cell_styles
from app.sheets.styles import StylePatch
from tests.test_ai_gateway import org_id
from tests.test_spreadsheet import apply, cells, new_book, put
from tests.test_spreadsheet_filter import col, on, values

DATA_TS = Path(__file__).parents[2] / "frontend/src/features/spreadsheet/model/cellStyleData.ts"


def style_at(client, wb, sheet, r, c):
    return (cells(client, wb, sheet, (r, c, r, c)).get((r, c)) or {}).get("s")


def cell_style(sheet, name, *ranges, **extra):
    return {"type": "cell_style", "sheet": sheet, "ranges": [list(x) for x in ranges], "name": name, **extra}


def test_a_style_replaces_only_the_parts_it_includes_and_the_cell_remembers_it(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    thin = {"s": "thin", "c": "#8590A3"}
    own = {"b": True, "fs": 14, "nf": "0.00", "ha": "center", "bb": thin, "bg": "#112233"}
    apply(client, wb, put(s1, (0, 0, "1234.5")), {"type": "style", "sheet": s1, "ranges": [[0, 0, 0, 0]], "patch": own})
    # «Bueno» incluye fuente y relleno: se van la negrita y el tamaño, cambian el color y el relleno; se quedan el
    # formato de número, la alineación y el borde.
    res = apply(client, wb, cell_style(s1, "Good", (0, 0, 1, 1)))
    assert style_at(client, wb, s1, 0, 0) == {
        "nf": "0.00",
        "ha": "center",
        "bb": thin,
        "fc": "#006100",
        "bg": "#C6EFCE",
        "cn": "Good",
    }
    assert style_at(client, wb, s1, 1, 1) == {"fc": "#006100", "bg": "#C6EFCE", "cn": "Good"}
    assert client.get(f"/api/workbooks/{wb['id']}/history").json()[0]["kind"] == "format"
    # Deshacer devuelve el formato exacto de antes.
    apply(client, wb, *res["inverse"], kind="undo")
    assert style_at(client, wb, s1, 0, 0) == own
    assert style_at(client, wb, s1, 1, 1) is None

    # «Millares» solo cambia el formato de número; «Título 1» cambia fuente y borde (el de abajo; los otros se van).
    apply(client, wb, cell_style(s1, "Comma", (0, 0, 0, 0)))
    after = {**own, "nf": '_-* #,##0.00_-;-* #,##0.00_-;_-* "-"??_-;_-@_-', "cn": "Comma"}
    assert style_at(client, wb, s1, 0, 0) == after
    apply(client, wb, cell_style(s1, "Heading 1", (0, 0, 0, 0)))
    assert style_at(client, wb, s1, 0, 0) == {
        "nf": after["nf"],
        "ha": "center",
        "bg": "#112233",
        "b": True,
        "fs": 15,
        "fc": "#44546A",
        "bb": {"s": "thick", "c": "#4472C4"},
        "cn": "Heading 1",
    }
    # Un cambio de formato a mano no le quita el estilo (como Excel); «Normal» deja la celda sin formato.
    apply(client, wb, {"type": "style", "sheet": s1, "ranges": [[0, 0, 0, 0]], "patch": {"i": True}})
    assert style_at(client, wb, s1, 0, 0)["cn"] == "Heading 1"
    apply(client, wb, cell_style(s1, "Normal", (0, 0, 0, 0)))
    assert style_at(client, wb, s1, 0, 0) is None
    assert cells(client, wb, s1, (0, 0, 0, 0))[(0, 0)]["i"] == "1234.5"  # el contenido no se toca


def test_several_ranges_only_the_visible_rows_and_bad_requests(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "Tipo"), (1, 0, "a"), (2, 0, "b"), (3, 0, "a")))
    apply(client, wb, on(s1, (0, 0, 3, 0)), col(s1, 0, values("a")))
    apply(client, wb, cell_style(s1, "Bad", (1, 0, 3, 0), (5, 5, 5, 5), visible=True))
    assert [(style_at(client, wb, s1, r, 0) or {}).get("cn") for r in (1, 2, 3)] == ["Bad", None, "Bad"]
    assert style_at(client, wb, s1, 5, 5)["cn"] == "Bad"
    # Un estilo que no existe, o una celda que diga tener uno que no existe, se rechazan sin cambios.
    bad = apply(client, wb, cell_style(s1, "Inventado", (0, 0, 0, 0)), status=422)
    assert bad["error"]["code"]
    patch = {"type": "style", "sheet": s1, "ranges": [[0, 0, 0, 0]], "patch": {"cn": "Inventado"}}
    apply(client, wb, patch, status=422)
    apply(client, wb, {**patch, "patch": {"cn": "Normal"}}, status=422)  # «Normal» no se guarda: es no tener estilo
    assert style_at(client, wb, s1, 0, 0) is None


def test_the_viewer_cannot_apply_styles(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    r = viewer.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [cell_style(s1, "Good", (0, 0, 0, 0))]})
    assert r.status_code == 403
    assert style_at(client, wb, s1, 0, 0) is None


@pytest.mark.parametrize("style", cell_styles.STYLES, ids=lambda s: s.name)
def test_every_style_is_a_valid_format_within_its_parts(style):
    patch = cell_styles.patch_for(style.name)
    StylePatch.model_validate(patch)  # colores, bordes y códigos válidos
    allowed = {key for part in style.includes for key in cell_styles.PARTS[part]}
    assert set(style.look) <= allowed
    assert set(patch) == allowed | {"cn"}


def test_the_catalog_matches_excel_and_the_gallery_data_is_in_sync():
    assert len(cell_styles.STYLES) == 47  # 4 + 8 + 6 + 24 + 5, como la galería de Excel
    assert len({s.builtin for s in cell_styles.STYLES}) == 47
    assert [s.name for s in cell_styles.STYLES if s.group == "goodBad"] == ["Normal", "Bad", "Good", "Neutral"]
    # Los tres cambios de Excel 2013+ sobre el estándar de 2006.
    assert cell_styles.BY_NAME["Title"].look == {"fs": 18, "fc": "#44546A"}
    assert cell_styles.BY_NAME["Neutral"].look["fc"] == "#9C5700"
    assert cell_styles.BY_NAME["60% - Accent1"].look["fc"] == "#000000"
    assert cell_styles.BY_BUILTIN[37].name == "Accent3"
    assert DATA_TS.read_text() == cell_styles.typescript()
