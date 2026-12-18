"""REQUIEM Spreadsheet — fase 4: objetos de dibujo (imágenes, formas, cuadros de texto e íconos) e imágenes en celda.

Las imágenes se revisan y se vuelven a codificar sin metadatos en el servidor; los objetos se anclan a una celda, se
mueven con ella al insertar o eliminar filas y columnas, tienen orden (de abajo hacia arriba) y se deshacen como
cualquier cambio. Otra organización no ve las imágenes y quien solo puede ver el libro no las cambia.
"""

import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest
from openpyxl import Workbook as XWorkbook
from PIL import Image

from app.sheets import drawings as dw
from tests.test_ai_gateway import org_id
from tests.test_spreadsheet import apply, new_book, put
from tests.test_spreadsheet_files import SOFFICE, export, libreoffice_convert, upload, warning, xlsx_bytes
from tests.test_spreadsheet_formats import book_meta


def png(w=40, h=30, color=(200, 30, 30, 255), exif=False, fmt="PNG"):
    img = Image.new("RGBA" if fmt == "PNG" else "RGB", (w, h), color if fmt == "PNG" else color[:3])
    buf = io.BytesIO()
    kw = {}
    if exif:
        data = Image.Exif()
        data[0x010F] = "CamaraSecreta"  # fabricante
        data[0x0112] = 6  # orientación: girada 90°
        kw["exif"] = data.tobytes()
    img.save(buf, format=fmt, **kw)
    return buf.getvalue()


def send_image(client, wb, content, name="foto.png"):
    headers = {"X-CSRF-Token": client.csrf} if client.csrf else {}
    return client.http.post(f"/api/workbooks/{wb['id']}/images", files={"file": (name, content)}, headers=headers)


def image_obj(image, oid="i1", r=1, c=1, **kw):
    return {"id": oid, "kind": "image", "image": image, "r": r, "c": c, "x": 4, "y": 2, "w": 80, "h": 60, **kw}


def shape(oid="s1", r=0, c=0, **kw):
    return {"id": oid, "kind": "shape", "shape": "roundRect", "r": r, "c": c, "w": 120, "h": 50, **kw}


def objects(client, wb, index=0):
    return book_meta(client, wb)["sheets"][index]["objects"]


def undo(client, wb, res):
    return apply(client, wb, *res["inverse"], kind="undo")


def test_drawings_module():
    s = dw.validate(shape(text="Hola"))
    assert s["fill"] is None and s["line"] is None and s["font"]["sz"] == 11 and s["rot"] == 0
    line = dw.validate(shape(shape="arrow", fill="#FF0000", text="no"))
    assert line["fill"] is None and line["text"] == ""  # una línea no tiene relleno ni texto
    for bad in (
        shape(shape="unicorn"),
        shape(fill="red"),
        shape(id="tiene espacios"),
        shape(w=0),
        {"id": "x", "kind": "icon", "icon": "no-existe", "r": 0, "c": 0, "w": 10, "h": 10},
        {"id": "x", "kind": "chart", "r": 0, "c": 0, "w": 10, "h": 10},
        shape(extra=1),
    ):
        with pytest.raises(ValueError):
            dw.validate(bad)
    objs = [dw.validate(shape("a", r=2, c=1, y=5)), dw.validate(shape("b", r=6, c=3, x=7))]
    assert [(o["r"], o["c"]) for o in dw.shift(objs, "row", 3, 2, True)] == [(2, 1), (8, 3)]
    moved = dw.shift(objs, "row", 1, 3, False)  # se elimina la fila de «a»: queda al inicio de la que sigue
    assert [(o["r"], o["y"]) for o in moved] == [(1, 0), (3, 0)]
    assert [(o["c"], o["x"]) for o in dw.shift(objs, "col", 3, 1, False)] == [(1, 0), (3, 0)]
    assert dw.shift(objs, "row", 0, 1, True, band=(0, 5)) == objs  # desplazar celdas no los mueve
    assert dw.load([*objs, objs[0], {"id": "roto"}]) == objs
    assert [(o["r"], o["c"]) for o in dw.inside(objs, 4, 2)] == [(2, 1), (3, 1)]
    assert dw.next_name([{**objs[0], "name": "Imagen 1"}], "Imagen") == "Imagen 2"


