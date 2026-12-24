from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree

from invoice_tool.service_reports.chiller_workbook import DRAW, MAIN, XDR, build_chiller_workbook, q


class ChillerWorkbookManufacturerTest(unittest.TestCase):
    def test_manufacturer_is_passed_directly_to_supplier_cell(self):
        with TemporaryDirectory() as directory:
            template = Path(directory) / "template.xlsx"
            with ZipFile(template, "w", ZIP_DEFLATED) as package:
                sheet = etree.Element(q(MAIN, "worksheet"), nsmap={None: MAIN})
                data = etree.SubElement(sheet, q(MAIN, "sheetData"))
                row = etree.SubElement(data, q(MAIN, "row"), r="1")
                merges = etree.SubElement(sheet, q(MAIN, "mergeCells"), count="0")
                etree.SubElement(merges, q(MAIN, "mergeCell"), ref="A25:C25")
                etree.SubElement(merges, q(MAIN, "mergeCell"), ref="D25:F25")
                etree.SubElement(merges, q(MAIN, "mergeCell"), ref="G25:H25")
                for ref in ("B2", "C4", "F4", "C5", "C6", "G6", "C7", "E8", "H8",
                            "B10", "D10", "H10", "B11", "B12", "F16", "A25", "D25", "G25"):
                    etree.SubElement(row, q(MAIN, "c"), r=ref)
                workbook = etree.Element(q(MAIN, "workbook"), nsmap={None: MAIN})
                names = etree.SubElement(workbook, q(MAIN, "definedNames"))
                etree.SubElement(names, q(MAIN, "definedName"), name="_xlnm.Print_Area").text = "Sheet1!$A$1:$AL$26"
                drawing = etree.Element(q(XDR, "wsDr"), nsmap={None: XDR})
                anchor = etree.SubElement(drawing, q(XDR, "oneCellAnchor"))
                offset = etree.SubElement(anchor, q(XDR, "from"))
                for key, value in (("col", "0"), ("colOff", "0"), ("row", "18"), ("rowOff", "0")):
                    etree.SubElement(offset, q(XDR, key)).text = value
                pic = etree.SubElement(anchor, q(XDR, "pic"))
                nv = etree.SubElement(pic, q(XDR, "nvPicPr"))
                etree.SubElement(nv, q(XDR, "cNvPr"), id="1", name="Template photo")
                etree.SubElement(nv, q(XDR, "cNvPicPr"))
                fill = etree.SubElement(pic, q(XDR, "blipFill"))
                etree.SubElement(fill, q(DRAW, "blip"))
                shape = etree.SubElement(pic, q(XDR, "spPr"))
                transform = etree.SubElement(shape, q(DRAW, "xfrm"))
                etree.SubElement(transform, q(DRAW, "off"), x="0", y="0")
                etree.SubElement(transform, q(DRAW, "ext"), cx="100", cy="100")
                package.writestr("xl/worksheets/sheet1.xml", etree.tostring(sheet, xml_declaration=True, encoding="UTF-8"))
                package.writestr("xl/workbook.xml", etree.tostring(workbook, xml_declaration=True, encoding="UTF-8"))
                package.writestr("xl/drawings/drawing1.xml", etree.tostring(drawing, xml_declaration=True, encoding="UTF-8"))
                package.writestr("xl/drawings/_rels/drawing1.xml.rels", b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>')
                package.writestr("xl/sharedStrings.xml", etree.tostring(etree.Element(q(MAIN, "sst"), nsmap={None: MAIN}), xml_declaration=True, encoding="UTF-8"))

            class DatabaseRow:
                def __init__(self, values):
                    self.values = values

                def __getitem__(self, key):
                    return self.values[key]

            repair = DatabaseRow({"completed_date": "2026-12-24", "equipment_model": "Model", "equipment_number": "EQ-1",
                                  "fault": "Fault", "result": "OK", "owner_name": "Tech", "position_number": "P1"})
            result = build_chiller_workbook(repair, {"steps": "", "parts": "", "product_model": "25Kw",
                                                    "warranty": "Pending confirmation"},
                                            {"order_number": "WO-1", "site_address": "Site", "client_name": "Site"},
                                            [], template_path=template, manufacturer_name="CATL")
            with ZipFile(result) as generated:
                sheet = etree.fromstring(generated.read("xl/worksheets/sheet1.xml"))
            cells = {cell.get("r"): cell for cell in sheet.iter(q(MAIN, "c"))}
            self.assertEqual(cells["C5"].findtext(f"{q(MAIN, 'is')}/{q(MAIN, 't')}"),
                             "Sanhe Tongfei Refrigeration Co., Ltd.")
            self.assertEqual(cells["C6"].findtext(f"{q(MAIN, 'is')}/{q(MAIN, 't')}"), "25Kw")
            self.assertEqual(cells["F16"].findtext(f"{q(MAIN, 'is')}/{q(MAIN, 't')}"), "Yes")


if __name__ == "__main__":
    unittest.main()
