"""Calculation Engine (fase 2): lector de fórmulas, árbol y ajuste de referencias."""

import pytest

from app.sheets.calc import rewrite as rw
from app.sheets.calc.lexer import Ref, normalize, parse_ref, quote_sheet, ref_text, tokenize
from app.sheets.calc.parser import Binary, Call, Missing, Num, ParseError, Percent, RefN, Str, Unary, parse
from app.sheets.refs import Rect


def kinds(body, decimal="."):
    return [(t.kind, t.text) for t in tokenize(body, decimal) if t.kind != "ws"]


def test_tokens_keep_every_character_and_recognize_references():
    body = 'SUMA($A$1:B2; \'Mi hoja\'!C3, Hoja2!D:D, 3:5) & "di ""hola""" + LOG10(1,5) >= -2%'
    toks = tokenize(body)
    assert "".join(t.text for t in toks) == body  # nada se pierde: así se pueden reescribir referencias
    refs = [t.ref for t in toks if t.kind == "ref"]
    assert refs[0] == Ref(None, 0, 0, 1, 1, True, True, False, False)
    assert refs[1] == Ref("Mi hoja", 2, 2, 2, 2, single=True)
    assert refs[2] == Ref("Hoja2", None, 3, None, 3)
    assert refs[3] == Ref(None, 2, None, 4, None)
    assert ("func", "LOG10") in kinds(body)  # LOG10 parece celda, pero va seguida de «(»
    assert kinds("VERDADERO + falso + TRUE()") == [
        ("bool", "VERDADERO"),
        ("op", "+"),
        ("bool", "falso"),
        ("op", "+"),
        ("func", "TRUE"),
        ("lparen", "("),
        ("rparen", ")"),
    ]
    assert kinds("#N/A&#div/0!") == [("err", "#N/A"), ("op", "&"), ("err", "#div/0!")]
    # Con coma decimal, «1,5» es un número y «;» separa argumentos.
    assert kinds("REDONDEAR(1,5;0)", ",") == [
        ("func", "REDONDEAR"),
        ("lparen", "("),
        ("num", "1,5"),
        ("sep", ";"),
        ("num", "0"),
        ("rparen", ")"),
    ]
    assert kinds("ROUND(1.5,0)") == [
        ("func", "ROUND"),
        ("lparen", "("),
        ("num", "1.5"),
        ("sep", ","),
        ("num", "0"),
        ("rparen", ")"),
    ]
    assert kinds("XFE1")[0][0] == "name"  # más allá de la columna XFD no es una celda
    assert kinds("A1048577")[0][0] == "name"


def test_excel_precedence():
    assert parse("=-2^2") == Binary("^", Unary("-", Num(2)), Num(2))  # Excel: (−2)² = 4
    assert parse("=2^3^2") == Binary("^", Binary("^", Num(2), Num(3)), Num(2))
    assert parse("=1+2*3") == Binary("+", Num(1), Binary("*", Num(2), Num(3)))
    assert parse("=1&2=3") == Binary("=", Binary("&", Num(1), Num(2)), Num(3))
    assert parse("=50%*2") == Binary("*", Percent(Num(50)), Num(2))
    assert parse('=SI(A1;;"no")') == Call("SI", (RefN(Ref(None, 0, 0, 0, 0, single=True)), Missing(), Str("no")))
    assert parse("=SUM()") == Call("SUM", ())
    assert parse("=(1)") == Num(1)
    assert parse("=1,5", ",") == Num(1.5)


@pytest.mark.parametrize("bad", ["=", "=1+", "=SUM(1", "=(1", "=1)", "=1 2", "={1,2}", '="abc', "=A1:"])
def test_invalid_formulas_raise(bad):
    with pytest.raises(ParseError):
        parse(bad)


def test_reference_text_round_trip_and_quoting():
    for text in [
        "A1",
        "$A$1",
        "A$1",
        "$A1",
        "B2:C10",
        "$A:$C",
        "3:5",
        "'Mi hoja'!A1",
        "Hoja2!$B$2:$C$3",
        "'A1'!B2",
        "'It''s'!A1",
    ]:
        sheet, _, body = text.rpartition("!")
        ref = parse_ref(sheet or None, body)
        assert ref_text(ref) == text
    assert quote_sheet("Ventas") == "Ventas" and quote_sheet("Hoja 1") == "'Hoja 1'" and quote_sheet("2026") == "'2026'"
    assert parse_ref(None, "B2:A1") == Ref(None, 0, 0, 1, 1)  # se normaliza como Excel


