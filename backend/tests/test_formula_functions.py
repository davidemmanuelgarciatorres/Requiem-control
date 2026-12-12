"""Calculation Engine (fase 2): operadores y funciones contra resultados de Excel.

Cada caso es (fórmula, resultado esperado). Los valores esperados vienen de la documentación de Excel o están
calculados a mano; los errores se escriben con su código (#DIV/0!, #N/A…).
"""

import math

import pytest

from app.sheets.calc.lexer import ALL_ERRORS
from app.sheets.calc.xl import XlError
from tests.sheet_book import MemoryBook

DATOS = {
    "A1": "Producto",
    "B1": "Categoría",
    "C1": "Unidades",
    "D1": "Precio",
    "E1": "Fecha",
    "A2": "Martillo",
    "B2": "Herramienta",
    "C2": 12,
    "D2": 185,
    "E2": "03/11/2026",
    "A3": "Taladro",
    "B3": "Herramienta",
    "C3": 4,
    "D3": 1249.9,
    "E3": "05/11/2026",
    "A4": "Pintura",
    "B4": "Pintura",
    "C4": 9,
    "D4": 389.5,
    "E4": "06/11/2026",
    "A5": "Brocha",
    "B5": "Pintura",
    "C5": 25,
    "D5": 42,
    "E5": "07/11/2026",
    "A6": "Cinta",
    "B6": "Herramienta",
    "C6": 18,
    "D6": 79.9,
    "E6": "09/11/2026",
    "G1": "'3",
    "G2": True,
    "G4": "texto",
    "G5": "=1/0",
    "H1": 1,
    "H2": 2,
    "H3": 3,
    "H4": 4,
    "H5": 5,
    "I1": "a",
    "I2": "b",
    "I3": "c",
    "I4": "d",
    "I5": "e",
    "J1": -70000,
    "J2": 12000,
    "J3": 15000,
    "J4": 18000,
    "J5": 21000,
    "J6": 26000,
    "L1": "Categoría",
    "L2": "Pintura",
    "M1": "Unidades",
    "M2": ">20",
}


@pytest.fixture(scope="module")
def book():
    return MemoryBook({"Datos": DATOS, "Hoja 2": {"A1": 100, "B1": "=A1*2"}, "Ciclo": {"A1": "=B1", "B1": "=A1"}})


def check(got, expected):
    if isinstance(expected, str) and expected in ALL_ERRORS:
        assert got == XlError(expected), got
    elif isinstance(expected, bool):
        assert got is expected, got
    elif isinstance(expected, int | float):
        assert isinstance(got, float) and not isinstance(got, bool), got
        assert math.isclose(got, expected, rel_tol=1e-9, abs_tol=1e-9), got
    else:
        assert got == expected, got


