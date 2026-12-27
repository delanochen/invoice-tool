"""Validate and prepare XLSX layouts used by the field repair report."""
from datetime import date, datetime, time
from io import BytesIO
from zipfile import BadZipFile, ZipFile

from openpyxl import load_workbook
from openpyxl.drawing.image import Image as WorksheetImage
from openpyxl.utils import get_column_letter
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


def _cell_text(value):
    if value is None:
        return ""
    if isinstance(value, (datetime, date, time)):
        return value.isoformat(sep=" ") if isinstance(value, datetime) else value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def report_template_grid(content, max_rows=120, max_columns=16):
    """Flatten a stored template into a preview grid, keeping merged areas."""
    try:
        workbook = load_workbook(BytesIO(content), keep_links=False, data_only=True)
    except (BadZipFile, ValueError, TypeError, KeyError, OSError, AttributeError, SyntaxError) as error:
        raise ValueError("无法读取工单报告模板。") from error
    sheet = workbook.active
    last_row = min(sheet.max_row or 1, max_rows)
    last_column = min(sheet.max_column or 1, max_columns)
    covered = set()
    spans = {}
    used_columns = set()
    used_rows = set()
    for item in sheet.merged_cells.ranges:
        if item.min_row > last_row or item.min_col > last_column:
            continue
        row_span = min(item.max_row, last_row) - item.min_row + 1
        column_span = min(item.max_col, last_column) - item.min_col + 1
        spans[(item.min_row, item.min_col)] = (row_span, column_span)
        used_columns.update(range(item.min_col, item.min_col + column_span))
        used_rows.update(range(item.min_row, item.min_row + row_span))
        for row in range(item.min_row, item.min_row + row_span):
            for column in range(item.min_col, item.min_col + column_span):
                if (row, column) != (item.min_row, item.min_col):
                    covered.add((row, column))
    rows = []
    for row in range(1, last_row + 1):
        cells = []
        for column in range(1, last_column + 1):
            if (row, column) in covered:
                continue
            value = sheet.cell(row=row, column=column).value
            text = _cell_text(value)
            if text:
                used_columns.add(column)
                used_rows.add(row)
            row_span, column_span = spans.get((row, column), (1, 1))
            cells.append((column, {
                "text": text,
                "rowspan": row_span,
                "colspan": column_span,
                "numeric": isinstance(value, (int, float)) and not isinstance(value, bool),
            }))
        rows.append(cells)
    # 模板常把格式刷到 H 列以外的空列 / 空行，预览里裁掉右侧和底部完全空白的部分。
    keep_columns = max(used_columns or {1})
    keep_rows = max(used_rows or {1})
    widths = []
    for column in range(1, keep_columns + 1):
        dimension = sheet.column_dimensions.get(get_column_letter(column))
        width = getattr(dimension, "width", None) if dimension is not None else None
        widths.append(float(width) if width else 8.43)
    total_width = sum(widths) or 1.0
    column_widths = [round(width / total_width * 100, 2) for width in widths]
    return {
        "sheet_name": sheet.title,
        "rows": [[cell for column, cell in row if column <= keep_columns] for row in rows[:keep_rows]],
        "column_widths": column_widths,
        "truncated": (sheet.max_row or 1) > last_row or (sheet.max_column or 1) > last_column,
    }