def test_icon_catalog_matches_the_sheet():
    path = Path(__file__).resolve().parents[2] / "frontend/src/features/spreadsheet/model/icons.ts"
    names = re.findall(r"^\s+'([a-z0-9-]+)': ", path.read_text(encoding="utf-8"), re.M)
    assert tuple(names) == dw.ICONS


def test_images_are_checked_cleaned_and_kept_once(client, make_client):
    client.register("ana@example.com")
    wb, _ = new_book(client)
    res = send_image(client, wb, png(40, 30, exif=True))
    assert res.status_code == 201, res.text
    first = res.json()
    assert first["mime"] == "image/png" and (first["width"], first["height"]) == (30, 40)  # girada como la cámara
    got = client.get(f"/api/workbooks/{wb['id']}/images/{first['id']}")
    assert got.status_code == 200 and got.headers["content-type"] == "image/png"
    assert "immutable" in got.headers["cache-control"] and got.headers["x-content-type-options"] == "nosniff"
    assert b"CamaraSecreta" not in got.content  # sin metadatos de la foto original
    with Image.open(io.BytesIO(got.content)) as back:
        assert back.size == (30, 40) and not back.getexif()
    assert send_image(client, wb, png(40, 30, exif=True)).json()["id"] == first["id"]  # la misma, una sola vez
    jpg = send_image(client, wb, png(fmt="JPEG"), "f.jpg").json()
    webp = send_image(client, wb, png(fmt="WEBP", color=(0, 0, 255, 255)), "f.webp").json()
    assert jpg["mime"] == "image/jpeg" and webp["mime"] == "image/png"  # Excel no abre WebP
    big = Image.new("RGB", (5000, 100), (1, 2, 3))
    buf = io.BytesIO()
    big.save(buf, format="PNG")
    assert send_image(client, wb, buf.getvalue()).json()["width"] == 4096  # se reduce a 4096 px
    for content, code, status in (
        (b"no es una imagen", "sheet.image_invalid", 422),
        (b"", "sheet.image_empty", 422),
        (b"\x89PNG" + b"0" * (5 * 1024 * 1024), "sheet.image_too_large", 413),
    ):
        bad = send_image(client, wb, content)
        assert bad.status_code == status and bad.json()["error"]["code"] == code
    tiff = io.BytesIO()
    Image.new("RGB", (4, 4)).save(tiff, format="TIFF")
    assert send_image(client, wb, tiff.getvalue()).json()["error"]["code"] == "sheet.image_format"
    # Otra organización no la ve; un Observador la ve pero no sube imágenes.
    other = make_client()
    other.register("beto@example.com")
    assert other.get(f"/api/workbooks/{wb['id']}/images/{first['id']}").status_code == 404
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    assert viewer.get(f"/api/workbooks/{wb['id']}/images/{first['id']}").status_code == 200
    assert send_image(viewer, wb, png()).status_code == 403
    assert client.get(f"/api/workbooks/{wb['id']}/images/00000000-0000-0000-0000-000000000000").status_code == 404