CASES = [
    # operadores y conversiones como Excel
    ("=1+2*3", 7),
    ("=-2^2", 4),
    ("=2^3^2", 64),
    ("=50%", 0.5),
    ("=2^-1", 0.5),
    ('=1+"2"', 3),
    ('="a"+1', "#VALUE!"),
    ("=1/0", "#DIV/0!"),
    ("=0^0", "#NUM!"),
    ('="a"="A"', True),
    ('=1<"a"', True),
    ('="a"<TRUE', True),
    ("=0.1+0.2=0.3", True),
    ("=G3=0", True),
    ('=G3=""', True),
    ("=A2&C2", "Martillo12"),
    ('="x"&1.5', "x1.5"),
    ("=TRUE+1", 2),
    ("='Hoja 2'!A1*2", 200),
    ("='hoja 2'!B1", 200),
    ("=Hoja9!A1", "#REF!"),
    ("=NOEXISTE(1)", "#NAME?"),
    ("=abc", "#NAME?"),
    ("=ROUND(1)", "#N/A"),
    ("=C2:C6", "#VALUE!"),
    ("=G5", "#DIV/0!"),
    ("=G5+1", "#DIV/0!"),
    ("=Ciclo!A1", "#REF!"),
    ("=SUM(1,2", "#ERROR!"),
    ("=G3", 0),
    # matemáticas
    ("=SUM(C2:C6)", 68),
    ("=SUM(D2:D6)", 1946.3),
    ('=SUM("3",TRUE,G1:G2)', 4),
    ("=SUM(G5,1)", "#DIV/0!"),
    ("=SUM(C:C)", 68),
    ("=PRODUCT(C2:C3)", 48),
    ("=SUMSQ(3,4)", 25),
    ("=SUMPRODUCT(C2:C6,D2:D6)", 13213.3),
    ("=SUMPRODUCT(C2:C6,D2:D5)", "#VALUE!"),
    ('=SUMIF(B2:B6,"Herramienta",C2:C6)', 34),
    ('=SUMIF(C2:C6,">10")', 55),
    ('=SUMIFS(C2:C6,B2:B6,"Pintura",D2:D6,">100")', 9),
    ("=ROUND(2.675,2)", 2.68),
    ("=ROUND(-2.5,0)", -3),
    ("=ROUND(1234.567,-2)", 1200),
    ("=ROUNDUP(3.2,0)", 4),
    ("=ROUNDUP(-3.2,0)", -4),
    ("=ROUNDDOWN(3.9,0)", 3),
    ("=TRUNC(-4.7)", -4),
    ("=INT(-4.7)", -5),
    ("=MOD(-3,2)", 1),
    ("=MOD(3,-2)", -1),
    ("=MOD(5,0)", "#DIV/0!"),
    ("=POWER(2,10)", 1024),
    ("=SQRT(-1)", "#NUM!"),
    ("=SQRT(16)", 4),
    ("=ABS(-5)", 5),
    ("=SIGN(-2)", -1),
    ("=CEILING(4.3,2)", 6),
    ("=CEILING(-2.5,2)", -2),
    ("=FLOOR(4.3,2)", 4),
    ("=FLOOR(-2.5,2)", -4),
    ("=CEILING(0.3,0.1)", 0.3),
    ("=CEILING.MATH(-2.5)", -2),
    ("=CEILING.MATH(-2.5,1,1)", -3),
    ("=FLOOR.MATH(-2.5)", -3),
    ("=MROUND(10,3)", 9),
    ("=MROUND(5,-2)", "#NUM!"),
    ("=EVEN(1.5)", 2),
    ("=EVEN(3)", 4),
    ("=ODD(1.5)", 3),
    ("=ODD(2)", 3),
    ("=ODD(0)", 1),
    ("=QUOTIENT(7,2)", 3),
    ("=GCD(24,36)", 12),
    ("=LCM(4,6)", 12),
    ("=FACT(5)", 120),
    ("=COMBIN(5,2)", 10),
    ("=LOG(8,2)", 3),
    ("=LOG10(1000)", 3),
    ("=LN(1)", 0),
    ("=EXP(0)", 1),
    ("=PI()", math.pi),
    ("=ATAN2(1,1)", math.pi / 4),
    ("=DEGREES(PI())", 180),
    ("=RADIANS(180)", math.pi),
    ("=SIN(0)", 0),
    ("=ASIN(2)", "#NUM!"),
    # estadísticas
    ("=AVERAGE(C2:C6)", 13.6),
    ("=AVERAGE(G4)", "#DIV/0!"),
    ("=AVERAGEA(G1:G2)", 0.5),
    ('=COUNT(C2:C6,"x",G1)', 5),
    ('=COUNT(1,"2",TRUE)', 3),
    ("=COUNT(G5,1)", 1),
    ("=COUNTA(A1:A6,G3)", 6),
    ("=COUNTBLANK(G1:G4)", 1),
    ("=MEDIAN(1,3,2,4)", 2.5),
    ("=MODE(1,2,2,3)", 2),
    ("=MODE(1,2,3)", "#N/A"),
    ("=LARGE(C2:C6,2)", 18),
    ("=SMALL(C2:C6,1)", 4),
    ("=LARGE(C2:C6,9)", "#NUM!"),
    ("=RANK(18,C2:C6)", 2),
    ("=RANK(18,C2:C6,1)", 4),
    ("=RANK(7,C2:C6)", "#N/A"),
    ("=STDEV.S(2,4,4,4,5,5,7,9)", 2.138089935299395),
    ("=STDEV.P(2,4,4,4,5,5,7,9)", 2),
    ("=VAR.S(1,2,3,4)", 1.6666666666666667),
    ("=VAR.P(1,2,3,4)", 1.25),
    ("=STDEV(1)", "#DIV/0!"),
    ("=PERCENTILE(H1:H5,0.25)", 2),
    ("=QUARTILE(H1:H5,3)", 4),
    ("=CORREL(H1:H5,C2:C6)", 0.6408069008390093),
    ("=MAX(C2:C6)", 25),
    ("=MIN(C2:C6)", 4),
    ("=MAX(G4)", 0),
    ('=COUNTIF(C2:C6,">10")', 3),
    ('=COUNTIF(A2:A6,"*a*")', 5),
    ('=COUNTIF(A2:A6,"?a*")', 2),
    ('=COUNTIF(B2:B6,"herramienta")', 3),
    ('=COUNTIF(G1:G4,"")', 1),
    ('=COUNTIF(G1:G4,"<>")', 3),
    ("=COUNTIF(G1:G5,3)", 1),
    ('=COUNTIFS(B2:B6,"Herramienta",C2:C6,"<15")', 2),
    ('=COUNTIFS(B2:B6,"Herramienta",C2:C5,"<15")', "#VALUE!"),
    ('=AVERAGEIF(B2:B6,"Pintura",D2:D6)', 215.75),
    ('=AVERAGEIFS(D2:D6,B2:B6,"Pintura",C2:C6,">10")', 42),
    ('=MAXIFS(D2:D6,B2:B6,"Herramienta")', 1249.9),
    ('=MINIFS(D2:D6,B2:B6,"Nada")', 0),
    # lógicas
    ('=IF(C2>10,"alto","bajo")', "alto"),
    ("=IF(FALSE,1)", False),
    ("=IF(TRUE,)", 0),
    ("=IF(TRUE,1,1/0)", 1),
    ('=IF("x",1,2)', "#VALUE!"),
    ("=AND(TRUE,1)", True),
    ("=AND(G2:G4)", True),
    ("=AND(G4)", "#VALUE!"),
    ("=OR(FALSE,0)", False),
    ("=XOR(TRUE,TRUE)", False),
    ("=NOT(0)", True),
    ('=IFERROR(1/0,"x")', "x"),
    ('=IFERROR(G5,"err")', "err"),
    ("=IFERROR(C2,0)", 12),
    ('=IFNA(NA(),"nd")', "nd"),
    ('=IFNA(1/0,"nd")', "#DIV/0!"),
    ('=IFS(C2>20,"a",C2>10,"b")', "b"),
    ("=IFS(FALSE,1)", "#N/A"),
    ('=SWITCH(2,1,"uno",2,"dos","otro")', "dos"),
    ('=SWITCH(9,1,"uno","otro")', "otro"),
    ('=SWITCH(9,1,"uno")', "#N/A"),
    ("=TRUE()", True),
    # texto
    ('=CONCATENATE("a","b",1)', "ab1"),
    ("=CONCAT(A2:A3)", "MartilloTaladro"),
    ('=TEXTJOIN(", ",TRUE,A2:A4)', "Martillo, Taladro, Pintura"),
    ('=TEXTJOIN("-",FALSE,G2:G4)', "VERDADERO--texto"),
    ('=LEFT("Martillo",3)', "Mar"),
    ('=LEFT("Martillo")', "M"),
    ('=RIGHT("Martillo",2)', "lo"),
    ('=MID("Martillo",2,3)', "art"),
    ('=MID("abc",0,1)', "#VALUE!"),
    ('=LEN("Hola mundo")', 10),
    ("=LEN(C2)", 2),
    ('=UPPER("hola")', "HOLA"),
    ('=LOWER("HOLA")', "hola"),
    ('=PROPER("hola mUNDO de-arte")', "Hola Mundo De-Arte"),
    ('=TRIM("  a   b  ")', "a b"),
    ('=SUBSTITUTE("a-b-c","-","+")', "a+b+c"),
    ('=SUBSTITUTE("a-b-c","-","+",2)', "a-b+c"),
    ('=REPLACE("abcdef",2,3,"X")', "aXef"),
    ('=FIND("b","abcb")', 2),
    ('=FIND("B","abc")', "#VALUE!"),
    ('=SEARCH("B","abc")', 2),
    ('=SEARCH("c*","abcd")', 3),
    ('=REPT("ab",3)', "ababab"),
    ('=EXACT("a","A")', False),
    ('=TEXT(1234.5,"#,##0.00")', "1,234.50"),
    ('=TEXT(46356,"dd/mm/yyyy")', "30/11/2026"),
    ('=TEXT(46356,"dddd d ""de"" mmmm")', "lunes 30 de noviembre"),
    ('=TEXT(0.256,"0.0%")', "25.6%"),
    ('=TEXT("12","0.00")', "12.00"),
    ('=VALUE("1,234.5")', 1234.5),
    ('=VALUE("15%")', 0.15),
    ('=VALUE("x")', "#VALUE!"),
    ("=CHAR(65)", "A"),
    ('=CODE("A")', 65),
    ("=T(123)", ""),
    ('=T("x")', "x"),
    ('=CLEAN(CHAR(9)&"a")', "a"),
    # información
    ("=ISBLANK(G3)", True),
    ("=ISBLANK(G4)", False),
    ("=ISNUMBER(C2)", True),
    ("=ISNUMBER(G1)", False),
    ("=ISTEXT(G1)", True),
    ("=ISERROR(G5)", True),
    ("=ISERR(NA())", False),
    ("=ISNA(NA())", True),
    ("=ISLOGICAL(G2)", True),
    ("=ISEVEN(4)", True),
    ("=ISODD(3.9)", True),
    ('=TYPE("a")', 2),
    ("=TYPE(G5)", 16),
    ("=TYPE(A1:B2)", 64),
    ("=ERROR.TYPE(1/0)", 2),
    ("=ERROR.TYPE(1)", "#N/A"),
    ("=N(TRUE)", 1),
    ('=N("x")', 0),
    ("=ISREF(A1)", True),
    ("=ISREF(1)", False),
    ("=ISFORMULA(G5)", True),
    ("=ISFORMULA(C2)", False),
    # fecha y hora (hoy es lunes 30/11/2026 a las 12:00 en la Ciudad de México)
    ("=DATE(2026,11,30)", 46356),
    ("=DATE(2026,13,1)", 46388),
    ("=DATE(2026,1,0)", 46022),
    ("=DATE(1900,1,1)", 1),
    ("=DATE(1900,3,1)", 61),
    ("=DAY(60)", 29),
    ("=MONTH(60)", 2),
    ("=YEAR(46356)", 2026),
    ("=MONTH(46356)", 11),
    ("=DAY(46356)", 30),
    ('=YEAR("30/11/2026")', 2026),
    ("=YEAR(E2)", 2026),
    ("=WEEKDAY(46356)", 2),
    ("=WEEKDAY(46356,2)", 1),
    ("=WEEKDAY(46356,3)", 0),
    ("=WEEKDAY(1)", 1),
    ("=EDATE(DATE(2026,1,31),1)", 46081),
    ("=EOMONTH(DATE(2026,2,10),0)", 46081),
    ("=DAYS(DATE(2026,12,25),DATE(2026,11,30))", 25),
    ('=DATEDIF(DATE(2020,5,15),DATE(2026,11,30),"Y")', 6),
    ('=DATEDIF(DATE(2020,5,15),DATE(2026,11,30),"M")', 78),
    ('=DATEDIF(DATE(2020,5,15),DATE(2026,11,30),"YM")', 6),
    ('=DATEDIF(DATE(2020,5,15),DATE(2026,11,30),"MD")', 15),
    ('=DATEDIF(DATE(2026,1,1),DATE(2025,1,1),"D")', "#NUM!"),
    ("=NETWORKDAYS(DATE(2026,11,30),DATE(2026,12,4))", 5),
    ("=NETWORKDAYS(DATE(2026,11,30),DATE(2026,12,4),DATE(2026,12,1))", 4),
    ("=WORKDAY(DATE(2026,11,27),1)", 46356),
    ("=HOUR(0.75)", 18),
    ("=MINUTE(TIME(10,35,0))", 35),
    ("=TIME(25,0,0)", 1 / 24),
    ("=TODAY()", 46356),
    ("=NOW()", 46356.5),
    ('=DATEVALUE("15/03/2026")', 46096),
    ('=TIMEVALUE("18:30")', 18.5 / 24),
    ('=DATEVALUE("hola")', "#VALUE!"),
    ("=ISOWEEKNUM(DATE(2026,1,1))", 1),
    ("=WEEKNUM(DATE(2026,1,1))", 1),
    ("=WEEKNUM(DATE(2026,1,4))", 2),
    # búsqueda y referencia
    ('=VLOOKUP("Pintura",A2:D6,4,FALSE)', 389.5),
    ('=VLOOKUP("pintura",A2:D6,4,0)', 389.5),
    ('=VLOOKUP("Clavos",A2:D6,4,FALSE)', "#N/A"),
    ('=VLOOKUP("Br*",A2:D6,3,FALSE)', 25),
    ('=VLOOKUP("Pintura",A2:D6,9,FALSE)', "#REF!"),
    ("=VLOOKUP(3.5,H1:I5,2)", "c"),
    ("=VLOOKUP(0,H1:I5,2)", "#N/A"),
    ('=HLOOKUP("Precio",A1:D6,3,FALSE)', 1249.9),
    ("=INDEX(A2:D6,2,1)", "Taladro"),
    ("=INDEX(H1:H5,3)", 3),
    ("=INDEX(A1:E1,4)", "Precio"),
    ("=SUM(INDEX(C2:D6,0,1))", 68),
    ("=INDEX(A2:D6,9,1)", "#REF!"),
    ('=MATCH("Brocha",A2:A6,0)', 4),
    ("=MATCH(3.5,H1:H5)", 3),
    ("=MATCH(3.5,H1:H5,1)", 3),
    ("=MATCH(9,H1:H5,0)", "#N/A"),
    ('=XLOOKUP("Cinta",A2:A6,D2:D6)', 79.9),
    ('=XLOOKUP("X",A2:A6,D2:D6,"no")', "no"),
    ("=XLOOKUP(3.5,H1:H5,I1:I5,,-1)", "c"),
    ("=XLOOKUP(3.5,H1:H5,I1:I5,,1)", "d"),
    ('=XMATCH("Taladro",A2:A6)', 2),
    ('=CHOOSE(2,"a","b","c")', "b"),
    ("=CHOOSE(5,1,2)", "#VALUE!"),
    ("=LOOKUP(4.5,H1:H5,I1:I5)", "d"),
    ("=ROW(C5)", 5),
    ("=COLUMN(C5)", 3),
    ("=ROW()", 100),
    ("=COLUMN()", 26),
    ("=ROWS(A2:D6)", 5),
    ("=COLUMNS(A2:D6)", 4),
    ("=ADDRESS(2,3)", "$C$2"),
    ("=ADDRESS(2,3,4)", "C2"),
    ('=ADDRESS(1,1,1,TRUE,"Hoja 2")', "'Hoja 2'!$A$1"),
    ('=INDIRECT("C2")', 12),
    ("=INDIRECT(\"'Hoja 2'!A1\")", 100),
    ('=INDIRECT("nada")', "#REF!"),
    ("=OFFSET(A1,1,2)", 12),
    ("=SUM(OFFSET(C1,1,0,5,1))", 68),
    ('=HYPERLINK("https://requiem.mx","Sitio")', "Sitio"),
    # financieras (ejemplos de la documentación de Excel)
    ("=PMT(0.1/12,12,10000)", -879.1588723000987),
    ("=FV(0.06/12,10,-200,-500,1)", 2581.4033740601185),
    ("=PV(0.08/12,12*20,500)", -59777.14585118449),
    ("=NPER(0.12/12,-100,-1000,10000,1)", 59.67386567429457),
    ("=RATE(4*12,-200,8000)", 0.007701472488246008),
    ("=NPV(0.1,-10000,3000,4200,6800)", 1188.4434123352207),
    ("=IRR(J1:J6)", 0.08663094803653171),
    ("=IPMT(0.1/12,1,3*12,8000)", -66.66666666666667),
    ("=PPMT(0.1/12,1,2*12,2000)", -75.62318600836673),
    ("=SLN(30000,7500,10)", 2250),
    ("=EFFECT(0.0525,4)", 0.05354266737075841),
    ("=NOMINAL(0.053543,4)", 0.05250031986886406),
    ("=IRR(H1:H5)", "#NUM!"),
    # bases de datos (criterios en L1:L2 y M1:M2)
    ('=DSUM(A1:D6,"Unidades",L1:L2)', 34),
    ('=DCOUNT(A1:D6,"Precio",L1:L2)', 2),
    ("=DAVERAGE(A1:D6,4,L1:L2)", 215.75),
    ('=DGET(A1:D6,"Producto",M1:M2)', "Brocha"),
    ('=DMAX(A1:D6,"Precio",L1:L2)', 389.5),
    ('=DGET(A1:D6,"Producto",L1:L2)', "#NUM!"),
    ('=DSUM(A1:D6,"Nada",L1:L2)', "#VALUE!"),
    # ingeniería
    ("=DEC2BIN(10)", "1010"),
    ("=DEC2BIN(-1)", "1111111111"),
    ('=BIN2DEC("1111111111")', -1),
    ("=DEC2HEX(255)", "FF"),
    ("=DEC2HEX(255,4)", "00FF"),
    ('=HEX2DEC("FF")', 255),
    ("=DEC2OCT(8)", "10"),
    ('=OCT2DEC("10")', 8),
    ("=DELTA(5,5)", 1),
    ("=DEC2BIN(600)", "#NUM!"),
    # nombres en español, separador «;» y sin distinguir acentos
    ("=SUMA(C2:C6)", 68),
    ('=SI(C2>10;"alto";"bajo")', "alto"),
    ('=BUSCARV("Pintura";A2:D6;4;FALSO)', 389.5),
    ('=CONTAR.SI(C2:C6;">10")', 3),
    ("=AÑO(46356)", 2026),
    ("=DIA(46356)", 30),
    ("=DÍA(46356)", 30),
    ("=FECHA(2026;11;30)", 46356),
    ('=PROMEDIO.SI.CONJUNTO(D2:D6;B2:B6;"Pintura")', 215.75),
    ('=SI.ERROR(1/0;"x")', "x"),
    ("=REDONDEAR(2.675;2)", 2.68),
    ('=CONCATENAR("a";"b")', "ab"),
    ('=ENCONTRAR("b";"abc")', 2),
    ('=HALLAR("B";"abc")', 2),
    ("=K.ESIMO.MAYOR(C2:C6;1)", 25),
    # trigonometría, aleatorias, nombres de compatibilidad y bases de datos
    ("=ACOS(1)", 0),
    ("=ACOS(-1)", math.pi),
    ("=ACOS(2)", "#NUM!"),
    ("=ATAN(1)", math.pi / 4),
    ("=COS(0)", 1),
    ("=COS(PI())", -1),
    ("=TAN(0)", 0),
    ("=TAN(PI()/4)", 1),
    ("=AND(RAND()>=0,RAND()<1)", True),
    ("=ALEATORIO.ENTRE(5;5)", 5),
    ("=AND(RANDBETWEEN(1,6)>=1,RANDBETWEEN(1,6)<=6,MOD(RANDBETWEEN(1,6),1)=0)", True),
    ("=RANDBETWEEN(6,1)", "#NUM!"),
    ("=FALSE()", False),
    ("=FALSO()", False),
    ("=ISNONTEXT(C2)", True),
    ("=ISNONTEXT(A2)", False),
    ("=ESNOTEXTO(G3)", True),
    ("=MODE.SNGL(1,2,2,3)", 2),
    ("=MODA.UNO(1;2;3)", "#N/A"),
    ("=PERCENTILE.INC(H1:H5,0.25)", 2),
    ("=PERCENTILE.INC(H1:H5,1.5)", "#NUM!"),
    ("=CUARTIL.INC(H1:H5;1)", 2),
    ("=RANK.EQ(18,C2:C6)", 2),
    ("=JERARQUIA.EQV(25;C2:C6;1)", 5),
    ("=SECOND(TIME(10,35,42))", 42),
    ("=SEGUNDO(0.5)", 0),
    ("=STDEVP(2,4,4,4,5,5,7,9)", 2),
    ("=DESVESTP(5)", 0),
    ("=VAR(1,2,3,4)", 1.6666666666666667),
    ("=VAR(1)", "#DIV/0!"),
    ("=VARP(1,2,3,4)", 1.25),
    ('=DCOUNTA(A1:D6,"Producto",L1:L2)', 2),
    ('=BDMIN(A1:D6;"Precio";L1:L2)', 42),
    # SUBTOTALES sin filas ocultas: lo mismo que la función que elige el código (1 a 11, o 101 a 111)
    ("=SUBTOTALES(9;C2:C6)", 68),
    ("=SUBTOTAL(101,C2:C6)", 13.6),
    ("=SUBTOTAL(2,A1:C6)", 5),
    ("=SUBTOTAL(103,A1:A6)", 6),
    ("=SUBTOTAL(4,D2:D6)", 1249.9),
    ("=SUBTOTAL(105,D2:D6)", 42),
    ("=SUBTOTAL(6,H1:H5)", 120),
    ("=SUBTOTAL(7,H1:H5)", math.sqrt(2.5)),
    ("=SUBTOTAL(108,H1:H5)", math.sqrt(2)),
    ("=SUBTOTAL(10,H1:H5)", 2.5),
    ("=SUBTOTAL(111,H1:H5)", 2),
    ("=SUBTOTAL(9.9,H1:H5)", 15),
    ("=SUBTOTAL(0,C2:C6)", "#VALUE!"),
    ("=SUBTOTAL(12,C2:C6)", "#VALUE!"),
    ("=SUBTOTAL(100,C2:C6)", "#VALUE!"),
    ("=SUBTOTAL(9,1,2)", "#VALUE!"),  # solo referencias, como Excel
    ("=SUBTOTAL(9,G5)", "#DIV/0!"),
]


