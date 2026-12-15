"""UK statistics from ONS (via Nomis and ons.gov.uk), NISRA and HM Land Registry: population, jobs by industry,
unemployment, GDP, household income and house prices.

These replace usaciv's ACS, BEA and Census population estimates. Each source keys its numbers by GSS code (E06000001,
E30000234…), which the builders match to the map's local authorities, regions and travel to work areas.
"""

from __future__ import annotations

import csv
import json
import re
import urllib.request

from ..core.fetch import USER_AGENT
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
        "published by NISRA (source nisra_bres).",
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


class NomisModelUnemployment(NomisSource):
    info = SourceInfo(
        id="nomis_mbu",
        title="Model-based estimates of unemployment (local authorities)",
        publisher="Office for National Statistics (via Nomis)",
        homepage="https://www.nomisweb.co.uk/sources/mbu",
        license="Open Government Licence v3.0",
        description="ONS's estimate of the unemployment rate and count in every local authority in Great Britain, "
        "for the latest four quarters of the Annual Population Survey. It combines the survey with the claimant "
        "count, so unlike the direct survey estimate it exists for every authority, with a narrower margin of "
        "error. Northern Ireland is not covered.",
        used_for=["Unemployment lens and local authority table", "City unemployment (split by TTWA)"],
    )
    DATASET = "NM_127_1"
    PARAMS = "date=latest&item=1,2&measures=20100"
    LEVELS = ["lads"]
    SELECT = "date_name,geography_code,geography_name,item,obs_value"

    def process(self):
        rate, count, dates = {}, {}, set()
        for r in self.rows("lads"):
            dates.add(r["DATE_NAME"])
            v = number(r["OBS_VALUE"])
            if r["ITEM"] == "2":
                rate[r["GEOGRAPHY_CODE"]] = None if v is None else round(v / 100, 4)
            else:
                count[r["GEOGRAPHY_CODE"]] = v
        period = sorted(dates)[-1]
        print(f"    model-based unemployment for {sum(v is not None for v in rate.values())} local authorities")
        return {"vintage": f"Model-based unemployment, {period}", "_files": self.used_files(), "period": period,
                "rate": rate, "count": count}


# Northern Ireland's 11 local government districts (April 2015 onwards), by the names NISRA's tables use.
NI_LGDS = {
    "Antrim and Newtownabbey": "N09000001",
    "Armagh City, Banbridge and Craigavon": "N09000002",
    "Belfast": "N09000003",
    "Causeway Coast and Glens": "N09000004",
    "Derry City and Strabane": "N09000005",
    "Fermanagh and Omagh": "N09000006",
    "Lisburn and Castlereagh": "N09000007",
    "Mid and East Antrim": "N09000008",
    "Mid Ulster": "N09000009",
    "Newry, Mourne and Down": "N09000010",
    "Ards and North Down": "N09000011",
}
NI_CODE = "N92000002"
NISRA_BRES_PAGE = "https://www.nisra.gov.uk/statistics/annual-employee-jobs-surveys/business-register-and-employment-survey"


