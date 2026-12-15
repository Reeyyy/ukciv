"""ONS Open Geography: local authority districts, their ITL regions, and travel to work areas.

The UK's statistical geography plays the parts the Census Bureau's does in usaciv:

* local authority districts (LADs, December 2024) are the "counties": every lens and table is per LAD;
* ITL1 regions (International Territorial Level 1, 2025: the nine English regions, Wales, Scotland and Northern
  Ireland) are the "states", each the union of its LADs (ONS's LAD → ITL lookup);
* travel to work areas (TTWAs, 2011) are the "cities": ONS's self-contained labour markets, the nearest UK twin of a
  US metropolitan or micropolitan area.
"""

from __future__ import annotations

import json

from ..core.geo import bng_to_lonlat, geojson_rings
from ..core.source import Source, SourceInfo

ARC = "https://services1.arcgis.com/ESMARspQHYMw9BZ9/arcgis/rest/services"
SERVICES = {
    "lad": ("Local_Authority_Districts_December_2024_Boundaries_UK_BUC", "LAD24CD,LAD24NM,LAT,LONG", True),
    "lookup": ("ITL125_ITL225_ITL325_LAU125_LAD24_UK_LU", "ITL125CD,ITL125NM,ITL225CD,ITL225NM,LAD24CD,LAD24NM", False),
    "ttwa": ("TTWA_2011_UK_BSC", "TTWA11CD,TTWA11NM,LABX,LABY", True),
}

# ITL1 code → (short label, map name). The short label plays the part of a state's postal code.
REGIONS = {
    "TLC": ("NE", "North East"),
    "TLD": ("NW", "North West"),
    "TLE": ("YH", "Yorkshire and the Humber"),
    "TLF": ("EM", "East Midlands"),
    "TLG": ("WM", "West Midlands"),
    "TLH": ("EE", "East of England"),
    "TLI": ("LDN", "London"),
    "TLJ": ("SE", "South East"),
    "TLK": ("SW", "South West"),
    "TLL": ("WLS", "Wales"),
    "TLM": ("SCT", "Scotland"),
    "TLN": ("NI", "Northern Ireland"),
}
# GSS region/nation code → ITL1 code (Nomis and most ONS tables key regions by GSS code).
GSS_REGION = {
    "E12000001": "TLC", "E12000002": "TLD", "E12000003": "TLE", "E12000004": "TLF", "E12000005": "TLG",
    "E12000006": "TLH", "E12000007": "TLI", "E12000008": "TLJ", "E12000009": "TLK", "W92000004": "TLL",
    "S92000003": "TLM", "N92000002": "TLN",
}


def _query_url(service: str, fields: str, geometry: bool) -> str:
    q = f"where=1%3D1&outFields={fields}&returnGeometry={'true' if geometry else 'false'}&f=geojson"
    if geometry:
        q += "&outSR=4326"
    return f"{ARC}/{service}/FeatureServer/0/query?{q}"


class OnsGeography(Source):
    info = SourceInfo(
        id="ons_geography",
        title="ONS Open Geography: local authorities, ITL regions, travel to work areas",
        publisher="Office for National Statistics",
        homepage="https://geoportal.statistics.gov.uk/",
        license="Open Government Licence v3.0. Contains OS data © Crown copyright and database right 2024",
        description="Ultra-generalised (500 m) clipped outlines of the 361 local authority districts (December 2024), "
        "the lookup from districts to their ITL 2025 regions, and the super-generalised outlines of the 228 travel to "
        "work areas (2011). Each hex belongs to the district under most of its sample points; its region is that "
        "district's. TTWA outlines decide which hexes make up a city.",
        used_for=["Map: land vs. water", "Region borders", "Local authority lookup for lenses", "City footprints"],
    )

    def fetch(self, force=False):
        for key, (service, fields, geometry) in SERVICES.items():
            self.download(_query_url(service, fields, geometry), f"{key}.geojson", force=force)

    def _features(self, key):
        with open(self.raw_dir / f"{key}.geojson", encoding="utf-8") as f:
            feats = json.load(f)["features"]
        limit = 1000 if key != "lad" else 2000
        if len(feats) >= limit:
            raise RuntimeError(f"ons_geography {key}: {len(feats)} features hit the service's page size")
        return feats

    def process(self):
        region_of = {}
        for f in self._features("lookup"):
            p = f["properties"]
            region_of[p["LAD24CD"]] = p["ITL125CD"]
        lads = []
        for f in self._features("lad"):
            p = f["properties"]
            code = p["LAD24CD"]
            if code not in region_of:
                raise RuntimeError(f"LAD {code} has no ITL region in the lookup")
            lads.append({"code": code, "name": p["LAD24NM"].strip(), "region": region_of[code],
                         "lon": p["LONG"], "lat": p["LAT"], "rings": geojson_rings(f["geometry"])})
        ttwas = []
        for f in self._features("ttwa"):
            p = f["properties"]
            lon, lat = bng_to_lonlat(p["LABX"], p["LABY"])
            ttwas.append({"code": p["TTWA11CD"], "name": p["TTWA11NM"].strip(), "lon": round(lon, 5),
                          "lat": round(lat, 5), "rings": geojson_rings(f["geometry"])})
        used = set(region_of.values())
        if used != set(REGIONS):
            raise RuntimeError(f"ITL1 regions changed: {sorted(used ^ set(REGIONS))}")
        regions = [{"code": c, "abbr": a, "name": n} for c, (a, n) in REGIONS.items()]
        print(f"    {len(lads)} local authorities in {len(regions)} regions; {len(ttwas)} travel to work areas")
        return {
            "vintage": "LAD December 2024, ITL 2025, TTWA 2011",
            "_files": [f"{k}.geojson" for k in SERVICES],
            "regions": regions,
            "lads": lads,
            "ttwas": ttwas,
        }
