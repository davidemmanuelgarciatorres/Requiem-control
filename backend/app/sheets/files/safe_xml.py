"""Lectura del XML de los archivos que sube la gente (XLSX, ODS, XML de Excel 2003).

Se usa `defusedxml`: rechaza las declaraciones de entidades y las referencias externas (bombas de expansión, XXE),
que ningún archivo legítimo de Excel o LibreOffice necesita. Con `defusedxml` instalado, openpyxl también lo usa.
Un XML rechazado se informa como `ElementTree.ParseError`, igual que un archivo dañado.
"""

from collections.abc import Iterator
from typing import IO
from xml.etree import ElementTree

import defusedxml
from defusedxml import ElementTree as _defused


def fromstring(data: bytes | str) -> ElementTree.Element:
    try:
        return _defused.fromstring(data)
    except defusedxml.DefusedXmlException as e:
        raise ElementTree.ParseError(f"XML no permitido: {type(e).__name__}") from e


def iterparse(source: IO[bytes], events: tuple[str, ...]) -> Iterator[tuple[str, ElementTree.Element]]:
    try:
        yield from _defused.iterparse(source, events=events)
    except defusedxml.DefusedXmlException as e:
        raise ElementTree.ParseError(f"XML no permitido: {type(e).__name__}") from e