class NisraBres(Source):
    info = SourceInfo(
        id="nisra_bres",
        title="Business Register and Employment Survey, Northern Ireland",
        publisher="Northern Ireland Statistics and Research Agency (NISRA)",
        homepage=NISRA_BRES_PAGE,
        license="Open Government Licence v3.0",
        description="Employee jobs in September by SIC 2007 section, counted where people work, for Northern "
        "Ireland and its 11 local government districts: the Northern Ireland counterpart of BRES. NISRA does not "
        "publish travel to work areas, so a Northern Ireland city's jobs are its districts' jobs, each weighted by "
        "the share of the district's residents who live in the city's area (an estimate).",
        used_for=["Northern Ireland jobs by industry", "Food, Production, Science and Culture yields in Northern Ireland"],
    )
    FILE = "bres_publication_tables.xlsx"

    def _latest_url(self) -> str:
        """The newest 'BRES publication and tables' workbook linked from NISRA's BRES page."""
        req = urllib.request.Request(NISRA_BRES_PAGE, headers={"User-Agent": USER_AGENT})
        page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        years = sorted({int(y) for y in re.findall(r"/publications/bres-publications?-and-tables-(\d{4})", page)})
        if not years:
            raise RuntimeError("nisra_bres: no BRES publication linked from the NISRA page")
        pub = re.findall(rf'href="(/publications/bres-publications?-and-tables-{years[-1]})"', page)[0]
        req = urllib.request.Request("https://www.nisra.gov.uk" + pub, headers={"User-Agent": USER_AGENT})
        page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        links = [l for l in re.findall(r'href="([^"]+\.xlsx)"', page) if "Tables" in l or "tables" in l]
        if not links:
            raise RuntimeError(f"nisra_bres: no tables workbook on {pub}")
        url = links[0]
        return url if url.startswith("http") else "https://www.nisra.gov.uk" + url

    def fetch(self, force=False):
        if self.offline and (self.raw_dir / self.FILE).exists():
            return
        self.download(self._latest_url(), self.FILE, force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / self.FILE
        title = list(read_rows(path, "Table 3.2"))[0][0]
        year = int(re.search(r"(\d{4})\s*$", title.strip()).group(1))
        areas = {code: {"name": name, "jobs": {}} for name, code in NI_LGDS.items()}
        for r in read_rows(path, "Table 3.2"):
            if len(r) >= 9 and r[0] in NI_LGDS and r[1] in SECTIONS:
                areas[NI_LGDS[r[0]]]["jobs"][r[1]] = number(r[8])
        for r in read_rows(path, "Table 1.1"):
            if len(r) >= 8 and r[0] in NI_LGDS:
                areas[NI_LGDS[r[0]]]["jobs"]["total"] = number(r[7])
        for code, rec in areas.items():
            missing = [s for s in SECTIONS if s not in rec["jobs"] and s not in "TU"]
            if missing or rec["jobs"].get("total") is None:
                raise RuntimeError(f"nisra_bres: {rec['name']} lacks sections {missing} or a total")
            for s in "TU":
                rec["jobs"].setdefault(s, 0)  # NISRA has no households-as-employers or extraterritorial rows
        ni = {"name": "Northern Ireland", "jobs": {}}
        for k in [*SECTIONS, "total"]:
            vals = [rec["jobs"][k] for rec in areas.values()]
            ni["jobs"][k] = None if any(v is None for v in vals) else sum(vals)
        areas[NI_CODE] = ni
        print(f"    NI BRES {year}: {ni['jobs']['total']:,} employee jobs in {len(NI_LGDS)} districts")
        return {"vintage": f"NI BRES {year}", "_files": [self.FILE], "year": year, "areas": areas}


GDHI_PATH = ("/economy/regionalaccounts/grossdisposablehouseholdincome/datasets/"
             "regionalgrossdisposablehouseholdincomelocalauthorities")
GDHI_PAGE = "https://www.ons.gov.uk" + GDHI_PATH


class OnsGdhi(Source):
    info = SourceInfo(
        id="ons_gdhi",
        title="Regional gross disposable household income: local authorities",
        publisher="Office for National Statistics",
        homepage=GDHI_PAGE,
        license="Open Government Licence v3.0",
        description="Gross disposable household income (GDHI): what households have left to spend or save after "
        "taxes and benefits, at current prices, by local authority and per resident. It is counted where people "
        "live, the counterpart of GDP counted where they work. A city's figure is its local authorities' GDHI and "
        "population, each weighted by the share of the authority's residents who live inside the city's area.",
        used_for=["Household income lens", "Income per person in the panels"],
    )
    FILE = "gdhi_local_authorities.xlsx"

    def _latest_url(self) -> str:
        req = urllib.request.Request(GDHI_PAGE, headers={"User-Agent": USER_AGENT})
        page = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
        links = re.findall(r'href="(/file\?uri=[^"]+\.xlsx)"', page)
        if not links:
            raise RuntimeError("ons_gdhi: no workbook linked from the dataset page")
        return "https://www.ons.gov.uk" + links[0]

    def fetch(self, force=False):
        if self.offline and (self.raw_dir / self.FILE).exists():
            return
        self.download(self._latest_url(), self.FILE, force=force, expect_binary=True)

    def process(self):
        path = self.raw_dir / self.FILE

        def table(name):
            rows = list(read_rows(path, name))
            head = next(i for i, r in enumerate(rows) if len(r) > 2 and r[1] == "LAD code")
            year = [c for c in rows[head] if c and re.fullmatch(r"\d{4}", str(c).strip())][-1]
            col = rows[head].index(year)
            out = {}
            for r in rows[head + 1:]:
                if len(r) > col and r[1] and re.fullmatch(r"[ENSW]\d{8}", str(r[1]).strip()) and r[col] not in (None, ""):
                    out[r[1].strip()] = float(r[col])
            return int(year), out

        year, total = table("Table 1")
        year2, people = table("Table 2")
        if year2 != year:
            raise RuntimeError(f"ons_gdhi: GDHI year {year} and population year {year2} differ")
        total = {k: round(v * 1e6) for k, v in total.items()}
        people = {k: round(v) for k, v in people.items()}
        per_head = {k: round(total[k] / people[k]) for k in total if people.get(k)}
        print(f"    GDHI {year} for {len(per_head)} local authorities")
        return {"vintage": f"ONS regional GDHI, {year}", "_files": [self.FILE], "year": year, "total": total,
                "population": people, "per_head": per_head}


HPI_DIR = "https://publicdata.landregistry.gov.uk/market-trend-data/house-price-index-data"
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
          "november", "december"]