def test_objects_put_replace_delete_order_move_and_undo(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    image = send_image(client, wb, png()).json()["id"]
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [image_obj(image, name="Imagen 1")]})
    assert objects(client, wb)[0]["image"] == image and objects(client, wb)[0]["name"] == "Imagen 1"
    history = client.get(f"/api/workbooks/{wb['id']}/history").json()
    assert history[0]["kind"] == "objects"
    texto = {**shape("t1", text="Ventas"), "kind": "text", "fill": "#FFFFFF", "line": "#1F4E79"}
    icon = {"id": "ic", "kind": "icon", "icon": "trending-up", "r": 0, "c": 4, "w": 32, "h": 32}
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [shape(), texto, icon]})
    assert [o["id"] for o in objects(client, wb)] == ["i1", "s1", "t1", "ic"]
    # Reemplazar en su lugar (mover y cambiar el texto) y deshacerlo
    moved = apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [{**texto, "r": 5, "text": "Gastos"}]})
    assert [(o["id"], o["r"]) for o in objects(client, wb)][2] == ("t1", 5)
    undo(client, wb, moved)
    assert objects(client, wb)[2]["text"] == "Ventas" and objects(client, wb)[2]["r"] == 0
    # Eliminar dos y deshacer: vuelven a su lugar en el orden
    gone = apply(client, wb, {"type": "objects_delete", "sheet": s1, "ids": ["i1", "t1"]})
    assert [o["id"] for o in objects(client, wb)] == ["s1", "ic"]
    undo(client, wb, gone)
    assert [o["id"] for o in objects(client, wb)] == ["i1", "s1", "t1", "ic"]
    # Traer al frente / enviar al fondo
    order = apply(client, wb, {"type": "objects_order", "sheet": s1, "ids": ["ic", "t1", "s1", "i1"]})
    assert [o["id"] for o in objects(client, wb)] == ["ic", "t1", "s1", "i1"]
    undo(client, wb, order)
    assert [o["id"] for o in objects(client, wb)] == ["i1", "s1", "t1", "ic"]
    # Se mueven con sus celdas
    apply(client, wb, {"type": "insert_rows", "sheet": s1, "at": 0, "count": 3})
    assert [o["r"] for o in objects(client, wb)] == [4, 3, 3, 3]
    apply(client, wb, {"type": "delete_cols", "sheet": s1, "at": 0, "count": 2})
    assert [(o["c"], o["x"]) for o in objects(client, wb)] == [(0, 0), (0, 0), (0, 0), (2, 0)]
    # Agrupar es el mismo objeto con su grupo
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [{**shape(), "group": "g1"}]})
    assert objects(client, wb)[1]["group"] == "g1"
    # Al duplicar la hoja y el libro los objetos y sus imágenes viajan
    apply(client, wb, {"type": "sheet_duplicate", "sheet": s1})
    assert [o["id"] for o in objects(client, wb, 1)] == ["i1", "s1", "t1", "ic"]
    copy = client.send("POST", f"/api/workbooks/{wb['id']}/duplicate", json={}).json()
    assert objects(client, copy)[0]["image"] == image
    assert client.get(f"/api/workbooks/{copy['id']}/images/{image}").status_code == 200
    # Imagen de otro libro u otra organización: no se puede usar
    other_wb, _ = new_book(client, "Otro")
    foreign = send_image(client, other_wb, png(color=(0, 255, 0, 255))).json()["id"]
    bad = client.send(
        "POST",
        f"/api/workbooks/{wb['id']}/ops",
        json={"ops": [{"type": "objects_put", "sheet": s1, "objects": [image_obj(foreign, "x2")]}]},
    )
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "sheet.image_missing"


def test_object_errors_and_limits(client, make_client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)

    def fail(op):
        res = client.send("POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [op]})
        assert res.status_code == 422, res.text
        return res.json()["error"]["code"]

    assert fail({"type": "objects_put", "sheet": s1, "objects": [shape(shape="unicorn")]}) == "sheet.object_invalid"
    assert fail({"type": "objects_put", "sheet": s1, "objects": [shape(), shape()]}) == "sheet.object_invalid"
    assert fail({"type": "objects_put", "sheet": s1, "objects": [shape(r=5000)]}) == "sheet.invalid_range"
    assert fail({"type": "objects_delete", "sheet": s1, "ids": ["nada"]}) == "sheet.object_missing"
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [shape()]})
    assert fail({"type": "objects_order", "sheet": s1, "ids": ["s1", "otro"]}) == "sheet.object_missing"
    batch = [shape(f"b{i}", r=i % 900) for i in range(dw.MAX_PER_OP)]
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": batch})
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [{**o, "id": "c" + o["id"]} for o in batch]})
    third = [{**o, "id": "d" + o["id"]} for o in batch]
    assert fail({"type": "objects_put", "sheet": s1, "objects": third}) == "sheet.object_limit"
    viewer = make_client()
    viewer.register("vero@example.com")
    client.send("POST", "/api/organizations/current/members", json={"email": "vero@example.com", "role": "viewer"})
    viewer.send("POST", "/api/auth/switch-organization", json={"organization_id": org_id(client)})
    res = viewer.send(
        "POST", f"/api/workbooks/{wb['id']}/ops", json={"ops": [{"type": "objects_delete", "sheet": s1, "ids": ["s1"]}]}
    )
    assert res.status_code == 403


