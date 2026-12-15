"""Splitting authority figures into travel to work areas, the .ods reader, and power station grouping."""

import tempfile
import unittest
import zipfile
from pathlib import Path

from pipeline.build.resources import farm_name, kind_of, merge_farms
from pipeline.build.ukdata import Split, house_price
from pipeline.core.ods import read_sheets


class SplitTest(unittest.TestCase):
    def setUp(self):
        self.pop = {"A": 1000, "B": 30, "C": 500}.get

    def test_total_needs_every_part(self):
        s = Split([("A", 0.5), ("C", 1.0)])
        self.assertEqual(s.total({"A": 10, "C": 4}.get), 9)
        self.assertIsNone(s.total({"A": 10}.get))

    def test_ratio_of_counts(self):
        s = Split([("A", 0.5), ("C", 1.0)], self.pop)
        unemployed, active = {"A": 40, "C": 30}.get, {"A": 400, "C": 600}.get
        self.assertAlmostEqual(s.ratio(unemployed, active), (20 + 30) / (200 + 600))

    def test_ratio_skips_a_small_missing_part(self):
        # B holds 30 of 1,030 residents (under 5%), so the rate is A's alone.
        s = Split([("A", 1.0), ("B", 1.0)], self.pop)
        self.assertAlmostEqual(s.ratio({"A": 5}.get, {"A": 100}.get), 0.05)

    def test_ratio_refuses_a_large_missing_part(self):
        s = Split([("A", 1.0), ("C", 1.0)], self.pop)
        self.assertIsNone(s.ratio({"A": 5}.get, {"A": 100}.get))
        self.assertIsNone(Split([("A", 1.0), ("B", 1.0)]).ratio({"A": 5}.get, {"A": 100}.get))

    def test_mean_weighted_by_residents(self):
        s = Split([("A", 1.0), ("C", 1.0)], self.pop)
        self.assertAlmostEqual(s.mean({"A": 300, "C": 150}.get, self.pop), (300 * 1000 + 150 * 500) / 1500)

    def test_house_price_alias(self):
        self.assertEqual(house_price({"E08000038": 200}, "E08000016"), 200)
        self.assertIsNone(house_price({}, "E08000016"))


ODS_CONTENT = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"
  xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0">
 <office:body><office:spreadsheet>
  <table:table table:name="Ports">
   <table:table-row><table:table-cell><text:p>Port</text:p></table:table-cell>
    <table:table-cell office:value-type="float" office:value="2025"><text:p>2,025</text:p></table:table-cell></table:table-row>
   <table:table-row table:number-rows-repeated="2"><table:table-cell table:number-columns-repeated="2"><text:p>x</text:p></table:table-cell></table:table-row>
   <table:table-row><table:table-cell/><table:table-cell><text:p>z</text:p></table:table-cell>
    <table:table-cell table:number-columns-repeated="1000"/></table:table-row>
   <table:table-row table:number-rows-repeated="1000"><table:table-cell table:number-columns-repeated="50"/></table:table-row>
  </table:table>
 </office:spreadsheet></office:body>
</office:document-content>"""


class OdsTest(unittest.TestCase):
    def test_values_repeats_and_trailing_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.ods"
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("content.xml", ODS_CONTENT)
            sheets = read_sheets(path)
        self.assertEqual(sheets["Ports"], [["Port", "2025"], ["x", "x"], ["x", "x"], ["", "z"]])


def station(name, technology="Wind", type="Offshore", mw=100.0, year=2015):
    return {"name": name, "technology": technology, "type": type, "mw": mw, "year": year, "fuel": "Wind",
            "company": "", "lon": 0.0, "lat": 54.0}


class PowerStationTest(unittest.TestCase):
    def test_farm_name(self):
        self.assertEqual(farm_name("Walney 03"), "Walney")
        self.assertEqual(farm_name("Dudgeon BMU 4"), "Dudgeon")
        self.assertEqual(farm_name("Moray Offshore Windfarm East Limited"), "Moray Offshore Windfarm East")
        self.assertEqual(farm_name("East Anglia One"), "East Anglia One")

    def test_merge_farms_sums_units_only_offshore(self):
        out = merge_farms([station("Walney 01", mw=184, year=2011), station("Walney 03", mw=330, year=2018),
                           station("Heysham 1", "Nuclear", "AGR", 1060), station("Heysham 2", "Nuclear", "AGR", 1240)])
        by = {s["name"]: s for s in out}
        self.assertEqual(sorted(by), ["Heysham 1", "Heysham 2", "Walney"])
        self.assertEqual(by["Walney"]["mw"], 514)
        self.assertEqual(by["Walney"]["year"], 2011)

    def test_kind_of(self):
        self.assertEqual(kind_of(station("x")), "offshore_wind")
        self.assertEqual(kind_of(station("x", type="Onshore")), "wind")
        self.assertEqual(kind_of(station("x", "Fossil Fuel", "CCGT")), "gas_plant")
        self.assertEqual(kind_of(station("x", "Pumped Hydro", "Pumped hydro")), "pumped_storage")
        self.assertIsNone(kind_of(station("x", "Tidal", "Tidal")))


if __name__ == "__main__":
    unittest.main()
