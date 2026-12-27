"""Fill the customer's original Chiller Service Report workbook."""
from copy import deepcopy
from datetime import date as calendar_date
from io import BytesIO
import re
import math
import unicodedata
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree
from PIL import Image, ImageDraw, ImageFont, ImageOps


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
STYLES = "xl/styles.xml"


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


def align_report_left(sheet, styles):
    """Use left alignment throughout without changing other cell formatting."""
    xfs = styles.find(q(MAIN, "cellXfs"))
    left_styles = {}
    for cell in sheet.iter(q(MAIN, "c")):
        style = int(cell.get("s", "0"))
        if style not in left_styles:
            xf = deepcopy(xfs[style])
            alignment = xf.find(q(MAIN, "alignment"))
            if alignment is None:
                alignment = etree.Element(q(MAIN, "alignment"))
                xf.insert(0, alignment)
            alignment.set("horizontal", "left")
            xf.set("applyAlignment", "1")
            left_styles[style] = len(xfs)
            xfs.append(xf)
        cell.set("s", str(left_styles[style]))
    xfs.set("count", str(len(xfs)))


def fit_report_cells(sheet, styles, values):
    """Wrap report values inside their cells and grow rows for merged cells too."""
    def coordinates(ref):
        match = re.fullmatch(r"([A-Z]+)(\d+)", ref)
        column = 0
        for char in match.group(1):
            column = column * 26 + ord(char) - 64
        return column, int(match.group(2))

    widths = {}
    columns = sheet.find(q(MAIN, "cols"))
    if columns is not None:
        for col in columns:
            for index in range(int(col.get("min")), int(col.get("max")) + 1):
                widths[index] = float(col.get("width", 8.43))
    merged = {}
    merges = sheet.find(q(MAIN, "mergeCells"))
    if merges is not None:
        for item in merges:
            first, last = item.get("ref").split(":")
            merged[first] = (*coordinates(first), *coordinates(last))
    data = sheet.find(q(MAIN, "sheetData"))
    rows = {int(row.get("r")): row for row in data.findall(q(MAIN, "row"))}
    cells = {cell.get("r"): cell for cell in sheet.iter(q(MAIN, "c"))}
    defaults = sheet.find(q(MAIN, "sheetFormatPr"))
    default_height = float(defaults.get("defaultRowHeight", 15)) if defaults is not None else 15
    xfs = styles.find(q(MAIN, "cellXfs"))
    borders = styles.find(q(MAIN, "borders"))
    border_styles = {}

    def border_style(style, remove_top=False, remove_bottom=False):
        if borders is None or not (remove_top or remove_bottom):
            return style
        key = (style, remove_top, remove_bottom)
        if key not in border_styles:
            xf = deepcopy(xfs[style])
            border = deepcopy(borders[int(xf.get("borderId", "0"))])
            for side, remove in (("top", remove_top), ("bottom", remove_bottom)):
                edge = border.find(q(MAIN, side))
                if remove and edge is not None:
                    edge.attrib.clear()
                    for child in list(edge):
                        edge.remove(child)
            xf.set("borderId", str(len(borders)))
            xf.set("applyBorder", "1")
            borders.append(border)
            border_styles[key] = len(xfs)
            xfs.append(xf)
        return border_styles[key]
    fonts = styles.find(q(MAIN, "fonts"))
    wrapped_styles = {}
    heights = {}
    for ref, value in values.items():
        if not isinstance(value, str) or not value or ref not in cells:
            continue
        cell = cells[ref]
        style = int(cell.get("s", "0"))
        if style not in wrapped_styles:
            xf = deepcopy(xfs[style])
            alignment = xf.find(q(MAIN, "alignment"))
            if alignment is None:
                alignment = etree.Element(q(MAIN, "alignment"))
                xf.insert(0, alignment)
            alignment.set("wrapText", "1")
            alignment.set("shrinkToFit", "0")
            alignment.set("vertical", "top")
            xf.set("applyAlignment", "1")
            wrapped_styles[style] = len(xfs)
            xfs.append(xf)
        cell.set("s", str(wrapped_styles[style]))
        c1, r1, c2, r2 = merged.get(ref, (*coordinates(ref), *coordinates(ref)))
        # Excel cannot reliably autofit merged cells. Estimate display width using
        # double width for Chinese characters and preserve explicit soft breaks.
        font = fonts[int(xfs[style].get("fontId", "0"))] if fonts is not None else None
        size_node = font.find(q(MAIN, "sz")) if font is not None else None
        font_size = float(size_node.get("val", 11)) if size_node is not None else 11
        width = max(4, (sum(widths.get(col, 8.43) for col in range(c1, c2 + 1)) - 3) * min(1, 11 / font_size) * 0.85)
        def display_width(line):
            return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in line)
        lines = sum(max(1, math.ceil(display_width(line) / width)) for line in value.split("\n"))
        required = math.ceil(max(20, font_size * 1.5) * lines + 8)
        heights[(r1, r2)] = max(heights.get((r1, r2), 0), required)

    def shift_ref(ref, boundary, count, extend=False):
        col, row = coordinates(ref)
        letters = re.match(r"[A-Z]+", ref).group()
        return f"{letters}{row + count if row > boundary or extend else row}"

    # Work upwards so insertions below a cell do not change its coordinates.
    # Excel limits a row to 409 points, so long merged cells need extra rows.
    for (r1, r2), required in sorted(heights.items(), reverse=True):
        span = [rows[r] for r in range(r1, r2 + 1) if r in rows]
        current = sum(float(row.get("ht", default_height)) for row in span)
        remaining = max(0, required - current)
        for row in span:
            if not remaining:
                break
            height = float(row.get("ht", default_height))
            extra = min(remaining, max(0, 409 - height))
            row.set("ht", str(height + extra))
            row.set("customHeight", "1")
            remaining -= extra
        if not remaining:
            continue
        count = math.ceil(remaining / 409)
        for row in reversed(data.findall(q(MAIN, "row"))):
            number = int(row.get("r"))
            if number <= r2:
                continue
            row.set("r", str(number + count))
            for cell in row.findall(q(MAIN, "c")):
                cell.set("r", shift_ref(cell.get("r"), r2, count))
        anchor = rows.get(r2)
        if anchor is None:
            anchor = etree.Element(q(MAIN, "row"), r=str(r2))
            following = next((row for row in data.findall(q(MAIN, "row")) if int(row.get("r")) > r2), None)
            if following is None:
                data.append(anchor)
            else:
                following.addprevious(anchor)
        source_row = anchor
        added_rows = []
        for index in range(count):
            height = min(409, remaining)
            new_row = etree.Element(q(MAIN, "row"), r=str(r2 + index + 1), ht=str(height), customHeight="1")
            anchor.addnext(new_row)
            anchor = new_row
            added_rows.append(new_row)
            remaining -= height
        covered_columns = set()
        merge_sources = {}
        if merges is not None:
            for item in merges:
                first, last = item.get("ref").split(":")
                first_col, first_row = coordinates(first)
                last_col, last_row = coordinates(last)
                if first_row <= r2 <= last_row:
                    covered_columns.update(range(first_col, last_col + 1))
                    for column in range(first_col, last_col + 1):
                        merge_sources[column] = cells.get(first)
                item.set("ref", shift_ref(first, r2, count) + ":" + shift_ref(last, r2, count, extend=first_row <= r2 <= last_row))
            # Extend every column at this boundary, including the labels and
            # empty formatted cells to the left of the long text.
            source_cells = {coordinates(cell.get("r"))[0]: cell for cell in source_row.findall(q(MAIN, "c"))}
            for column in range(1, 9):
                if column not in source_cells:
                    ref = f"{chr(64 + column)}{r2}"
                    template_cell = merge_sources.get(column)
                    cell = etree.Element(q(MAIN, "c"), r=ref)
                    if template_cell is not None and template_cell.get("s") is not None:
                        cell.set("s", template_cell.get("s"))
                    source_row.append(cell)
                    source_cells[column] = cell
            for column in range(1, 9):
                cell = source_cells[column]
                ref = cell.get("r")
                if column not in covered_columns:
                    etree.SubElement(merges, q(MAIN, "mergeCell"), ref=f"{ref}:{shift_ref(ref, r2, count, extend=True)}")
                original_style = int(cell.get("s", "0"))
                cell.set("s", str(border_style(original_style, remove_bottom=True)))
                for index, new_row in enumerate(added_rows):
                    new_cell = etree.SubElement(new_row, q(MAIN, "c"), r=shift_ref(ref, r2, index + 1, extend=True))
                    new_cell.set("s", str(border_style(original_style, remove_top=True, remove_bottom=index < count - 1)))
            for cell in sorted(source_row.findall(q(MAIN, "c")), key=lambda item: coordinates(item.get("r"))[0]):
                source_row.append(cell)
            merges.set("count", str(len(merges)))
        rows = {int(row.get("r")): row for row in data.findall(q(MAIN, "row"))}
    xfs.set("count", str(len(xfs)))
    if borders is not None:
        borders.set("count", str(len(borders)))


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