def test_image_in_a_cell(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    image = send_image(client, wb, png()).json()["id"]
    apply(client, wb, put(s1, (0, 0, "Logo")))
    res = apply(
        client,
        wb,
        {"type": "style", "sheet": s1, "ranges": [[1, 0, 1, 0]], "patch": {"im": {"id": image, "alt": "Logotipo"}}},
    )
    cells = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/cells?r0=0&c0=0&r1=2&c1=2").json()["cells"]
    cell = next(x for x in cells if x["r"] == 1)
    assert cell["s"]["im"] == {"id": image, "alt": "Logotipo"}
    undo(client, wb, res)
    cells = client.get(f"/api/workbooks/{wb['id']}/sheets/{s1}/cells?r0=0&c0=0&r1=2&c1=2").json()["cells"]
    assert all(x["r"] != 1 for x in cells)
    bad = client.send(
        "POST",
        f"/api/workbooks/{wb['id']}/ops",
        json={"ops": [{"type": "style", "sheet": s1, "ranges": [[1, 0, 1, 0]], "patch": {"im": {"id": "../etc"}}}]},
    )
    assert bad.status_code == 422


# ---- XLSX ----------------------------------------------------------------------------------------------------------

_XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def drawing_book(client):
    """Un libro con una imagen con borde, un cuadro de texto, una forma girada y oculta, una flecha volteada y un grupo
    de dos formas, con columnas y filas de otro tamaño para que las posiciones no sean triviales."""
    wb, s1 = new_book(client)
    apply(client, wb, put(s1, (0, 0, "Ventas")))
    apply(client, wb, {"type": "resize", "sheet": s1, "axis": "col", "start": 1, "end": 1, "size": 150})
    apply(client, wb, {"type": "resize", "sheet": s1, "axis": "row", "start": 2, "end": 2, "size": 40})
    image = send_image(client, wb, png(64, 48)).json()["id"]
    objs = [
        image_obj(image, "img", r=1, c=1, name="Logo", alt="Logotipo rojo", line="#00FF00", lw=2),
        {"id": "txt", "kind": "text", "r": 4, "c": 0, "x": 10, "y": 3, "w": 200, "h": 60, "name": "Nota",
         "text": "Primera línea\nSegunda", "fill": "#FFFFCC", "line": "#333333", "lw": 1.5,
         "font": {"sz": 14, "b": True, "i": True, "u": True, "color": "#1F4E79", "align": "left", "valign": "top"}},
        shape("rot", r=2, c=3, shape="star5", fill="#FFC000", rot=45, hidden=True, name="Estrella"),
        shape("arr", r=8, c=1, shape="arrow", line="#C00000", lw=3, fh=True, name="Flecha"),
        shape("g1", r=10, c=0, shape="ellipse", fill="#4472C4", group="grupo", name="Óvalo"),
        shape("g2", r=11, c=2, x=20, shape="rect", fill="#70AD47", group="grupo", text="Dentro", name="Caja"),
    ]  # fmt: skip
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": objs})
    return wb, s1, image


def same_place(a, b, tol=1):
    return a["r"] == b["r"] and a["c"] == b["c"] and abs(a["x"] - b["x"]) <= tol and abs(a["y"] - b["y"]) <= tol


def test_xlsx_objects_round_trip(client):
    client.register("ana@example.com")
    wb, _s1, _image = drawing_book(client)
    before = {o["name"]: o for o in objects(client, wb)}
    content = export(client, wb["id"]).content
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        names = zf.namelist()
        assert "xl/drawings/drawing1.xml" in names and any(n.startswith("xl/media/image") for n in names)
        assert "drawing" in zf.read("[Content_Types].xml").decode()
        root = ElementTree.fromstring(zf.read("xl/drawings/drawing1.xml"))  # noqa: S314 - lo escribió REQUIEM
    anchors = list(root)
    assert len(anchors) == 5 and all(a.tag == f"{_XDR}oneCellAnchor" for a in anchors)  # el grupo es uno
    kinds = [
        next(c for c in a if c.tag != f"{_XDR}from" and c.tag != f"{_XDR}ext").tag.removeprefix(_XDR) for a in anchors
    ]
    assert kinds == ["pic", "sp", "sp", "cxnSp", "grpSp"]  # en orden Z
    first = anchors[0].find(f"{_XDR}from")
    assert [first.find(f"{_XDR}{t}").text for t in ("col", "colOff", "row", "rowOff")] == [
        "1",
        str(4 * 9525),
        "1",
        str(2 * 9525),
    ]
    star = anchors[2].find(f"{_XDR}sp")
    assert star.find(f"{_XDR}nvSpPr/{_XDR}cNvPr").get("hidden") == "1"
    assert star.find(f"{_XDR}spPr/{_A}xfrm").get("rot") == str(45 * 60000)
    assert anchors[3].find(f".//{_A}tailEnd").get("type") == "triangle"

    back = upload(client, "Dibujos.xlsx", content)
    assert warning(back["report"], "objects") is None and warning(back["report"], "images_invalid") is None
    after = {o["name"]: o for o in objects(client, back["workbook"])}
    assert set(after) == set(before)
    for name, o in before.items():
        a = after[name]
        assert a["kind"] == o["kind"] and same_place(a, o), name
        assert abs(a["w"] - o["w"]) <= 1 and abs(a["h"] - o["h"]) <= 1
        for key in ("alt", "hidden", "rot", "fh", "fv", "shape", "fill", "line", "text"):
            assert a.get(key) == o.get(key), (name, key)
    assert after["Nota"]["font"] == before["Nota"]["font"] and after["Logo"]["lw"] == 2
    assert after["Óvalo"]["group"] and after["Óvalo"]["group"] == after["Caja"]["group"]
    assert after["Caja"]["font"]["align"] == "center"
    # La imagen se guardó en el libro nuevo (con otro identificador) y se puede ver.
    got = client.get(f"/api/workbooks/{back['workbook']['id']}/images/{after['Logo']['image']}")
    assert got.status_code == 200 and Image.open(io.BytesIO(got.content)).size == (64, 48)


def test_xlsx_icons_and_missing_images(client):
    client.register("ana@example.com")
    wb, s1 = new_book(client)
    pic = send_image(client, wb, png(32, 32, (31, 78, 121, 255))).json()["id"]
    icon = {"id": "ic", "kind": "icon", "icon": "rocket", "r": 0, "c": 0, "w": 48, "h": 48, "image": pic}
    bare = {"id": "ic2", "kind": "icon", "icon": "star", "r": 3, "c": 0, "w": 48, "h": 48}
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [icon, bare]})
    content = export(client, wb["id"]).content
    back = upload(client, "Iconos.xlsx", content)
    got = objects(client, back["workbook"])
    # El ícono viaja como su dibujo PNG (Excel lo ve como imagen); uno sin dibujo no se escribe.
    assert [(o["kind"], o["alt"]) for o in got] == [("image", "rocket")]
    # Solo objetos (sin celdas): igual se escribe la referencia al dibujo en la hoja.
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        assert b"<drawing" in zf.read("xl/worksheets/sheet1.xml")


