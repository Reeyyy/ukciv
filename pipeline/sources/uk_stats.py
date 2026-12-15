"""UK statistics from ONS (via Nomis and ons.gov.uk): population, jobs by industry, unemployment and GDP.

These replace usaciv's ACS, BEA and Census population estimates. Each source keys its numbers by GSS code (E06000001,
E30000234…), which the builders match to the map's local authorities, regions and travel to work areas.
"""

from __future__ import annotations

import csv
import re

from ..core.source import Source, SourceInfo
from ..core.xlsx import read_rows, sheet_names

NOMIS = "https://www.nomisweb.co.uk/api/v01/dataset"
ONS_FILE = "https://www.ons.gov.uk/file?uri="
NOMIS_PAGE = 25_000  # rows per Nomis response without an API key

# Nomis geography selectors.
GEOGRAPHIES = {
    "uk": "2092957697",  # United Kingdom
    "gb": "2092957698",  # Great Britain
    "countries": "TYPE499",  # England, Wales, Scotland, Northern Ireland (and GB, E&W)
    "regions": "TYPE480",  # the nine English regions, Wales, Scotland (and Northern Ireland where covered)
    "lads": "TYPE424",  # local authority districts and unitary authorities
    "ttwas": "TYPE447",  # travel to work areas (2011)
}

# SIC 2007 sections. Nomis codes 150994945 (A) … 150994965 (U).
SECTIONS = {
    "A": "Agriculture, forestry & fishing",
    "B": "Mining & quarrying",
    "C": "Manufacturing",
    "D": "Electricity, gas & steam",
    "E": "Water supply & waste",
    "F": "Construction",
    "G": "Wholesale & retail; motor trades",
    "H": "Transport & storage",
    "I": "Accommodation & food",
    "J": "Information & communication",
    "K": "Finance & insurance",
    "L": "Real estate",
    "M": "Professional, scientific & technical",
    "N": "Administrative & support",
    "O": "Public administration & defence",
    "P": "Education",
    "Q": "Health & social work",
    "R": "Arts, entertainment & recreation",
    "S": "Other services",
    "T": "Households as employers",
    "U": "Extraterritorial organisations",
}
SECTION_CODE = {s: str(150994945 + k) for k, s in enumerate(SECTIONS)}
BRES_TOTAL = "37748736"


def nomis_url(dataset: str, params: str, offset: int = 0) -> str:
    url = f"{NOMIS}/{dataset}.data.csv?{params}"
    return url + (f"&recordoffset={offset}" if offset else "")


