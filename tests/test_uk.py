"""The UK-specific pieces: coordinate transforms, TTWA apportionment, yields and growth."""

import unittest

from pipeline.build.cities import apportion
from pipeline.build.yields import economy, growth, jobs_of
from pipeline.core.geo import Albers, LambertAzimuthalEllipsoid, bng_to_lonlat


class GeoTest(unittest.TestCase):
    def test_bng_to_lonlat(self):
        # Hartlepool's ONS label point, in British National Grid metres.
        lon, lat = bng_to_lonlat(447161, 531473)
        self.assertAlmostEqual(lon, -1.27016, places=4)
        self.assertAlmostEqual(lat, 54.67612, places=4)

    def test_bng_origin_region(self):
        # Greenwich (the prime meridian) sits near easting 538,900 northing 177,400.
        lon, lat = bng_to_lonlat(538874, 177344)
        self.assertAlmostEqual(lon, 0.0, delta=0.002)
        self.assertAlmostEqual(lat, 51.4779, delta=0.002)

    def test_laea_london(self):
        # EPSG:3035 coordinates of central London (CORINE's grid).
        x, y = LambertAzimuthalEllipsoid()(-0.1276, 51.5072)
        self.assertAlmostEqual(x, 3620448, delta=50)
        self.assertAlmostEqual(y, 3203879, delta=50)

    def test_albers_round_trip(self):
        proj = Albers()
        for lon, lat in [(-3.0, 54.5), (-8.0, 50.0), (1.7, 60.8)]:
            back = proj.inverse(*proj(lon, lat))
            self.assertAlmostEqual(back[0], lon, places=6)
            self.assertAlmostEqual(back[1], lat, places=6)


class ApportionTest(unittest.TestCase):
    def test_shares_of_each_authority(self):
        split = {"LA1": {"T1": 75, "T2": 25}, "LA2": {"T2": 10}, "LA3": {"T1": 0, "T3": 0}}
        out = apportion(split)
        self.assertEqual(sorted(out), ["T1", "T2"])  # zero-resident rows and all-zero authorities drop out
        self.assertEqual(out["T1"], [("LA1", 0.75)])
        self.assertEqual(sorted(out["T2"]), [("LA1", 0.25), ("LA2", 1.0)])

    def test_every_authority_is_counted_once(self):
        split = {"LA1": {"T1": 3, "T2": 1, "T3": 6}}
        total = sum(share for parts in apportion(split).values() for _, share in parts)
        self.assertAlmostEqual(total, 1.0)


class YieldsTest(unittest.TestCase):
    BRES = {"jobs": {"A": 100, "B": 5, "C": 200, "F": 50, "J": 30, "M": 70, "R": 40, "total": 1000}}

    def test_yields_from_bres_sections(self):
        e = economy(population=5000, bres_rec=self.BRES, unemployment=0.04, gdp=2.5e8, gdp_year=2024)
        y = e["yields"]
        self.assertEqual(y["food"], 100)
        self.assertEqual(y["production"], 255)  # manufacturing + construction + mining
        self.assertEqual(y["science"], 100)  # professional + information
        self.assertEqual(y["culture"], 40)
        self.assertEqual(y["gold"], 2.5e8)
        self.assertEqual(e["employed"], 1000)
        self.assertIsNone(e["median_income"])

    def test_no_bres_means_null_job_yields(self):
        """Northern Ireland: no BRES, so the job yields are unknown (null), never zero."""
        e = economy(population=5000, bres_rec=None, unemployment=None, gdp=1e8, gdp_year=2024)
        self.assertEqual({k: v for k, v in e["yields"].items() if k != "gold"},
                         {"food": None, "production": None, "science": None, "culture": None})
        self.assertTrue(all(v is None for v in jobs_of(None).values()))

    def test_growth(self):
        years = [2021, 2022, 2025]
        self.assertEqual(growth({"2021": 100, "2025": 110}, years), 0.1)
        self.assertIsNone(growth({"2021": 100}, years))
        self.assertIsNone(growth({"2021": 100, "2025": 200}, years))  # beyond ±25%: treated as a boundary artefact
        self.assertIsNone(growth(None, years))


if __name__ == "__main__":
    unittest.main()