def excel_like(drawing_xml: str, rels: str, media: dict[str, bytes]) -> bytes:
    """Un XLSX de openpyxl con un dibujo escrito a mano, como lo guarda Excel."""
    book = XWorkbook()
    book.active.title = "Hoja"
    book.active["A1"] = 1
    base = xlsx_bytes(book)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(base)) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = data.replace(b"</worksheet>", b'<drawing r:id="rIdDr"/></worksheet>')
                if b"xmlns:r=" not in data:
                    data = data.replace(
                        b"<worksheet ",
                        b'<worksheet xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" ',
                        1,
                    )
            elif item.filename == "[Content_Types].xml":
                data = data.replace(
                    b"</Types>",
                    b'<Default Extension="png" ContentType="image/png"/><Override PartName="/xl/drawings/drawing1.xml" '
                    b'ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/></Types>',
                )
            dst.writestr(item, data)
        dst.writestr(
            "xl/worksheets/_rels/sheet1.xml.rels",
            '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rIdDr" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" '
            'Target="../drawings/drawing1.xml"/></Relationships>',
        )
        dst.writestr("xl/drawings/drawing1.xml", drawing_xml)
        dst.writestr("xl/drawings/_rels/drawing1.xml.rels", rels)
        for path, data in media.items():
            dst.writestr(path, data)
    return out.getvalue()