def read_csv(path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def number(v):
    if v in (None, ""):
        return None
    f = float(v)
    return int(f) if f.is_integer() else f


class NomisSource(Source):
    """A Nomis dataset fetched once per geography level as CSV (paged past 25,000 rows)."""

    DATASET = ""
    PARAMS = ""
    LEVELS: list[str] = []
    SELECT = "date_name,geography_code,geography_name,obs_value"

    def _files(self, level: str) -> list[str]:
        return sorted(p.name for p in self.raw_dir.glob(f"{level}*.csv"))

    def fetch(self, force=False):
        for level in self.LEVELS:
            params = f"geography={GEOGRAPHIES[level]}&{self.PARAMS}&select={self.SELECT}"
            offset, page = 0, 0
            while True:
                name = f"{level}.csv" if page == 0 else f"{level}_{page}.csv"
                path = self.download(nomis_url(self.DATASET, params, offset), name, force=force)
                with open(path, encoding="utf-8") as f:
                    rows = sum(1 for _ in f) - 1
                if rows < NOMIS_PAGE:
                    break
                offset += NOMIS_PAGE
                page += 1

    def rows(self, level: str) -> list[dict]:
        out = []
        for name in self._files(level):
            out += read_csv(self.raw_dir / name)
        if not out:
            raise RuntimeError(f"{self.id}: no rows for {level}")
        return out

    def used_files(self) -> list[str]:
        return [n for level in self.LEVELS for n in self._files(level)]


class NomisPopulation(NomisSource):
    info = SourceInfo(
        id="nomis_population",
        title="Mid-year population estimates (local authority based)",
        publisher="Office for National Statistics, National Records of Scotland, NISRA (via Nomis)",
        homepage="https://www.nomisweb.co.uk/sources/pest",
        license="Open Government Licence v3.0",
        description="Usual residents on 30 June of each year, for the UK, its countries and regions and every local "
        "authority. The latest year is the population the map shows; the earlier years give each area's growth.",
        used_for=["Population of the UK, regions and local authorities", "City population (split by TTWA, see "
                  "ons_la_ttwa)", "Population growth"],
    )
    DATASET = "NM_2002_1"
    YEARS = 5  # the latest year and the four before it
    PARAMS = f"date=latestMINUS4-latest&gender=0&c_age=200&measures=20100"
    LEVELS = ["uk", "countries", "regions", "lads"]

    def process(self):
        out, years = {}, set()
        for level in self.LEVELS:
            for r in self.rows(level):
                y = int(r["DATE_NAME"])
                years.add(y)
                out.setdefault(r["GEOGRAPHY_CODE"], {"name": r["GEOGRAPHY_NAME"], "pop": {}})["pop"][str(y)] = number(r["OBS_VALUE"])
        latest = max(years)
        return {"vintage": f"Mid-{latest} population estimates", "_files": self.used_files(),
                "year": latest, "years": sorted(years), "areas": out}


class NomisBres(NomisSource):
    info = SourceInfo(
        id="nomis_bres",
        title="Business Register and Employment Survey (open access)",
        publisher="Office for National Statistics (via Nomis)",
        homepage="https://www.nomisweb.co.uk/sources/bres",
        license="Open Government Licence v3.0",
        description="Employees by SIC 2007 section in September, counted where they work, for Great Britain, its "
        "regions, local authorities and travel to work areas. Open-access figures are rounded (to the nearest 5 for "
        "small counts, coarser for large ones). BRES covers Great Britain only: Northern Ireland's equivalent is "
        "published by NISRA and is not yet on the map.",
        used_for=["Food, Production, Science and Culture yields", "Jobs by industry"],
    )
    DATASET = "NM_189_1"
    PARAMS = ("date=latest&industry=" + ",".join([BRES_TOTAL, *SECTION_CODE.values()])
              + "&employment_status=1&measure=1&measures=20100")
    LEVELS = ["gb", "regions", "lads", "ttwas"]
    SELECT = "date_name,geography_code,geography_name,industry_code,obs_value"

    def process(self):
        out, dates = {}, set()
        for level in self.LEVELS:
            for r in self.rows(level):
                dates.add(r["DATE_NAME"])
                rec = out.setdefault(r["GEOGRAPHY_CODE"], {"name": r["GEOGRAPHY_NAME"], "jobs": {}})
                key = "total" if r["INDUSTRY_CODE"] in ("", "37748736", "Total") else r["INDUSTRY_CODE"]
                rec["jobs"][key] = number(r["OBS_VALUE"])
        for rec in out.values():
            missing = [s for s in SECTIONS if s not in rec["jobs"]]
            if missing and len(missing) < len(SECTIONS):
                raise RuntimeError(f"nomis_bres: {rec['name']} lacks sections {missing}")
        year = max(dates)
        return {"vintage": f"BRES {year} (open access)", "_files": self.used_files(), "year": int(year),
                "sections": SECTIONS, "areas": out}


class NomisAps(NomisSource):
    info = SourceInfo(
        id="nomis_aps",
        title="Annual Population Survey: unemployment rate",
        publisher="Office for National Statistics (via Nomis)",
        homepage="https://www.nomisweb.co.uk/sources/aps",
        license="Open Government Licence v3.0",
        description="Unemployed people aged 16 and over as a share of the economically active, averaged over the "
        "latest four quarters of the survey. Small areas have wide confidence intervals; Nomis leaves out estimates "
        "based on too few responses.",
        used_for=["Unemployment rate (top bar, panels and lens)"],
    )
    DATASET = "NM_17_5"
    PARAMS = "date=latest&variable=83&measures=20599"
    LEVELS = ["uk", "countries", "regions", "lads", "ttwas"]

    def process(self):
        out, dates = {}, set()
        for level in self.LEVELS:
            for r in self.rows(level):
                dates.add(r["DATE_NAME"])
                v = number(r["OBS_VALUE"])
                out[r["GEOGRAPHY_CODE"]] = None if v is None else round(v / 100, 4)
        period = sorted(dates)[-1]
        return {"vintage": f"APS {period}", "_files": self.used_files(), "period": period, "rate": out}


GDP_PATH = ("/economy/grossdomesticproductgdp/datasets/regionalgrossdomesticproductlocalauthorities/1998to2024/"
            "regionalgrossdomesticproductgdplocalauthorities.xlsx")


class OnsGdp(Source):
    info = SourceInfo(
        id="ons_gdp",
        title="Regional gross domestic product: local authorities",
        publisher="Office for National Statistics",
        homepage="https://www.ons.gov.uk/economy/grossdomesticproductgdp/datasets/regionalgrossdomesticproductlocalauthorities",
        license="Open Government Licence v3.0",
        description="Gross domestic product at current market prices, by local authority, counted where the work is "
        "done (balanced GVA plus taxes on products less subsidies). Regions and the UK are the sums of their "
        "local authorities, which add up to ONS's published totals apart from rounding. The latest year is provisional.",
        used_for=["Gold yield (GDP)", "GDP per head lens"],
    )
    FILE = "gdp_local_authorities.xlsx"

    def fetch(self, force=False):
        self.download(ONS_FILE + GDP_PATH, self.FILE, force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / self.FILE
        sheet = next(n for n in sheet_names(path) if n.strip() == "Table 5")
        rows = list(read_rows(path, sheet))
        head = next(i for i, r in enumerate(rows) if len(r) > 1 and r[1] == "LA code")
        years = [c for c in rows[head][3:] if c and re.fullmatch(r"\d{4}", str(c).strip())]
        latest = years[-1]
        col = rows[head].index(latest)
        gdp = {}
        for r in rows[head + 1:]:
            if len(r) < 2 or not r[1] or not re.fullmatch(r"[ENSW]\d{8}", r[1].strip()):
                continue
            gdp[r[1].strip()] = round(float(r[col]) * 1e6)
        print(f"    GDP {latest} for {len(gdp)} local authorities, £{sum(gdp.values()) / 1e12:.2f} trillion in all")
        return {"vintage": f"ONS regional GDP, {latest} (provisional), current prices", "_files": [self.FILE],
                "year": int(latest), "gdp": gdp}


LA_TTWA_PATH = ("/peoplepopulationandcommunity/populationandmigration/populationestimates/adhocs/"
                "13386listingof2021uklocalauthoritiesbycomponent2011traveltoworkareasbasedonmid2019smallareapopulationestimates/"
                "2021la2011ttwalookupv2.xlsx")

# Local authorities abolished in April 2023, and the unitary authorities that took them over whole.
MERGED_2023 = {
    "E06000063": ["Allerdale", "Carlisle", "Copeland"],  # Cumberland
    "E06000064": ["Barrow-in-Furness", "Eden", "South Lakeland"],  # Westmorland and Furness
    "E06000065": ["Craven", "Hambleton", "Harrogate", "Richmondshire", "Ryedale", "Scarborough", "Selby"],  # North Yorkshire
    "E06000066": ["Mendip", "Sedgemoor", "Somerset West and Taunton", "South Somerset"],  # Somerset
}


class OnsLaTtwa(Source):
    info = SourceInfo(
        id="ons_la_ttwa",
        title="2021 UK local authorities by component 2011 travel to work areas (mid-2019 population)",
        publisher="Office for National Statistics (ad hoc release 13386, corrected March 2023)",
        homepage="https://www.ons.gov.uk/peoplepopulationandcommunity/populationandmigration/populationestimates/adhocs/"
        "13386listingof2021uklocalauthoritiesbycomponent2011traveltoworkareasbasedonmid2019smallareapopulationestimates",
        license="Open Government Licence v3.0",
        description="How many residents of each local authority lived in each travel to work area in mid-2019, from "
        "the small-area population estimates of ONS, National Records of Scotland and NISRA. Travel to work areas "
        "do not follow local authority borders, so a city's population and GDP are its local authorities' latest "
        "figures, each weighted by the share of the authority's 2019 residents who lived inside the city's area. "
        "Districts merged in 2023 (Cumbria, North Yorkshire, Somerset) are added together.",
        used_for=["City population", "City GDP (Gold)"],
    )
    FILE = "la2021_ttwa2011.xlsx"

    def fetch(self, force=False):
        self.download(ONS_FILE + LA_TTWA_PATH, self.FILE, force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / self.FILE
        sheet = next(n for n in sheet_names(path) if "TTWA" in n)
        rows = list(read_rows(path, sheet))
        head = next(i for i, r in enumerate(rows) if r and r[0] == "Local Authority Code")
        merged_into = {name: new for new, names in MERGED_2023.items() for name in names}
        split: dict[str, dict[str, int]] = {}
        ttwa_names = {}
        la = name = None
        for r in rows[head + 1:]:
            if r and r[0]:
                la, name = r[0].strip(), r[1].strip()
            if not r or len(r) < 6 or not r[3]:
                continue
            code = merged_into.get(name, la)
            ttwa_names[r[3].strip()] = r[4].strip()
            cell = split.setdefault(code, {})
            cell[r[3].strip()] = cell.get(r[3].strip(), 0) + int(float(r[5]))
        print(f"    {len(split)} local authorities split over {len(ttwa_names)} travel to work areas")
        return {"vintage": "mid-2019 small-area population estimates, 2021 local authorities, 2011 TTWAs",
                "_files": [self.FILE], "split": split, "ttwa_names": ttwa_names}