def test_normalize_like_excel():
    assert normalize('=suma(a1:b$2;"texto en minúsculas")+verdadero') == '=SUMA(A1:B$2;"texto en minúsculas")+VERDADERO'
    assert normalize("='mi hoja'!a1") == "='mi hoja'!A1"
    assert normalize("hola") == "hola"


def test_copy_and_fill_shift_relative_parts_only():
    f = "=SUMA(A1:$B$2;C$3;$D4;Hoja2!E5)+A:A"
    assert rw.rewrite(f, ".", rw.shift(2, 1)) == "=SUMA(B$2:$B3;D$3;$D6;Hoja2!F7)+B:B"
    assert rw.rewrite("=A1+B2", ".", rw.shift(-1, 0)) == "=#REF!+B1"  # se sale de la hoja
    assert rw.rewrite('="A1"&A1', ".", rw.shift(1, 1)) == '="A1"&B2'  # el texto no se toca
    assert rw.rewrite("=  sum( a1 )", ".", rw.shift(0, 0)) == "=  sum( a1 )"  # sin cambios: el mismo texto


def test_insert_and_delete_rows_or_columns():
    f = "=SUMA(A2:A5)+B10+$C$3+Otra!A9+A:A"
    assert rw.rewrite(f, ".", rw.insert("Hoja 1", "Hoja 1", "row", 3, 2)) == "=SUMA(A2:A7)+B12+$C$3+Otra!A9+A:A"
    assert rw.rewrite(f, ".", rw.insert("Hoja 1", "Otra", "row", 0, 1)) == "=SUMA(A2:A5)+B10+$C$3+Otra!A10+A:A"
    assert rw.rewrite("=B1+C1+D1", ".", rw.insert("H", "H", "col", 2, 1)) == "=B1+D1+E1"
    # Eliminar filas 3 a 4 (índices 2 y 3): lo que solo estaba ahí es #REF!, el rango se encoge.
    assert rw.rewrite("=SUMA(A2:A5)+A3+A10", ".", rw.delete("H", "H", "row", 2, 2)) == "=SUMA(A2:A3)+#REF!+A8"
    assert rw.rewrite("=SUMA(A3:A4)", ".", rw.delete("H", "H", "row", 2, 2)) == "=SUMA(#REF!)"
    # Una fórmula en otra hoja que apunta a la hoja cambiada también se ajusta.
    assert rw.rewrite("=Datos!B5", ".", rw.delete("Resumen", "datos", "row", 0, 1)) == "=Datos!B4"


def test_insert_and_delete_cells_only_move_references_that_fit_in_those_columns_or_rows():
    down = rw.insert("H", "H", "row", 1, 2, (1, 2))  # Insertar B2:C3 desplazando hacia abajo
    f = "=B5+SUMA(B1:C6)+SUMA(A1:D6)+A5+B:B+5:5+SUMA(B2:B3)"
    assert rw.rewrite(f, ".", down) == "=B7+SUMA(B1:C8)+SUMA(A1:D6)+A5+B:B+5:5+SUMA(B4:B5)"
    left = rw.delete("H", "H", "col", 1, 1, (1, 2))  # Eliminar B2:B3 desplazando a la izquierda
    assert rw.rewrite("=C2+B2+SUMA(B2:D3)+SUMA(B1:D3)+C9", ".", left) == "=B2+#REF!+SUMA(B2:C3)+SUMA(B1:D3)+C9"


def test_move_rename_and_drop_sheet():
    moved = rw.move("H", "H", Rect(0, 0, 1, 1), "H", 10, 2)
    assert rw.rewrite("=A1+SUMA(A1:B2)+B3", ".", moved) == "=C11+SUMA(C11:D12)+B3"
    to_other = rw.move("H", "H", Rect(0, 0, 0, 0), "Otra", 0, 0)
    assert rw.rewrite("=A1", ".", to_other) == "=Otra!A1"
    assert (
        rw.rewrite("='Hoja 2'!A1+'hoja 2'!B1+A1", ".", rw.rename_sheet("Hoja 2", "Ventas")) == "=Ventas!A1+Ventas!B1+A1"
    )
    assert rw.rewrite("=Ventas!A1+A1", ".", rw.drop_sheet("Resumen", "Ventas")) == "=#REF!+A1"


def test_relocate_a_cut_formula():
    block = Rect(0, 0, 1, 1)
    same = rw.relocate("H", "H", block, 5, 0)
    assert rw.rewrite("=A1+B2+C9", ".", same) == "=A6+B7+C9"  # lo de dentro del bloque lo sigue
    other = rw.relocate("H", "Otra", block, 0, 0)
    assert rw.rewrite("=A1+C9+Otra!A1", ".", other) == "=A1+H!C9+Otra!A1"
