"""
xlsx_lite.py — just enough .xlsx for the tracker, standard library only.

Reads cell values as text, edits single cells in place, and creates a new
workbook. An edit re-serialises only the worksheet it touched; every other
entry in the file keeps its bytes. minidom is used because it keeps namespace
declarations and prefixes that spreadsheet apps expect to find again.

Not a general library: no styles beyond the header, no dates, and formulas are
written but never calculated.
"""

import posixpath
import re
import zipfile
from xml.dom import minidom
from xml.parsers.expat import ExpatError
from xml.sax.saxutils import escape, quoteattr

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_NS = "http://schemas.openxmlformats.org/package/2006/relationships"

# Characters XML 1.0 cannot hold. Writing one would corrupt the file.
ILLEGAL = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]")


class XlsxError(Exception):
    pass


class Formula(str):
    """A cell value to be written as a formula (no leading '=')."""


def col_letter(n: int) -> str:
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def col_number(ref: str) -> int:
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + ord(ch.upper()) - 64
    return n


def _kids(node, name):
    return [c for c in node.childNodes
            if c.nodeType == c.ELEMENT_NODE and c.localName == name]


def _all(node, name):
    return node.getElementsByTagNameNS("*", name)


def _text(node) -> str:
    return "".join(c.data for c in node.childNodes
                   if c.nodeType in (c.TEXT_NODE, c.CDATA_SECTION_NODE))


def _string_item(node) -> str:
    """Text of a shared-string <si> or inline <is>, skipping phonetic runs."""
    parts = [_text(t) for t in _kids(node, "t")]
    for run in _kids(node, "r"):
        parts += [_text(t) for t in _kids(run, "t")]
    return "".join(parts)


class Workbook:
    def __init__(self, path):
        try:
            with zipfile.ZipFile(path) as z:
                self._entries = [(i, z.read(i.filename)) for i in z.infolist()]
        except (zipfile.BadZipFile, OSError) as e:
            raise XlsxError(f"cannot read {path} as .xlsx: {e}") from None
        self._data = {i.filename: d for i, d in self._entries}
        self._doms = {}
        self._dirty = set()
        self._sheets = self._find_sheets()
        self._shared = self._load_shared()

    def _dom(self, part):
        if part not in self._doms:
            if part not in self._data:
                raise XlsxError(f"not a valid .xlsx: missing {part}")
            try:
                self._doms[part] = minidom.parseString(self._data[part])
            except ExpatError as e:
                raise XlsxError(f"not a valid .xlsx: {part}: {e}") from None
        return self._doms[part]

    def _find_sheets(self):
        rels = {}
        for r in _all(self._dom("xl/_rels/workbook.xml.rels"), "Relationship"):
            target = r.getAttribute("Target")
            target = target.lstrip("/") if target.startswith("/") \
                else posixpath.normpath(posixpath.join("xl", target))
            rels[r.getAttribute("Id")] = target
        sheets = {}
        for s in _all(self._dom("xl/workbook.xml"), "sheet"):
            rid = s.getAttributeNS(REL_NS, "id")
            if rid in rels:
                sheets[s.getAttribute("name")] = rels[rid]
        return sheets

    def _load_shared(self):
        if "xl/sharedStrings.xml" not in self._data:
            return []
        root = self._dom("xl/sharedStrings.xml").documentElement
        return [_string_item(si) for si in _kids(root, "si")]

    # ------------------------------------------------------------- reading ---

    def sheet_names(self):
        return list(self._sheets)

    def _sheet_data(self, name):
        root = self._dom(self._sheets[name]).documentElement
        found = _kids(root, "sheetData")
        if not found:
            raise XlsxError(f"sheet '{name}' has no sheetData")
        return found[0]

    def _numbered_rows(self, name):
        n = 0
        for row in _kids(self._sheet_data(name), "row"):
            n = int(row.getAttribute("r") or n + 1)
            yield n, row

    @staticmethod
    def _numbered_cells(row):
        n = 0
        for cell in _kids(row, "c"):
            ref = cell.getAttribute("r")
            n = col_number(ref) if ref else n + 1
            yield n, cell

    def _value(self, cell) -> str:
        kind = cell.getAttribute("t")
        if kind == "inlineStr":
            found = _kids(cell, "is")
            return _string_item(found[0]) if found else ""
        found = _kids(cell, "v")
        raw = _text(found[0]) if found else ""
        if kind == "s" and raw:
            try:
                return self._shared[int(raw)]
            except (ValueError, IndexError):
                raise XlsxError(f"bad shared string reference: {raw}") from None
        if kind in ("", "n") and raw.endswith(".0"):
            return raw[:-2]
        return raw

    def rows(self, name):
        """[(row number, {column number: text})], rows with any text only."""
        out = []
        for n, row in self._numbered_rows(name):
            cells = {c: self._value(cell) for c, cell in self._numbered_cells(row)}
            if any(v.strip() for v in cells.values()):
                out.append((n, cells))
        return out

    # ------------------------------------------------------------- writing ---

    def set(self, name, row_no, col_no, value):
        dom = self._dom(self._sheets[name])
        data = self._sheet_data(name)
        prefix = data.prefix + ":" if data.prefix else ""

        def new(tag):
            return dom.createElementNS(MAIN_NS, prefix + tag)

        row = after = None
        for n, candidate in self._numbered_rows(name):
            if n == row_no:
                row = candidate
                break
            if n > row_no:
                after = candidate
                break
        if row is None:
            row = new("row")
            row.setAttribute("r", str(row_no))
            data.insertBefore(row, after)

        cell = after = None
        for c, candidate in self._numbered_cells(row):
            if c == col_no:
                cell = candidate
                break
            if c > col_no:
                after = candidate
                break
        if cell is None:
            cell = new("c")
            row.insertBefore(cell, after)
        cell.setAttribute("r", f"{col_letter(col_no)}{row_no}")

        for child in list(cell.childNodes):
            cell.removeChild(child)
        if cell.hasAttribute("t"):
            cell.removeAttribute("t")
        if row.hasAttribute("spans"):
            row.removeAttribute("spans")

        if isinstance(value, int):
            v = new("v")
            v.appendChild(dom.createTextNode(str(value)))
            cell.appendChild(v)
        elif value:
            cell.setAttribute("t", "inlineStr")
            holder, t = new("is"), new("t")
            t.setAttribute("xml:space", "preserve")
            t.appendChild(dom.createTextNode(ILLEGAL.sub("", str(value))))
            holder.appendChild(t)
            cell.appendChild(holder)
        self._dirty.add(self._sheets[name])

    def delete_row(self, name, row_no):
        """Drop a row. Later rows keep their numbers, leaving a blank line."""
        for n, row in list(self._numbered_rows(name)):
            if not row.hasAttribute("r"):
                row.setAttribute("r", str(n))  # or the rows below would move up
            if n == row_no:
                row.parentNode.removeChild(row)
                self._dirty.add(self._sheets[name])

    def save(self, path):
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            for info, data in self._entries:
                if info.filename in self._dirty:
                    data = self._doms[info.filename].toxml(encoding="UTF-8")
                z.writestr(info, data)