@pytest.mark.parametrize(("formula", "expected"), CASES, ids=[c[0] for c in CASES])
def test_formula(book, formula, expected):
    check(book.formula(formula), expected)


def test_decimal_comma_locale():
    book = MemoryBook({"Datos": {"A1": "1,5", "A2": 2}}, settings={"decimal": ",", "locale": "es-ES"})
    check(book.formula("=REDONDEAR(2,675;2)"), 2.68)
    check(book.formula("=A1*A2"), 3)
    check(book.formula('=TEXTO(1234,5;"#.##0,00")'), "1.234,50")
    check(book.formula('="x"&1,5'), "x1,5")
    check(book.formula("=SUMA(1,5;2)"), 3.5)


def test_english_booleans_and_time_zone():
    book = MemoryBook({"Datos": {}}, settings={"locale": "en-US", "timezone": "Asia/Tokyo"})
    check(book.formula('=TRUE&""'), "TRUE")
    check(book.formula("=TODAY()"), 46357)  # en Tokio ya es 1 de diciembre


def test_subtotal_leaves_out_filtered_rows_hidden_rows_and_other_subtotals():
    book = MemoryBook({"S": {"A1": 10, "A2": 20, "A3": 30, "A4": 40, "A5": "=SUBTOTALES(9;A1:A4)", "A6": 5}})
    book.hidden["S"] = ([[1, 1]], [[2, 2]])  # la fila 2 oculta a mano y la 3 por un filtro

    def at(formula):
        return book.formula(formula, "S", 10, 5)

    check(book.value("S", 4, 0), 70)  # sin la fila que oculta el filtro
    check(at("=SUBTOTAL(9,A1:A6)"), 75)  # ni el otro SUBTOTALES (A5)
    check(at("=SUBTOTAL(109,A1:A6)"), 55)  # con 101 a 111, tampoco las filas ocultas a mano
    check(at("=SUBTOTAL(102,A1:A6)"), 3)
    check(at("=SUBTOTAL(1,A1:A4)"), 70 / 3)
    check(at("=SUBTOTAL(9,A1:A2,A4)"), 70)
    check(at("=SUMA(A1:A6)"), 175)  # las demás funciones cuentan todo


