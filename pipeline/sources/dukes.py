"""Power stations: DESNZ's Digest of UK Energy Statistics (DUKES) table 5.11, every major power producer's station."""

from __future__ import annotations

import json
import re
import urllib.request

from ..core.fetch import USER_AGENT
from ..core.geo import bng_to_lonlat
from ..core.source import Source, SourceInfo
from ..core.xlsx import read_rows, sheet_names

DUKES_ELECTRICITY = ("https://www.gov.uk/api/content/government/statistics/"
                     "electricity-chapter-5-digest-of-united-kingdom-energy-statistics-dukes")


class DukesPowerStations(Source):
    info = SourceInfo(
        id="dukes_power",
        title="Power stations in the United Kingdom (DUKES 5.11)",
        publisher="Department for Energy Security and Net Zero",
        homepage="https://www.gov.uk/government/statistics/electricity-chapter-5-digest-of-united-kingdom-energy-statistics-dukes",
        license="Open Government Licence v3.0",
        description="Every operational station of the major power producers at the end of May, with its technology, "
        "fuel, installed capacity (MW) and position. Stations of small and private generators (most rooftop solar, "
        "factory plants) are not in the table. Offshore wind farms are listed at the position DESNZ gives, usually "
        "their onshore connection.",
        used_for=["Power stations (resources) on the map"],
    )
    FILE = "dukes_5_11.xlsx"

    def _url(self) -> str:
        req = urllib.request.Request(DUKES_ELECTRICITY, headers={"User-Agent": USER_AGENT})
        doc = json.load(urllib.request.urlopen(req, timeout=60))
        for a in doc["details"]["attachments"]:
            if "5.11" in a.get("title", "") and a.get("url", "").endswith(".xlsx"):
                return a["url"]
        raise RuntimeError("dukes_power: DUKES 5.11 not found in the electricity chapter's attachments")

    def fetch(self, force=False):
        if self.offline and (self.raw_dir / self.FILE).exists():
            return
        self.download(self._url(), self.FILE, force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / self.FILE
        sheet = next(n for n in sheet_names(path) if "Full list" in n)
        rows = list(read_rows(path, sheet))
        title = rows[0][0] or ""
        m = re.search(r"end of (\w+ \d{4})", title)
        as_of = m.group(1) if m else ""
        head = next(i for i, r in enumerate(rows) if r and r[0] and str(r[0]).startswith("Company Name"))
        col = {re.sub(r"\s*\[.*?\]", "", str(c)).strip(): j for j, c in enumerate(rows[head]) if c}
        stations = []
        for r in rows[head + 1:]:
            if len(r) <= col["Y-Coordinate"] or not r[col["Site Name"]]:
                continue
            try:
                mw = float(r[col["InstalledCapacity (MW)"]])
                x, y = float(r[col["X-Coordinate"]]), float(r[col["Y-Coordinate"]])
            except (TypeError, ValueError):
                continue
            lon, lat = bng_to_lonlat(x, y)
            year = r[col["Year Commissioned"]]
            stations.append({
                "id": r[col["DESNZ site code"]], "name": str(r[col["Site Name"]]).strip(),
                "company": str(r[col["Company Name"]] or "").strip(), "technology": r[col["Technology"]],
                "type": r[col["Type"]], "fuel": r[col["Primary Fuel"]], "mw": round(mw, 1),
                "region": str(r[col["Region"]] or "").strip(), "country": r[col["Country"]],
                "year": int(float(year)) if year and re.match(r"^\d{4}", str(year)) else None,
                "lon": round(lon, 5), "lat": round(lat, 5),
            })
        print(f"    {len(stations)} stations, {sum(s['mw'] for s in stations) / 1000:.1f} GW ({as_of})")
        return {"vintage": f"DUKES 5.11, stations operational at the end of {as_of}".strip(), "_files": [self.FILE],
                "as_of": as_of, "stations": stations}