# --------------------------------------------------------------- creating ---

def _cell_xml(ref, value, style):
    s = f' s="{style}"' if style else ""
    if isinstance(value, Formula):
        return f'<c r="{ref}"{s}><f>{escape(value)}</f></c>'
    if isinstance(value, int):
        return f'<c r="{ref}"{s}><v>{value}</v></c>'
    if not value:
        return ""
    text = escape(ILLEGAL.sub("", str(value)))
    return f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def _sheet_xml(sheet):
    rows = []
    for r, values in enumerate(sheet["rows"], 1):
        cells = "".join(_cell_xml(f"{col_letter(c)}{r}", v, 1 if r == 1 else 0)
                        for c, v in enumerate(values, 1))
        rows.append(f'<row r="{r}">{cells}</row>')
    cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
                   for i, w in enumerate(sheet.get("widths", []), 1))
    validations = "".join(
        f'<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="{sqref}">'
        f'<formula1>{escape(chr(34) + ",".join(options) + chr(34))}</formula1></dataValidation>'
        for sqref, options in sheet.get("validations", []))
    if validations:
        validations = (f'<dataValidations count="{len(sheet["validations"])}">'
                       f'{validations}</dataValidations>')
    return (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<worksheet xmlns="{MAIN_NS}">'
            '<sheetViews><sheetView workbookViewId="0">'
            '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            '</sheetView></sheetViews>'
            '<sheetFormatPr defaultRowHeight="15"/>'
            + (f"<cols>{cols}</cols>" if cols else "")
            + f'<sheetData>{"".join(rows)}</sheetData>{validations}</worksheet>')


def create(path, sheets):
    """Write a new workbook. sheets: [{name, rows, widths?, validations?}]."""
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    numbers = range(1, len(sheets) + 1)
    parts = {
        "[Content_Types].xml": head +
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{kind}.sheet.main+xml"/>'
        f'<Override PartName="/xl/styles.xml" ContentType="{kind}.styles+xml"/>'
        + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="{kind}.worksheet+xml"/>'
                  for i in numbers) + "</Types>",
        "_rels/.rels": head + f'<Relationships xmlns="{PKG_NS}">'
        f'<Relationship Id="rId1" Type="{REL_NS}/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>",
        "xl/workbook.xml": head + f'<workbook xmlns="{MAIN_NS}" xmlns:r="{REL_NS}"><sheets>'
        + "".join(f'<sheet name={quoteattr(s["name"])} sheetId="{i}" r:id="rId{i}"/>'
                  for i, s in enumerate(sheets, 1))
        + '</sheets><calcPr fullCalcOnLoad="1"/></workbook>',
        "xl/_rels/workbook.xml.rels": head + f'<Relationships xmlns="{PKG_NS}">'
        + "".join(f'<Relationship Id="rId{i}" Type="{REL_NS}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                  for i in numbers)
        + f'<Relationship Id="rId{len(sheets) + 1}" Type="{REL_NS}/styles" Target="styles.xml"/>'
        "</Relationships>",
        "xl/styles.xml": head + f'<styleSheet xmlns="{MAIN_NS}">'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>",
    }
    for i, sheet in enumerate(sheets, 1):
        parts[f"xl/worksheets/sheet{i}.xml"] = _sheet_xml(sheet)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name, text.encode("utf-8"))
