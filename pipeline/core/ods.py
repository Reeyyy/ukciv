"""A minimal OpenDocument spreadsheet (.ods) reader: cell values only, standard library only.

GOV.UK publishes many statistical tables (DfT port freight, for one) as .ods. Each sheet is read into a list of rows,
each a list of strings: a cell's typed value (office:value) when it has one, else its text; empty cells are "".
Repeated rows and columns (the format's run-length encoding) are expanded, except trailing empty runs.
"""

from __future__ import annotations

import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
T = f"{{{TABLE}}}"
VALUE = f"{{{OFFICE}}}value"


def _cell(c) -> str:
    v = c.get(VALUE)
    if v is not None:
        return v
    return "\n".join("".join(p.itertext()) for p in c if p.tag.endswith("}p"))


def _row(r) -> list[str]:
    cells: list[str] = []
    for c in r:
        if c.tag not in (f"{T}table-cell", f"{T}covered-table-cell"):
            continue
        n = int(c.get(f"{T}number-columns-repeated", "1"))
        v = _cell(c)
        cells.extend([v] * (n if v else min(n, 1)))
    while cells and cells[-1] == "":
        cells.pop()
    return cells


def read_sheets(path: Path | str) -> dict[str, list[list[str]]]:
    """{sheet name: rows}."""
    root = ET.fromstring(zipfile.ZipFile(path).read("content.xml"))
    out = {}
    for t in root.iter(f"{T}table"):
        rows: list[list[str]] = []
        for r in t.iter(f"{T}table-row"):
            cells = _row(r)
            n = int(r.get(f"{T}number-rows-repeated", "1"))
            rows.extend([cells] * (n if cells else min(n, 1)))
        while rows and not rows[-1]:
            rows.pop()
        out[t.get(f"{T}name")] = rows
    return out
