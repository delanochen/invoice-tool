"""Fill the customer's original Chiller Service Report workbook."""
from copy import deepcopy
from datetime import date as calendar_date
from io import BytesIO
import re
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree
from PIL import Image, ImageOps


SHEET = "xl/worksheets/sheet1.xml"
WORKBOOK = "xl/workbook.xml"
DRAWING = "xl/drawings/drawing1.xml"
DRAWING_RELS = "xl/drawings/_rels/drawing1.xml.rels"
MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
DRAW = "http://schemas.openxmlformats.org/drawingml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
XML = "http://www.w3.org/XML/1998/namespace"


def q(namespace, name):
    return f"{{{namespace}}}{name}"


def set_cell(cell, value):
    for child in list(cell):
        cell.remove(child)
    cell.attrib.pop("t", None)
    if value is None or value == "":
        return
    if isinstance(value, int):
        etree.SubElement(cell, q(MAIN, "v")).text = str(value)
    else:
        cell.set("t", "inlineStr")
        text = etree.SubElement(etree.SubElement(cell, q(MAIN, "is")), q(MAIN, "t"))
        text.set(q(XML, "space"), "preserve")
        text.text = "".join(char for char in str(value) if ord(char) >= 32 or char in "\n\t\r")


def fill_parts(sheet, workbook, parts):
    sheet_data = sheet.find(q(MAIN, "sheetData"))
    source = sheet_data.find(f"{q(MAIN, 'row')}[@r='25']")
    footer = sheet_data.find(f"{q(MAIN, 'row')}[@r='26']")
    merges = sheet.find(q(MAIN, "mergeCells"))
    for index, (name, supplied, quantity) in enumerate(parts):
        number = 25 + index
        row = source if index == 0 else deepcopy(source)
        if index:
            row.set("r", str(number))
            for cell in row:
                cell.set("r", cell.get("r").rstrip("0123456789") + str(number))
            footer.addprevious(row)
            for start, end in (("A", "C"), ("D", "F"), ("G", "H")):
                etree.SubElement(merges, q(MAIN, "mergeCell"), ref=f"{start}{number}:{end}{number}")
        for column, value in zip("ADG", (name, supplied, quantity)):
            set_cell(row.find(f"{q(MAIN, 'c')}[@r='{column}{number}']"), value)

    if len(parts) > 1:
        last = 25 + len(parts)
        footer.set("r", str(last))
        for cell in footer:
            cell.set("r", cell.get("r").rstrip("0123456789") + str(last))
        merges.set("count", str(len(merges)))
        sheet.find(q(MAIN, "dimension")).set("ref", f"A1:AL{last}")
        print_area = workbook.find(f".//{q(MAIN, 'definedName')}[@name='_xlnm.Print_Area']")
        print_area.text = print_area.text.rsplit("$", 1)[0] + f"${last}"


def chiller_report_filename(repair, manufacturer_name, order):
    def part(value, fallback):
        cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '-', str(value or '').strip()).strip(' .')
        return cleaned[:48].rstrip(' .') or fallback

    manufacturer = part(manufacturer_name, "厂家未填写")
    date = calendar_date.fromisoformat(str(repair["completed_date"])).strftime("%y%m%d")
    site = part(dict(order).get("client_name"), "站点未填写")
    position = part(repair["position_number"], "位置号未填写")
    return f"{manufacturer}_{date}_{site}_{position}.xlsx"


