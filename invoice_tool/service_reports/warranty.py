"""Manufacturer warranty status from a nameplate YYMM production code."""

import calendar
import re
from datetime import date, datetime


def manufacture_month_from_equipment_number(equipment_number):
    number = str(equipment_number or "")
    code = number[4:8]
    if not re.fullmatch(r"\d{4}", code):
        return None
    year_part, month = int(code[:2]), int(code[2:])
    if not 1 <= month <= 12:
        return None
    year = 2000 + year_part if year_part <= 49 else 1900 + year_part
    return year, month


def manufacturer_warranty_status(equipment_number, warranty_years, repair_date):
    if warranty_years is None:
        return "Pending confirmation"
    try:
        years = int(warranty_years)
        if years <= 0:
            return "Pending confirmation"
        production = manufacture_month_from_equipment_number(equipment_number)
        if not production:
            return "Pending confirmation"
        if isinstance(repair_date, datetime):
            repair_day = repair_date.date()
        elif isinstance(repair_date, date):
            repair_day = repair_date
        else:
            repair_day = date.fromisoformat(str(repair_date)[:10])
        year, month = production[0] + years, production[1]
        last_day = calendar.monthrange(year, month)[1]
        warranty_end = date(year, month, last_day)
    except (TypeError, ValueError, OverflowError):
        return "Pending confirmation"
    return "Within warranty" if repair_day <= warranty_end else "Beyond warranty"