VENTAS = {
    "A1": "Producto",
    "B1": "Cantidad",
    "C1": "Precio $",
    "D1": "Total",
    "A2": "Martillo",
    "B2": 2,
    "C2": 150,
    "D2": "=[@Cantidad]*[@[Precio $]]",
    "A3": "Clavos",
    "B3": 10,
    "C3": 3.5,
    "D3": "=[@Cantidad]*[@[Precio $]]",
    "A4": "Pinzas",
    "B4": 1,
    "C4": 220,
    "D4": "=[@Cantidad]*[@[Precio $]]",
    "A5": "Total",
    "B5": "=SUBTOTALES(109;[Cantidad])",
    "D5": "=SUBTOTALES(109;[Total])",
}


def ventas():
    book = MemoryBook({"Ventas": dict(VENTAS), "Otra": {}})
    book.table("Ventas", "Ventas", "A1", "D5", totals=True)
    return book


@pytest.mark.parametrize(
    ("formula", "expected"),
    [
        ("=SUMA(Ventas[Total])", 555),
        ("=SUMA(ventas[TOTAL])", 555),  # sin distinguir mayúsculas
        ("=SUMA(Ventas)", 941.5),  # el nombre solo: las filas de datos
        ("=CONTARA(Ventas[#Todo])", 19),
        ("=CONTARA(Ventas[#All])", 19),
        ("=Ventas[[#Totales];[Total]]", 555),
        ("=Ventas[[#Encabezados];[Precio $]]", "Precio $"),
        ("=FILAS(Ventas[[#Encabezados];[#Datos]])", 4),
        ("=FILAS(Ventas[[#Datos];[#Totales]])", 4),
        ("=COLUMNAS(Ventas[[Cantidad]:[Total]])", 3),
        ("=SUMA(Ventas[[#Datos];[Cantidad]:[Precio $]])", 386.5),
        ("=Ventas[@Total]", "#VALUE!"),  # «esta fila» en la fila de encabezados
        ("=Ventas[Nada]", "#REF!"),
        ("=Nada[Total]", "#REF!"),
        ("=[@Total]", "#REF!"),  # fuera de una tabla
        ('=SUMA(INDIRECTO("Ventas[Total]"))', 555),
        ('=SUMA(INDIRECTO("Ventas"))', 941.5),
        ('=INDIRECTO("Ventas[[#Totales];[Cantidad]]")', 13),
        ('=INDIRECTO("Ventas[Nada]")', "#REF!"),
        ('=INDIRECTO("Ventas[")', "#REF!"),
        ('=INDIRECTO("1x[Total]")', "#REF!"),
    ],
)
def test_table_references(formula, expected):
    check(ventas().formula(formula, "Otra", 0, 0), expected)


def test_table_references_inside_the_table_and_on_its_rows():
    book = ventas()
    check(book.value("Ventas", 1, 3), 300)  # D2: =[@Cantidad]*[@[Precio $]]
    check(book.value("Ventas", 4, 1), 13)  # fila de totales: SUBTOTALES de su columna
    check(book.value("Ventas", 4, 3), 555)
    check(book.formula("=[@Cantidad]", "Ventas", 4, 2), "#VALUE!")  # la fila de totales no es una fila de datos
    check(book.formula("=Ventas[@Total]", "Otra", 2, 0), 35)  # «esta fila» desde fuera: la misma fila
    filtered = ventas()
    filtered.hidden["Ventas"] = ([], [[2, 2]])  # un filtro oculta «Clavos»
    check(filtered.value("Ventas", 4, 3), 520)
    check(filtered.formula("=SUMA(Ventas[Total])", "Otra", 0, 0), 555)