def add_photos(package, sheet, drawing, relationships, photos):
    template_anchor = next(anchor for anchor in drawing if anchor.find(q(XDR, "pic")) is not None)
    picture_template = template_anchor.find(q(XDR, "pic"))
    original_offset = picture_template.find(f"./{q(XDR, 'spPr')}/{q(DRAW, 'xfrm')}/{q(DRAW, 'off')}")
    original_row_offset = template_anchor.findtext(f"./{q(XDR, 'from')}/{q(XDR, 'rowOff')}")
    photo_area_top = int(original_offset.get("y")) - int(original_row_offset)
    for anchor in list(drawing):
        drawing.remove(anchor)
    for relationship in list(relationships):
        relationships.remove(relationship)
    if not photos:
        return

    # Use the full A–H photo area, with at most two photos per row. Excel
    # column widths are character units and row heights are points.
    columns = 1 if len(photos) == 1 else 2
    rows = (len(photos) + columns - 1) // columns
    sheet_columns = sheet.find(q(MAIN, "cols"))
    photo_columns = [int(float(col.get("width")) * 7) * 9525 for col in sheet_columns
                     if int(col.get("min")) <= 8]
    sheet_rows = sheet.find(q(MAIN, "sheetData"))
    photo_rows = [round(float(sheet_rows.find(f"{q(MAIN, 'row')}[@r='{row}']").get("ht")) * 12700)
                  for row in (19, 20)]
    padding = 12 * 9525
    cell_height = sum(photo_rows) // rows

    for index, photo in enumerate(photos):
        column = (index % columns) * 4
        max_width = sum(photo_columns[column:column + (8 if columns == 1 else 4)]) - 2 * padding
        available_height = max(1, cell_height - 2 * padding)
        picture = deepcopy(picture_template)
        transform = picture.find(f"./{q(XDR, 'spPr')}/{q(DRAW, 'xfrm')}")
        size = transform.find(q(DRAW, "ext"))
        with Image.open(photo["path"]) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1200, 1200))
            factor = min(max_width / image.width, available_height / image.height)
            width, height = max(1, int(image.width * factor)), max(1, int(image.height * factor))
            name = f"repair-{index + 1}.png"
            stream = BytesIO()
            image.save(stream, format="PNG")
            package.writestr(f"xl/media/{name}", stream.getvalue())
        x = sum(photo_columns[:column]) + (max_width - width) // 2 + padding
        y = (index // columns) * cell_height + (cell_height - height) // 2
        marker = etree.Element(q(XDR, "from"))
        col_index = 0
        col_offset = x
        while col_offset >= photo_columns[col_index]:
            col_offset -= photo_columns[col_index]
            col_index += 1
        row_index = 18 + int(y >= photo_rows[0])
        row_offset = y - (photo_rows[0] if row_index == 19 else 0)
        for key, value in (("col", col_index), ("colOff", col_offset), ("row", row_index), ("rowOff", row_offset)):
            etree.SubElement(marker, q(XDR, key)).text = str(value)
        offset = transform.find(q(DRAW, "off"))
        offset.set("x", str(x))
        offset.set("y", str(photo_area_top + y))
        size.set("cx", str(width))
        size.set("cy", str(height))
        identity = picture.find(f"./{q(XDR, 'nvPicPr')}/{q(XDR, 'cNvPr')}")
        identity.set("id", str(index + 1))
        identity.set("name", f"Repair photo {index + 1}")
        identity.set("descr", photo.get("caption") or "")
        for child in list(identity):
            identity.remove(child)
        rel_id = f"rId{index + 1}"
        picture.find(f"./{q(XDR, 'blipFill')}/{q(DRAW, 'blip')}").set(q(REL, "embed"), rel_id)
        etree.SubElement(relationships, q(PKG, "Relationship"),
                         Id=rel_id, Type=f"{REL}/image", Target=f"../media/{name}")
        anchor = etree.SubElement(drawing, q(XDR, "oneCellAnchor"))
        anchor.append(marker)
        etree.SubElement(anchor, q(XDR, "ext"), cx=str(width), cy=str(height))
        anchor.append(picture)
        etree.SubElement(anchor, q(XDR, "clientData"))


def build_chiller_workbook(repair, details, order, photos, *, template_path, manufacturer_name=""):
    output = BytesIO()
    with ZipFile(template_path) as template, ZipFile(output, "w", ZIP_DEFLATED) as package:
        sheet, workbook, drawing, relationships = (
            etree.fromstring(template.read(part)) for part in (SHEET, WORKBOOK, DRAWING, DRAWING_RELS)
        )
        techs = dict.fromkeys(photo["technician"] for photo in photos if photo["technician"])
        date = calendar_date.fromisoformat(str(repair["completed_date"])).strftime("%m/%d/%Y")
        steps = (line.strip() for line in details.get("steps", "").splitlines())
        site = dict(order).get("client_name") or order["site_address"] or order["order_number"]
        warranty = {"Within warranty": "Yes", "Beyond warranty": "No", "Pending confirmation": "Yes"}.get(
            details.get("warranty"), details.get("warranty"))
        values = {
            "B2": f"{order['order_number']} - {site} - {date}",
            "C4": date, "F4": ", ".join(techs) or repair["owner_name"],
            "C5": "Sanhe Tongfei Refrigeration Co., Ltd.",
            "C6": details.get("product_model") or "15Kw",
            "G6": repair["equipment_number"], "C7": order["site_address"],
            "E8": details.get("start"), "H8": details.get("stop"),
            # Problem Description comes from the repair record's explicit fault field.
            # Fall back to the report payload for legacy/alternate callers.
            "B10": repair["equipment_model"], "D10": repair["fault"] or details.get("fault"), "H10": details.get("analysis"),
            "B11": "\n".join(f"{number}. {step}" for number, step in enumerate(filter(None, steps), 1)),
            "B12": repair["result"], "F16": warranty,
        }
        cells = {cell.get("r"): cell for cell in sheet.iter(q(MAIN, "c"))}
        for ref, value in values.items():
            set_cell(cells[ref], value)
        parts = []
        for line in details.get("parts", "").splitlines():
            if line.strip():
                name, supplied, quantity = (part.strip() for part in (line.split("|") + ["", ""])[:3])
                parts.append((name, supplied, int(quantity) if quantity.isascii() and quantity.isdecimal() and len(quantity) <= 9 else quantity))
        for address in ("A25", "D25", "G25"):
            set_cell(cells[address], None)
        fill_parts(sheet, workbook, parts)
        add_photos(package, sheet, drawing, relationships, photos)
        replacements = dict(zip((SHEET, WORKBOOK, DRAWING, DRAWING_RELS), (sheet, workbook, drawing, relationships)))
        shared_path = "xl/sharedStrings.xml"
        shared = etree.fromstring(template.read(shared_path))
        used = {int(cell.findtext(q(MAIN, "v"))) for cell in sheet.iter(q(MAIN, "c")) if cell.get("t") == "s"}
        for index, entry in enumerate(shared):
            if index not in used:
                for child in list(entry):
                    entry.remove(child)
        replacements[shared_path] = shared
        for name in template.namelist():
            if name.startswith("xl/media/"):
                continue
            package.writestr(name, etree.tostring(replacements[name], encoding="UTF-8", xml_declaration=True)
                             if name in replacements else template.read(name))
    output.seek(0)
    return output