_EXCEL_DRAWING = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
 xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
 xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
 xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">
 <xdr:twoCellAnchor editAs="oneCell">
  <xdr:from><xdr:col>1</xdr:col><xdr:colOff>95250</xdr:colOff><xdr:row>2</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
  <xdr:to><xdr:col>2</xdr:col><xdr:colOff>95250</xdr:colOff><xdr:row>4</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>
  <xdr:pic><xdr:nvPicPr><xdr:cNvPr id="2" name="Picture 1" descr="Foto"/><xdr:cNvPicPr/></xdr:nvPicPr>
   <xdr:blipFill><a:blip r:embed="rId1"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>
   <xdr:spPr><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic>
  <xdr:clientData/>
 </xdr:twoCellAnchor>
 <xdr:twoCellAnchor>
  <xdr:from><xdr:col>4</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>1</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
  <xdr:to><xdr:col>5</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>3</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>
  <xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="3" name="Rounded Rectangle 2"/><xdr:cNvSpPr/></xdr:nvSpPr>
   <xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="952500" cy="457200"/></a:xfrm><a:prstGeom prst="roundRect"><a:avLst/></a:prstGeom></xdr:spPr>
   <xdr:style><a:lnRef idx="2"><a:schemeClr val="accent1"><a:shade val="50000"/></a:schemeClr></a:lnRef>
    <a:fillRef idx="1"><a:schemeClr val="accent2"><a:lumMod val="75000"/></a:schemeClr></a:fillRef>
    <a:effectRef idx="0"><a:schemeClr val="accent1"/></a:effectRef><a:fontRef idx="minor"><a:schemeClr val="lt1"/></a:fontRef></xdr:style>
   <xdr:txBody><a:bodyPr rtlCol="0" anchor="ctr"/><a:lstStyle/><a:p><a:pPr algn="ctr"/><a:r><a:rPr lang="es-MX" sz="1200"/><a:t>Meta</a:t></a:r></a:p></xdr:txBody>
  </xdr:sp>
  <xdr:clientData/>
 </xdr:twoCellAnchor>
 <xdr:oneCellAnchor>
  <xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>6</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
  <xdr:ext cx="1905000" cy="952500"/>
  <xdr:grpSp><xdr:nvGrpSpPr><xdr:cNvPr id="4" name="Group 3"/><xdr:cNvGrpSpPr/></xdr:nvGrpSpPr>
   <xdr:grpSpPr><a:xfrm><a:off x="5000000" y="5000000"/><a:ext cx="1905000" cy="952500"/><a:chOff x="0" y="0"/><a:chExt cx="3810000" cy="1905000"/></a:xfrm></xdr:grpSpPr>
   <xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="5" name="Oval 4"/><xdr:cNvSpPr/></xdr:nvSpPr>
    <xdr:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1905000" cy="1905000"/></a:xfrm><a:prstGeom prst="ellipse"><a:avLst/></a:prstGeom>
     <a:solidFill><a:srgbClr val="00B050"/></a:solidFill><a:ln><a:noFill/></a:ln></xdr:spPr></xdr:sp>
   <xdr:cxnSp macro=""><xdr:nvCxnSpPr><xdr:cNvPr id="6" name="Straight Arrow Connector 5"/><xdr:cNvCxnSpPr/></xdr:nvCxnSpPr>
    <xdr:spPr><a:xfrm><a:off x="1905000" y="0"/><a:ext cx="1905000" cy="952500"/></a:xfrm><a:prstGeom prst="straightConnector1"><a:avLst/></a:prstGeom>
     <a:ln w="25400"><a:solidFill><a:srgbClr val="FF0000"/></a:solidFill><a:headEnd type="triangle"/></a:ln></xdr:spPr></xdr:cxnSp>
  </xdr:grpSp>
  <xdr:clientData/>
 </xdr:oneCellAnchor>
 <mc:AlternateContent><mc:Choice Requires="a14"><xdr:twoCellAnchor>
  <xdr:from><xdr:col>8</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>0</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
  <xdr:to><xdr:col>10</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>8</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>
  <xdr:graphicFrame macro=""><xdr:nvGraphicFramePr><xdr:cNvPr id="7" name="Region"/><xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>
   <xdr:xfrm/><a:graphic><a:graphicData uri="http://schemas.microsoft.com/office/drawing/2010/slicer"/></a:graphic></xdr:graphicFrame>
  <xdr:clientData/></xdr:twoCellAnchor></mc:Choice>
  <mc:Fallback><xdr:twoCellAnchor><xdr:from><xdr:col>8</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>0</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
  <xdr:to><xdr:col>10</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>8</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to><xdr:sp macro="" textlink="">
  <xdr:nvSpPr><xdr:cNvPr id="8" name="Fallback"/><xdr:cNvSpPr/></xdr:nvSpPr><xdr:spPr/></xdr:sp><xdr:clientData/></xdr:twoCellAnchor></mc:Fallback>
 </mc:AlternateContent>
 <xdr:oneCellAnchor>
  <xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>20</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
  <xdr:ext cx="952500" cy="952500"/>
  <xdr:pic><xdr:nvPicPr><xdr:cNvPr id="9" name="Linked"/><xdr:cNvPicPr/></xdr:nvPicPr>
   <xdr:blipFill><a:blip r:link="rId2"/></xdr:blipFill><xdr:spPr/></xdr:pic>
  <xdr:clientData/>
 </xdr:oneCellAnchor>
 <xdr:oneCellAnchor>
  <xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>24</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>
  <xdr:ext cx="952500" cy="952500"/>
  <xdr:pic><xdr:nvPicPr><xdr:cNvPr id="10" name="Broken"/><xdr:cNvPicPr/></xdr:nvPicPr>
   <xdr:blipFill><a:blip r:embed="rId3"/></xdr:blipFill><xdr:spPr/></xdr:pic>
  <xdr:clientData/>
 </xdr:oneCellAnchor>