def chiller_combined_report_filename(repair, manufacturer_name, order):
    def part(value, fallback):
        cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '-', str(value or '').strip()).strip(' .')
        return cleaned[:48].rstrip(' .') or fallback

    manufacturer = part(manufacturer_name, "厂家未填写")
    date = calendar_date.fromisoformat(str(repair["completed_date"])).strftime("%y%m%d")
    site = part(dict(order).get("client_name"), "站点未填写")
    return f"{manufacturer}_{date}_{site}_维修日报.xlsx"


def arrange_photo_box(sheet, photo_cell, photo_groups):
    """Fit up to eight photos in the template box, or reserve a short pointer."""
    photos = [(group.get("position_number") or "位置号未填写", photo)
              for group in photo_groups for photo in (group.get("photos") or [])]
    ref = photo_cell.get("r")
    first_row = int(re.search(r"\d+$", ref).group())
    last_row = first_row
    merges = sheet.find(q(MAIN, "mergeCells"))
    if merges is not None:
        for merge in merges:
            start, end = merge.get("ref").split(":")
            if start == ref:
                last_row = int(re.search(r"\d+$", end).group())
                break
    inline = 0 < len(photos) <= 8
    height = math.ceil(len(photos) / 4) * 150 if inline else 24
    data = sheet.find(q(MAIN, "sheetData"))
    rows = {int(row.get("r")): row for row in data.findall(q(MAIN, "row"))}
    for number in range(first_row, last_row + 1):
        row = rows.get(number)
        if row is None:
            row = etree.Element(q(MAIN, "row"), r=str(number))
            following = next((item for item in data.findall(q(MAIN, "row")) if int(item.get("r")) > number), None)
            if following is None:
                data.append(row)
            else:
                following.addprevious(row)
        row.set("ht", str(height - (last_row - first_row) if number == first_row else 1))
        row.set("customHeight", "1")
    set_cell(photo_cell, "见下方" if len(photos) > 8 else "")
    if not inline:
        return []
    return [{"photo": photo, "position": position, "row": first_row, "column": (index % 4) * 2,
             "offset_points": (index // 4) * 150} for index, (position, photo) in enumerate(photos)]


def add_photo_section(sheet, workbook, photo_groups):
    sheet_data = sheet.find(q(MAIN, "sheetData"))
    last_row = max((int(row.get("r")) for row in sheet_data.findall(q(MAIN, "row"))), default=26)
    merges = sheet.find(q(MAIN, "mergeCells"))
    if merges is None:
        merges = etree.SubElement(sheet, q(MAIN, "mergeCells"), count="0")
    placements = []

    def add_row(number, height, text=None):
        row = etree.SubElement(sheet_data, q(MAIN, "row"), r=str(number), ht=str(height), customHeight="1")
        if text is not None:
            cell = etree.SubElement(row, q(MAIN, "c"), r=f"A{number}", t="inlineStr")
            node = etree.SubElement(etree.SubElement(cell, q(MAIN, "is")), q(MAIN, "t"))
            node.set(q(XML, "space"), "preserve")
            node.text = text
            etree.SubElement(merges, q(MAIN, "mergeCell"), ref=f"A{number}:H{number}")
        return row

    for group in photo_groups:
        position = str(group.get("position_number") or "位置号未填写").strip()
        photos = group.get("photos") or []
        last_row += 1
        add_row(last_row, 24, f"Position: {position}")
        if not photos:
            last_row += 1
            add_row(last_row, 24, "No photos")
            continue
        for index, photo in enumerate(photos):
            if index % 4 == 0:
                last_row += 1
                add_row(last_row, 150)
            placements.append({"photo": photo, "row": last_row, "column": (index % 4) * 2})

    merges.set("count", str(len(merges)))
    dimension = sheet.find(q(MAIN, "dimension"))
    if dimension is not None:
        dimension.set("ref", f"A1:AL{last_row}")
    print_area = workbook.find(f".//{q(MAIN, 'definedName')}[@name='_xlnm.Print_Area']")
    if print_area is not None:
        print_area.text = re.sub(r"\$\d+$", f"${last_row}", print_area.text or "")
    return placements, last_row


def add_photos(package, sheet, drawing, relationships, placements, progress_callback=None):
    template_anchor = next(anchor for anchor in drawing if anchor.find(q(XDR, "pic")) is not None)
    picture_template = template_anchor.find(q(XDR, "pic"))
    for anchor in list(drawing):
        drawing.remove(anchor)
    for relationship in list(relationships):
        relationships.remove(relationship)
    if not placements:
        return

    # Put four photos on each dedicated worksheet row. The visible position
    # header rows are inserted between equipment groups by add_photo_section.
    sheet_columns = sheet.find(q(MAIN, "cols"))
    widths = [8.43] * 8
    for col in sheet_columns:
        width = float(col.get("width", "8.43"))
        minimum = int(col.get("min", "1"))
        maximum = int(col.get("max", str(minimum)))
        for index in range(max(0, minimum - 1), min(8, maximum)):
            widths[index] = width
    photo_columns = [int(width * 7) * 9525 for width in widths]
    padding = 6 * 9525
    for index, placement in enumerate(placements):
        photo = placement["photo"]
        column = placement["column"]
        group_width = sum(photo_columns[column:column + 2])
        max_width = group_width - 2 * padding
        available_height = 150 * 12700 - 2 * padding
        picture = deepcopy(picture_template)
        transform = picture.find(f"./{q(XDR, 'spPr')}/{q(DRAW, 'xfrm')}")
        if transform is None:
            transform = etree.Element(q(DRAW, "xfrm"))
            picture.find(q(XDR, "spPr")).insert(0, transform)
            etree.SubElement(transform, q(DRAW, "off"), x="0", y="0")
            etree.SubElement(transform, q(DRAW, "ext"), cx="1", cy="1")
        size = transform.find(q(DRAW, "ext"))
        with Image.open(photo["path"]) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1200, 1200))
            if placement.get("position"):
                # Keep the equipment identity visible when several groups share the box.
                label = str(placement["position"])
                font_size = max(10, min(48, image.width // 14))
                font = ImageFont.load_default(size=font_size)
                while font_size > 8 and font.getlength(label) > image.width - 8:
                    font_size -= 1
                    font = ImageFont.load_default(size=font_size)
                captioned = Image.new("RGB", (image.width, image.height + font_size * 2), "white")
                captioned.paste(image, (0, 0))
                draw = ImageDraw.Draw(captioned)
                try:
                    draw.text((4, image.height + 2), label, font=font, fill="black")
                except UnicodeEncodeError:
                    draw.text((4, image.height + 2), label.encode("ascii", "replace").decode(), font=font, fill="black")
                image = captioned
            factor = min(max_width / image.width, available_height / image.height)
            width, height = max(1, int(image.width * factor)), max(1, int(image.height * factor))
            name = f"repair-{index + 1}.png"
            stream = BytesIO()
            image.save(stream, format="PNG")
            package.writestr(f"xl/media/{name}", stream.getvalue())
        marker = etree.Element(q(XDR, "from"))
        col_offset = padding + max(0, (max_width - width) // 2)
        row_offset = int(placement.get("offset_points", 0) * 12700) + padding + max(0, (available_height - height) // 2)
        for key, value in (("col", column), ("colOff", col_offset),
                           ("row", int(placement["row"]) - 1), ("rowOff", row_offset)):
            etree.SubElement(marker, q(XDR, key)).text = str(value)
        offset = transform.find(q(DRAW, "off"))
        offset.set("x", "0")
        offset.set("y", "0")
        size.set("cx", str(width))
        size.set("cy", str(height))
        identity = picture.find(f"./{q(XDR, 'nvPicPr')}/{q(XDR, 'cNvPr')}")
        identity.set("id", str(index + 1))
        identity.set("name", f"Repair photo {index + 1}")
        identity.set("descr", " · ".join(str(value) for value in (placement.get("position"), photo.get("caption")) if value))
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
        if progress_callback:
            progress_callback(index + 1, len(placements))


def build_chiller_workbook(repair, details, order, photos, *, template_path, manufacturer_name="", manufacturer_warranty_info=""):
    return build_combined_chiller_workbook(
        [{"repair": repair, "details": details, "photos": photos}], order,
        template_path=template_path, manufacturer_name=manufacturer_name, manufacturer_warranty_info=manufacturer_warranty_info,
    )


def build_combined_chiller_workbook(reports, order, *, template_path, manufacturer_name="", manufacturer_warranty_info="", missing_fault_label="Fault not recorded", progress_callback=None):
    if not reports:
        raise ValueError("At least one repair report is required")
    output = BytesIO()
    with ZipFile(template_path) as template, ZipFile(output, "w", ZIP_DEFLATED) as package:
        sheet, workbook, drawing, relationships = (
            etree.fromstring(template.read(part)) for part in (SHEET, WORKBOOK, DRAWING, DRAWING_RELS)
        )
        styles = etree.fromstring(template.read(STYLES))
        repair = reports[0]["repair"]
        details = reports[0]["details"]
        positions = []
        product_models = []
        faults = []
        analyses = []
        all_steps = []
        results = []
        warranties = []
        parts = []
        technicians = []
        photo_groups = []
        for report in reports:
            item_repair, item_details = report["repair"], report["details"]
            position = str(item_repair["position_number"] or "位置号未填写").strip()
            positions.append(position)
            model = str(item_details.get("product_model") or "15Kw").strip()
            if model and model not in product_models:
                product_models.append(model)
            fault = " ".join(str(item_repair["fault"] or item_details.get("fault") or "").split()).strip() or missing_fault_label
            analysis = str(item_details.get("analysis") or "").strip().replace("\n", " ")
            result = " ".join(str(item_repair["result"] or "").splitlines()).strip()
            if fault:
                faults.append(f"{position}: {fault}")
            if analysis:
                analyses.append(f"{position}: {analysis}")
            steps = [line.strip() for line in str(item_details.get("steps") or "").splitlines() if line.strip()]
            if steps:
                all_steps.append(f"Position: {position}\n" + "\n".join(
                    f"{step_number}. {step}" for step_number, step in enumerate(steps, 1)))
            if result:
                results.append(f"{position}: {result}")
            raw_warranty = str(item_details.get("warranty") or "").strip()
            warranty = {"within warranty": "Yes", "beyond warranty": "No", "yes": "Yes", "no": "No",
                        "质保内": "Yes", "质保外": "No", "待确认": "Pending confirmation"}.get(raw_warranty.lower(), raw_warranty)
            warranties.append((position, warranty))
            for line in str(item_details.get("parts") or "").splitlines():
                if line.strip():
                    name, supplied, quantity = (part.strip() for part in (line.split("|") + ["", ""])[:3])
                    parts.append((f"{position}: {name}", supplied,
                                  int(quantity) if quantity.isascii() and quantity.isdecimal() and len(quantity) <= 9 else quantity))
            item_photos = report.get("photos") or []
            technicians.extend(photo["technician"] for photo in item_photos if photo.get("technician"))
            if item_repair.get("owner_name"):
                technicians.append(item_repair["owner_name"])
            photo_groups.append({"position_number": position, "photos": item_photos})
        date = calendar_date.fromisoformat(str(repair["completed_date"])).strftime("%m/%d/%Y")
        warranty_values = {value for _, value in warranties}
        if len(warranty_values) == 1 and warranty_values <= {"Yes", "No"}:
            warranty_summary = next(iter(warranty_values))
        else:
            warranty_summary = "\n".join(f"{position}: {value}" for position, value in warranties if value)
        site = dict(order).get("client_name") or order["site_address"] or order["order_number"]
        values = {
            "B2": f"{order['order_number']} - {site} - {date}",
            "C4": date, "F4": ", ".join(dict.fromkeys(technicians)) or repair["owner_name"],
            "C5": "Sanhe Tongfei Refrigeration Co., Ltd.",
            "C6": "\n".join(positions),
            "G6": manufacturer_warranty_info or "", "C7": order["site_address"],
            "E8": next((item["details"].get("start") for item in reports if item["details"].get("start")), ""),
            "H8": next((item["details"].get("stop") for item in reversed(reports) if item["details"].get("stop")), ""),
            # Problem Description comes from the repair record's explicit fault field.
            # Fall back to the report payload for legacy/alternate callers.
            "B10": "\n".join(product_models) or "15Kw", "D10": "\n".join(faults), "H10": "\n".join(analyses),
            "B11": "\n\n".join(all_steps), "B12": "\n".join(results), "F16": warranty_summary,
        }
        cells = {cell.get("r"): cell for cell in sheet.iter(q(MAIN, "c"))}
        from invoice_tool.service_reports.manufacturer_templates import CATL_FIELDS
        catl_layout = any(merge.get("ref") == "A29:H30" for merge in sheet.iter(q(MAIN, "mergeCell")))
        photo_ref = "A29" if catl_layout else "A19"
        if catl_layout:
            values = {CATL_FIELDS.get(ref, ref): value for ref, value in values.items()}
        if photo_ref not in cells:
            row19 = sheet.find(f".//{q(MAIN, 'row')}[@r='19']")
            if row19 is None:
                data = sheet.find(q(MAIN, "sheetData"))
                row19 = etree.Element(q(MAIN, "row"), r="19")
                following = next((row for row in data.findall(q(MAIN, "row")) if int(row.get("r")) > 19), None)
                if following is None:
                    data.append(row19)
                else:
                    following.addprevious(row19)
            cells["A19"] = etree.Element(q(MAIN, "c"), r="A19")
            row19.insert(0, cells["A19"])
        for ref, value in values.items():
            set_cell(cells[ref], value)
        if catl_layout:
            if parts:
                # The CATL format has a merged parts area for each column.
                for index, ref in enumerate(("A33", "D33", "G33")):
                    value = "\n".join(str(part[index] or "") for part in parts)
                    values[ref] = value
                    set_cell(cells[ref], value)
        else:
            for address in ("A25", "D25", "G25"):
                set_cell(cells[address], None)
            fill_parts(sheet, workbook, parts)
        fit_report_cells(sheet, styles, values)
        placements = arrange_photo_box(sheet, cells[photo_ref], photo_groups)
        if sum(len(group["photos"]) for group in photo_groups) > 8:
            placements, _ = add_photo_section(sheet, workbook, photo_groups)
        add_photos(package, sheet, drawing, relationships, placements, progress_callback)
        align_report_left(sheet, styles)
        replacements = dict(zip((SHEET, WORKBOOK, DRAWING, DRAWING_RELS), (sheet, workbook, drawing, relationships)))
        replacements[STYLES] = styles
        shared_path = "xl/sharedStrings.xml"
        shared = etree.fromstring(template.read(shared_path)) if shared_path in template.namelist() else []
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
