"""Validate and prepare XLSX layouts used by the field repair report."""
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.drawing.image import Image as WorksheetImage
from PIL import Image

MAX_TEMPLATE_BYTES = 5 * 1024 * 1024
CATL_FIELDS = {
    "C7": "C8", "E8": "E9", "H8": "H9", "B10": "B11", "D10": "D11",
    "H10": "H11", "B11": "B14", "B12": "B20", "F16": "F25",
}


def prepare_report_template(content):
    """Keep the worksheet layout and give the exporter a neutral photo anchor."""
    try:
        if not content or len(content) > MAX_TEMPLATE_BYTES:
            raise ValueError
        with ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 32 * 1024 * 1024:
                raise ValueError
        workbook = load_workbook(BytesIO(content), keep_links=False)
        if len(workbook.worksheets) != 1:
            raise ValueError
        sheet = workbook.active
        merges = {str(item) for item in sheet.merged_cells.ranges}
        if "A29:H30" in merges:
            required = {"B2:H2", "B14:H19", "B20:H21", "A33:C34", "D33:F34", "G33:H34"}
            if not required <= merges:
                raise ValueError
            cells = {"B2", "C4", "F4", "C5", "C6", "G6", "A29", "A33", "D33", "G33"}
            cells.update(CATL_FIELDS.values())
        elif {"A25:C25", "D25:F25", "G25:H25"} <= merges:
            cells = {"B2", "C4", "F4", "C5", "C6", "G6", "C7", "E8", "H8",
                     "B10", "D10", "H10", "B11", "B12", "F16", "A19", "A25", "D25", "G25"}
        else:
            raise ValueError
        # A styled empty cell is kept in the XLSX even after openpyxl saves it.
        for ref in cells:
            cell = sheet[ref]
            if cell.__class__.__name__ == "MergedCell":
                raise ValueError
            if cell.value is None and not cell.has_style:
                cell.value = ""
        sheet.print_area = sheet.print_area or f"A1:H{sheet.max_row}"
        sheet._images.clear()
        image = BytesIO()
        Image.new("RGB", (1, 1), "white").save(image, format="PNG")
        image.seek(0)
        sheet.add_image(WorksheetImage(image), "A1")
        output = BytesIO()
        workbook.save(output)
        return output.getvalue()
    except (BadZipFile, ValueError, TypeError, KeyError, OSError, AttributeError, SyntaxError) as error:
        raise ValueError("请选择有效的 XLSX 工单报告模板（支持宁德时代和现有维修日报版式，最大 5 MB）。") from error
