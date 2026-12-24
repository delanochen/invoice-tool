import unittest

from lxml import etree

from invoice_tool.service_reports.chiller_workbook import MAIN, arrange_photo_box, q


class ChillerPhotoLayoutTest(unittest.TestCase):
    def make_sheet(self):
        sheet = etree.Element(q(MAIN, "worksheet"))
        data = etree.SubElement(sheet, q(MAIN, "sheetData"))
        row = etree.SubElement(data, q(MAIN, "row"), r="19", ht="400")
        cell = etree.SubElement(row, q(MAIN, "c"), r="A19")
        etree.SubElement(data, q(MAIN, "row"), r="20", ht="100")
        merges = etree.SubElement(sheet, q(MAIN, "mergeCells"))
        etree.SubElement(merges, q(MAIN, "mergeCell"), ref="A19:H20")
        return sheet, cell

    def test_eight_photos_stay_in_box_four_per_row(self):
        sheet, cell = self.make_sheet()
        groups = [{"position_number": "P1", "photos": list(range(4))},
                  {"position_number": "P2", "photos": list(range(4, 8))}]
        placements = arrange_photo_box(sheet, cell, groups)
        self.assertEqual([p["column"] for p in placements], [0, 2, 4, 6] * 2)
        self.assertEqual([p["offset_points"] for p in placements], [0] * 4 + [150] * 4)
        self.assertEqual([p["position"] for p in placements], ["P1"] * 4 + ["P2"] * 4)
        self.assertEqual(sum(float(row.get("ht")) for row in sheet.iter(q(MAIN, "row"))), 300)

    def test_nine_photos_use_short_pointer(self):
        sheet, cell = self.make_sheet()
        self.assertEqual(arrange_photo_box(sheet, cell, [{"photos": list(range(9))}]), [])
        self.assertEqual(cell.findtext(f"{q(MAIN, 'is')}/{q(MAIN, 't')}"), "见下方")
        self.assertEqual(sum(float(row.get("ht")) for row in sheet.iter(q(MAIN, "row"))), 24)
