"""Small dependency-free XLSX writer for collection result exports."""

from __future__ import annotations

import re
import zipfile
from io import BytesIO
from typing import Iterable, Sequence
from xml.etree import ElementTree as ET


_INVALID_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_MIME_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _column_name(index: int) -> str:
    value = index
    result = ""
    while value:
        value, remainder = divmod(value - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _text(value: object) -> str:
    return _INVALID_XML.sub("", "" if value is None else str(value))[:32_767]


def _worksheet(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> bytes:
    namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ET.register_namespace("", namespace)
    root = ET.Element(f"{{{namespace}}}worksheet")
    views = ET.SubElement(root, f"{{{namespace}}}sheetViews")
    view = ET.SubElement(views, f"{{{namespace}}}sheetView", workbookViewId="0")
    ET.SubElement(view, f"{{{namespace}}}pane", ySplit="1", topLeftCell="A2", state="frozen")
    columns = ET.SubElement(root, f"{{{namespace}}}cols")
    for index, header in enumerate(headers, start=1):
        width = 42 if any(token in header for token in ("内容", "理由", "链接")) else 20
        ET.SubElement(
            columns,
            f"{{{namespace}}}col",
            min=str(index),
            max=str(index),
            width=str(width),
            customWidth="1",
        )
    sheet_data = ET.SubElement(root, f"{{{namespace}}}sheetData")

    materialized = [headers, *rows]
    for row_index, values in enumerate(materialized, start=1):
        row = ET.SubElement(sheet_data, f"{{{namespace}}}row", r=str(row_index))
        for column_index, value in enumerate(values, start=1):
            reference = f"{_column_name(column_index)}{row_index}"
            attributes = {"r": reference, "t": "inlineStr"}
            if row_index == 1:
                attributes["s"] = "1"
            cell = ET.SubElement(row, f"{{{namespace}}}c", attributes)
            inline = ET.SubElement(cell, f"{{{namespace}}}is")
            text = ET.SubElement(inline, f"{{{namespace}}}t")
            text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
            text.text = _text(value)

    last_column = _column_name(len(headers))
    ET.SubElement(root, f"{{{namespace}}}autoFilter", ref=f"A1:{last_column}{len(materialized)}")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def build_collection_results_xlsx(
    sheets: Sequence[tuple[str, Sequence[str], Iterable[Sequence[object]]]],
) -> bytes:
    workbook = BytesIO()
    with zipfile.ZipFile(workbook, "w", zipfile.ZIP_DEFLATED) as archive:
        overrides = "".join(
            f'<Override PartName="/xl/worksheets/sheet{index}.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            for index in range(1, len(sheets) + 1)
        )
        archive.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f"{overrides}</Types>",
        )
        archive.writestr(
            "_rels/.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>",
        )
        sheet_entries = "".join(
            f'<sheet name="{_text(name)}" sheetId="{index}" r:id="rId{index}"/>'
            for index, (name, _headers, _rows) in enumerate(sheets, start=1)
        )
        archive.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f"<sheets>{sheet_entries}</sheets></workbook>",
        )
        relationships = "".join(
            f'<Relationship Id="rId{index}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{index}.xml"/>'
            for index in range(1, len(sheets) + 1)
        )
        relationships += (
            f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        )
        archive.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f"{relationships}</Relationships>",
        )
        archive.writestr(
            "xl/styles.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2"><font/><font><b/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFE7EEF8"/><bgColor indexed="64"/></patternFill></fill></fills>'
            '<borders count="1"><border/></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="1" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>'
            "</styleSheet>",
        )
        for index, (_name, headers, rows) in enumerate(sheets, start=1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _worksheet(headers, rows))
    return workbook.getvalue()


XLSX_MIME_TYPE = _MIME_TYPE