class UkHpi(Source):
    info = SourceInfo(
        id="uk_hpi",
        title="UK House Price Index: average prices",
        publisher="HM Land Registry, Registers of Scotland, Land & Property Services Northern Ireland and ONS",
        homepage="https://www.gov.uk/government/collections/uk-house-price-index-reports",
        license="Open Government Licence v3.0",
        description="Average price of a home in the latest month, by local authority, region and country: a mix-"
        "adjusted average of completed sales, not an asking price. A city's price is its local authorities' "
        "prices averaged by the number of the city's residents in each.",
        used_for=["House prices lens", "House prices in the panels"],
    )

    def _latest(self) -> str:
        """YYYY-MM of the newest monthly release (searched on GOV.UK)."""
        url = ("https://www.gov.uk/api/search.json?q=UK+House+Price+Index+data+downloads&count=20"
               "&fields=link,public_timestamp")
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        results = json.load(urllib.request.urlopen(req, timeout=60))["results"]
        months = []
        for r in results:
            m = re.search(r"uk-house-price-index-data-downloads-([a-z]+)-(\d{4})$", r["link"])
            if m and m.group(1) in MONTHS:
                months.append(f"{m.group(2)}-{MONTHS.index(m.group(1)) + 1:02d}")
        if not months:
            raise RuntimeError("uk_hpi: no data-downloads release found on GOV.UK")
        return max(months)

    def _cached(self) -> list[str]:
        return sorted(p.name for p in self.raw_dir.glob("Average-prices-*.csv"))

    def fetch(self, force=False):
        if self.offline:
            if not self._cached():
                raise RuntimeError("uk_hpi: nothing cached")
            return
        month = self._latest()
        name = f"Average-prices-{month}.csv"
        self.download(f"{HPI_DIR}/{name}", name, force=force)

    def process(self):
        name = self._cached()[-1]
        rows = read_csv(self.raw_dir / name)
        month = max(r["Date"] for r in rows)[:7]
        price = {r["Area_Code"]: round(float(r["Average_Price"])) for r in rows
                 if r["Date"].startswith(month) and r["Average_Price"]}
        print(f"    house prices for {len(price)} areas, {month}")
        return {"vintage": f"UK HPI, {month}", "_files": [name], "month": month, "price": price}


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
