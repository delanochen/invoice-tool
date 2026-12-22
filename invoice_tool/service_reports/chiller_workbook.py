"""Fill the customer's original Chiller Service Report workbook."""
from copy import deepcopy
from datetime import date as calendar_date
from io import BytesIO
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


def add_photos(package, drawing, relationships, photos):
    slots = sorted(
        (anchor for anchor in drawing if anchor.find(q(XDR, "pic")) is not None),
        key=lambda anchor: int(anchor.find(f"./{q(XDR, 'from')}/{q(XDR, 'col')}").text),
    )
    for anchor in list(drawing):
        drawing.remove(anchor)
    for relationship in list(relationships):
        relationships.remove(relationship)
    rows = (len(photos) + len(slots) - 1) // len(slots)
    for index, photo in enumerate(photos):
        slot = slots[index % len(slots)]
        marker = deepcopy(slot.find(q(XDR, "from")))
        picture = deepcopy(slot.find(q(XDR, "pic")))
        size = picture.find(f"./{q(XDR, 'spPr')}/{q(DRAW, 'xfrm')}/{q(DRAW, 'ext')}")
        max_width, slot_height = int(size.get("cx")), int(size.get("cy"))
        available_height = slot_height // rows
        with Image.open(photo["path"]) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1200, 1200))
            factor = min(max_width / image.width, available_height / image.height)
            width, height = int(image.width * factor), int(image.height * factor)
            name = f"repair-{index + 1}.png"
            stream = BytesIO()
            image.save(stream, format="PNG")
            package.writestr(f"xl/media/{name}", stream.getvalue())
        marker_col = marker.find(q(XDR, "colOff"))
        marker_row = marker.find(q(XDR, "rowOff"))
        marker_col.text = str(int(marker_col.text) + (max_width - width) // 2)
        marker_row.text = str(int(marker_row.text) + (index // len(slots)) * available_height)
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


def build_chiller_workbook(repair, details, order, photos, *, template_path):
    output = BytesIO()
    with ZipFile(template_path) as template, ZipFile(output, "w", ZIP_DEFLATED) as package:
        sheet, workbook, drawing, relationships = (
            etree.fromstring(template.read(part)) for part in (SHEET, WORKBOOK, DRAWING, DRAWING_RELS)
        )
        techs = dict.fromkeys(photo["technician"] for photo in photos if photo["technician"])
        date = calendar_date.fromisoformat(str(repair["completed_date"])).strftime("%m/%d/%Y")
        steps = (line.strip() for line in details.get("steps", "").splitlines())
        site = dict(order).get("client_name") or order["site_address"] or order["order_number"]
        warranty = {"Within warranty": "Yes", "Beyond warranty": "No"}.get(details.get("warranty"), details.get("warranty"))
        values = {
            "B2": f"{order['order_number']} - {site} - {date}",
            "C4": date, "F4": ", ".join(techs) or repair["owner_name"],
            "C5": details.get("supplier"), "C6": details.get("product_info") or repair["equipment_model"],
            "G6": repair["equipment_number"], "C7": order["site_address"],
            "E8": details.get("start"), "H8": details.get("stop"),
            "B10": repair["equipment_model"], "D10": repair["fault"], "H10": details.get("analysis"),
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
        add_photos(package, drawing, relationships, photos)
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