</xdr:wsDr>"""

_EXCEL_RELS = """<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image1.png"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="https://ejemplo.com/x.png" TargetMode="External"/>
<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="../media/image2.png"/>
</Relationships>"""


def test_an_excel_drawing_with_anchors_styles_groups_and_unsupported_parts(client):
    client.register("ana@example.com")
    media = {"xl/media/image1.png": png(50, 40, exif=True), "xl/media/image2.png": b"no es una imagen"}
    res = upload(client, "Excel.xlsx", excel_like(_EXCEL_DRAWING, _EXCEL_RELS, media))
    got = {o["name"]: o for o in objects(client, res["workbook"])}
    assert set(got) == {"Picture 1", "Rounded Rectangle 2", "Oval 4", "Straight Arrow Connector 5"}
    pic = got["Picture 1"]
    # twoCellAnchor: de B3 + 10 px a C5 + 10 px (columnas de 100 px y filas de 24 px).
    assert (pic["r"], pic["c"], pic["x"], pic["y"], pic["w"], pic["h"]) == (2, 1, 10, 0, 100, 48)
    assert pic["alt"] == "Foto"
    box = got["Rounded Rectangle 2"]
    assert box["shape"] == "roundRect" and box["text"] == "Meta" and box["font"]["sz"] == 12
    # Colores del estilo de la forma con el tema del archivo (openpyxl escribe el de Office 2007): accent2 (C0504D) al
    # 75 % de luminosidad y accent1 (4F81BD) a la mitad en RGB lineal, los mismos que muestra Excel.
    assert box["fill"] == "#953735" and box["line"] == "#385D8A" and box["font"]["color"] == "#FFFFFF"
    oval, arrow = got["Oval 4"], got["Straight Arrow Connector 5"]
    assert oval["group"] == arrow["group"] and oval["group"]
    # El grupo mide 200 × 100 px y sus hijos se dibujaron en un espacio el doble de grande: quedan a la mitad.
    assert (oval["r"], oval["c"], oval["w"], oval["h"], oval["fill"], oval["line"]) == (6, 0, 100, 100, "#00B050", None)
    # A mide 64 px (el ancho predeterminado del archivo), así que 100 px desde el borde caen en B + 36 px.
    assert (arrow["c"], arrow["x"], arrow["w"], arrow["h"]) == (1, 36, 100, 50)
    assert arrow["shape"] == "arrow" and arrow["line"] == "#FF0000" and arrow["lw"] == 2
    assert arrow["fh"] and arrow["fv"]  # la punta estaba al inicio
    assert set(warning(res["report"], "objects")["items"]) == {"slicer", "linked_image"}
    assert warning(res["report"], "images_invalid")["items"] == ["image_invalid"]
    stored = client.get(f"/api/workbooks/{res['workbook']['id']}/images/{pic['image']}")
    assert b"Exif" not in stored.content  # también las imágenes importadas se limpian


def test_objects_are_not_brought_into_a_cell(client):
    client.register("ana@example.com")
    wb, _s1, _ = drawing_book(client)
    content = export(client, wb["id"]).content
    target, s2 = new_book(client)
    headers = {"X-CSRF-Token": client.csrf} if client.csrf else {}
    r = client.http.post(
        f"/api/workbooks/{target['id']}/import",
        files={"file": ("Dibujos.xlsx", content)},
        data={"mode": "here", "sheet": s2},
        headers=headers,
    )
    assert r.status_code in (200, 201), r.text
    assert warning(r.json()["report"], "objects_here")["count"] == 6
    assert objects(client, target) == []
    r = client.http.post(
        f"/api/workbooks/{target['id']}/import",
        files={"file": ("Dibujos.xlsx", content)},
        data={"mode": "sheets", "sheet": s2},
        headers=headers,
    )
    assert r.status_code in (200, 201), r.text
    assert len(objects(client, target, 1)) == 6


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_opens_the_objects(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1, _ = drawing_book(client)
    content = export(client, wb["id"]).content
    ods = libreoffice_convert(tmp_path, content, "Dibujos.xlsx", "ods")
    with zipfile.ZipFile(io.BytesIO(ods)) as zf:
        xml = zf.read("content.xml").decode()
        assert any(n.startswith("Pictures/") for n in zf.namelist())
    for text in ("Primera línea", "Dentro", "Logotipo rojo"):
        assert text in xml
    assert xml.count("<draw:g") >= 1

    # El ODS de LibreOffice: la imagen viene anclada a su celda (B2 + 4 × 2 px) y las formas todavía no se leen.
    back = upload(client, "DeLibreOffice.ods", ods)
    got = objects(client, back["workbook"])
    assert [(o["name"], o["r"], o["c"], round(o["x"]), round(o["y"]), o["alt"]) for o in got] == [
        ("Logo", 1, 1, 4, 2, "Logotipo rojo")
    ]
    assert warning(back["report"], "objects")["items"] == ["shape"]


# ---- ODS -----------------------------------------------------------------------------------------------------------


def test_ods_images_round_trip(client):
    client.register("ana@example.com")
    wb, s1, _ = drawing_book(client)
    pic = send_image(client, wb, png(20, 20, (0, 0, 255, 255))).json()["id"]
    icon = {"id": "ic", "kind": "icon", "icon": "rocket", "r": 14, "c": 2, "x": 3, "y": 1, "w": 32, "h": 32}
    apply(client, wb, {"type": "objects_put", "sheet": s1, "objects": [{**icon, "image": pic}]})
    content = export(client, wb["id"], "ods").content
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        pictures = [n for n in zf.namelist() if n.startswith("Pictures/")]
        assert len(pictures) == 2
        assert all(p in zf.read("META-INF/manifest.xml").decode() for p in pictures)
        assert re.search(r"<table:table-cell[^>]*><draw:frame", zf.read("content.xml").decode())  # en su celda
    back = upload(client, "Dibujos.ods", content)
    got = objects(client, back["workbook"])
    # Solo las imágenes (y el ícono, como imagen) viajan en ODS, en su orden y en su celda.
    assert [(o["kind"], o["r"], o["c"], round(o["x"]), round(o["y"]), o["w"], o["h"]) for o in got] == [
        ("image", 1, 1, 4, 2, 80, 60),
        ("image", 14, 2, 3, 1, 32, 32),
    ]
    assert got[0]["alt"] == "Logotipo rojo" and got[1]["alt"] == "rocket"


@pytest.mark.skipif(SOFFICE is None, reason="LibreOffice no está instalado")
def test_libreoffice_reads_our_ods_images(client, tmp_path):
    client.register("ana@example.com")
    wb, _s1, _ = drawing_book(client)
    xlsx = libreoffice_convert(tmp_path, export(client, wb["id"], "ods").content, "Dibujos.ods", "xlsx")
    back = upload(client, "DeODS.xlsx", xlsx)
    got = objects(client, back["workbook"])
    assert [(o["kind"], o["r"], o["c"], round(o["x"]), round(o["y"])) for o in got] == [("image", 1, 1, 4, 2)]
