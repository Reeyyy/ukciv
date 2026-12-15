"""Ports and airports: DfT port freight statistics and CAA airport passenger statistics, with positions.

Neither table carries coordinates. Airports are placed with OurAirports (public domain) by ICAO code, through the
table below that names each CAA reporting airport's code. Ports are DfT's statistical "major ports", most of which
group several harbours and wharves (London is the whole tidal Thames); UN/LOCODE has no coordinates for many of
them, so each is pinned by hand to its main cargo harbour below (good to a few km, well inside one 6 km hex).
"""

from __future__ import annotations

import csv
import re
import urllib.request

from ..core.fetch import USER_AGENT
from ..core.ods import read_sheets
from ..core.source import Source, SourceInfo

PORT_DATASET = "https://www.gov.uk/api/content/government/statistical-data-sets/port-and-domestic-waterborne-freight-statistics-port"

# DfT major port → (lat, lon) of its main cargo harbour, and whether it is a river or estuary port inland of the coast.
PORT_AT = {
    "Aberdeen": (57.144, -2.080, False),
    "Belfast": (54.620, -5.900, False),
    "Boston": (52.970, -0.020, True),
    "Bristol": (51.500, -2.710, False),  # Avonmouth and Royal Portbury
    "Cairnryan": (54.970, -5.020, False),
    "Cardiff": (51.460, -3.165, False),
    "Clyde": (55.950, -4.720, False),  # Greenock, Hunterston, King George V Dock
    "Cromarty Firth": (57.688, -4.170, False),  # Invergordon
    "Dover": (51.122, 1.330, False),
    "Dundee": (56.462, -2.950, False),
    "Felixstowe": (51.955, 1.320, False),
    "Fishguard": (52.012, -4.990, False),
    "Fleetwood": (53.925, -3.005, False),
    "Forth": (56.020, -3.690, False),  # Grangemouth, Leith, Rosyth, Hound Point
    "Fowey": (50.335, -4.635, False),
    "Glensanda": (56.565, -5.540, False),
    "Goole": (53.700, -0.870, True),
    "Great Yarmouth": (52.590, 1.735, False),
    "Grimsby & Immingham": (53.630, -0.190, False),
    "Harwich": (51.945, 1.255, False),
    "Heysham": (54.035, -2.915, False),
    "Holyhead": (53.310, -4.630, False),
    "Hull": (53.740, -0.300, False),
    "Ipswich": (52.045, 1.150, True),
    "Kilroot Power Station Jetty": (54.720, -5.770, False),
    "Larne": (54.850, -5.800, False),
    "Liverpool": (53.450, -3.020, False),  # Seaforth and the Mersey docks
    "Loch Ryan": (54.980, -5.030, False),
    "London": (51.460, 0.360, False),  # Tilbury; the statistical port is the tidal Thames, London Gateway included
    "Londonderry": (55.040, -7.260, True),  # Lisahally
    "Manchester": (53.290, -2.890, True),  # the Manchester Ship Canal (Ellesmere Port to Salford)
    "Medway": (51.440, 0.745, False),  # Sheerness and Thamesport
    "Milford Haven": (51.705, -5.050, False),
    "Newhaven": (50.790, 0.055, False),
    "Newport": (51.550, -2.985, False),
    "Orkney": (58.985, -2.960, False),  # Kirkwall; Flotta's oil terminal is in the same statistical port
    "Peterhead": (57.497, -1.780, False),
    "Plymouth": (50.365, -4.150, False),
    "Poole": (50.710, -1.990, False),
    "Port Talbot": (51.575, -3.810, False),
    "Portsmouth": (50.810, -1.090, False),
    "Ramsgate": (51.325, 1.420, False),
    "River Trent": (53.580, -0.700, True),
    "Rivers Hull and Humber": (53.710, -0.480, True),
    "Shoreham": (50.830, -0.240, False),
    "Southampton": (50.900, -1.430, False),
    "Stranraer": (54.906, -5.025, False),
    "Sullom Voe": (60.460, -1.280, False),
    "Sunderland": (54.910, -1.360, False),
    "Swansea": (51.615, -3.930, False),
    "Tees & Hartlepool": (54.600, -1.160, False),  # Teesport
    "Tyne": (55.000, -1.430, False),
    "Warrenpoint": (54.100, -6.255, False),
}


class DftPorts(Source):
    info = SourceInfo(
        id="dft_ports",
        title="Port freight statistics: all freight tonnage by port (PORT0101)",
        publisher="Department for Transport",
        homepage="https://www.gov.uk/government/statistical-data-sets/port-and-domestic-waterborne-freight-statistics-port",
        license="Open Government Licence v3.0",
        description="Freight handled at each of the UK's major ports (over 1 million tonnes a year), inwards and "
        "outwards, in thousand tonnes. A statistical port often groups several harbours (London is the whole tidal "
        "Thames, Forth covers Grangemouth, Leith and Rosyth); each is drawn at its main cargo harbour, placed by hand.",
        used_for=["Ports on the map"],
    )
    FILE = "port0101.ods"

    def _url(self) -> str:
        import json

        req = urllib.request.Request(PORT_DATASET, headers={"User-Agent": USER_AGENT})
        doc = json.load(urllib.request.urlopen(req, timeout=60))
        for a in doc["details"]["attachments"]:
            if re.search(r"/port0101\.ods$", a.get("url", "")):
                return a["url"]
        raise RuntimeError("dft_ports: PORT0101 not found in the dataset's attachments")

    def fetch(self, force=False):
        if self.offline and (self.raw_dir / self.FILE).exists():
            return
        self.download(self._url(), self.FILE, force=force, expect_binary=True)

    def process(self):
        sheets = read_sheets(self.raw_dir / self.FILE)
        both = next(rows for name, rows in sheets.items() if name.lower().startswith("port0101_(both"))
        head = next(i for i, r in enumerate(both) if r and r[0] == "Ports")
        year_cols = [(j, int(m.group(0))) for j, c in enumerate(both[head]) if (m := re.match(r"\d{4}", c or ""))]
        col, year = year_cols[-1]
        locode = {r[4]: r[2] for r in sheets.get("Working", []) if len(r) > 4 and r[2].startswith("GB")}
        ports = []
        for r in both[head + 1:]:
            if len(r) <= col or r[2] != "Major Port":
                continue
            name = re.sub(r"\s*\[.*?\]", "", r[0]).strip()
            if name.startswith("Total"):
                continue
            try:
                kt = float(r[col])
            except ValueError:
                continue  # "z": closed or not reported that year
            if name not in PORT_AT:
                raise RuntimeError(f"dft_ports: no position for major port {name!r}: add it to PORT_AT")
            lat, lon, river = PORT_AT[name]
            ports.append({"id": locode.get(name) or re.sub(r"\W+", "-", name.lower()), "name": name, "group": r[1],
                          "tonnes": round(kt * 1000), "lat": lat, "lon": lon, "river": river})
        ports.sort(key=lambda p: -p["tonnes"])
        for k, p in enumerate(ports, 1):
            p["rank"] = k
        print(f"    {len(ports)} major ports, {sum(p['tonnes'] for p in ports) / 1e6:.0f} million tonnes in {year}")
        return {"vintage": f"DfT port freight statistics, {year}", "_files": [self.FILE], "year": year, "ports": ports}


CAA_ROOT = "https://www.caa.co.uk/data-and-analysis/uk-aviation-market/airports/uk-airport-data"
OURAIRPORTS = "https://davidmegginson.github.io/ourairports-data/airports.csv"
MIN_PASSENGERS = 10_000

# CAA reporting airport (as its tables name it) → ICAO code.
AIRPORT_ICAO = {
    "HEATHROW": "EGLL", "GATWICK": "EGKK", "MANCHESTER": "EGCC", "STANSTED": "EGSS", "LUTON": "EGGW",
    "EDINBURGH": "EGPH", "BIRMINGHAM": "EGBB", "BRISTOL": "EGGD", "GLASGOW": "EGPF", "BELFAST INTERNATIONAL": "EGAA",
    "LIVERPOOL (JOHN LENNON)": "EGGP", "NEWCASTLE": "EGNT", "LEEDS BRADFORD": "EGNM",
    "EAST MIDLANDS INTERNATIONAL": "EGNX", "LONDON CITY": "EGLC", "BELFAST CITY (GEORGE BEST)": "EGAC",
    "ABERDEEN": "EGPD", "BOURNEMOUTH": "EGHH", "CARDIFF WALES": "EGFF", "SOUTHAMPTON": "EGHI", "INVERNESS": "EGPE",
    "SOUTHEND": "EGMC", "PRESTWICK": "EGPK", "EXETER": "EGTE", "NORWICH": "EGSH", "NEWQUAY": "EGHQ",
    "SUMBURGH": "EGPB", "TEESSIDE INTERNATIONAL AIRPORT": "EGNV", "CITY OF DERRY (EGLINTON)": "EGAE",
    "HUMBERSIDE": "EGNJ", "KIRKWALL": "EGPA", "STORNOWAY": "EGPO", "ISLES OF SCILLY (ST.MARYS)": "EGHE",
    "LANDS END (ST JUST)": "EGHC", "FARNBOROUGH": "EGLF", "ISLAY": "EGPI", "DUNDEE": "EGPN", "BENBECULA": "EGPL",
    "BLACKPOOL": "EGNH", "BARRA": "EGPR", "TIREE": "EGPU", "BIGGIN HILL": "EGKB", "CAMPBELTOWN": "EGEC",
    "WICK JOHN O GROATS": "EGPC", "LERWICK (TINGWALL)": "EGET", "LYDD": "EGMD", "DONCASTER SHEFFIELD": "EGCN",
    "GLOUCESTERSHIRE": "EGBJ", "OXFORD (KIDLINGTON)": "EGTK", "SCATSTA": "EGPM", "CARLISLE": "EGNC",
    "ALDERNEY": "EGJA", "GUERNSEY": "EGJB", "JERSEY": "EGJJ", "ISLE OF MAN": "EGNS",
}


class CaaAirports(Source):
    info = SourceInfo(
        id="caa_airports",
        title="UK airport data: size of reporting airports (Table 01)",
        publisher="Civil Aviation Authority; positions from OurAirports",
        homepage=CAA_ROOT + "/",
        license="CAA data reused with acknowledgement; OurAirports is public domain",
        description="Terminal passengers in the latest full year at every UK airport that reports to the CAA. "
        f"Airports with at least {MIN_PASSENGERS:,} passengers are drawn, placed at their OurAirports position by "
        "ICAO code. Airports are sized by passengers: major (20 million or more), large (5 to 20 million), medium "
        "(1 to 5 million) and small.",
        used_for=["Airports on the map"],
    )
    TABLE = "table01_size_of_reporting_airports.csv"
    POSITIONS = "ourairports.csv"

    def _table_url(self) -> tuple[str, int]:
        """The newest annual page's 'Table 01 Size of UK Airports' CSV link, and its year."""
        def get(url):
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            return urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")

        root = get(CAA_ROOT + "/")
        years = sorted({int(y) for y in re.findall(r"uk-airport-data-(\d{4})/", root)}, reverse=True)
        for year in years:
            try:
                page = get(f"{CAA_ROOT}/uk-airport-data-{year}/annual-{year}/")
            except Exception:
                continue
            for href, text in re.findall(r'<a[^>]+href="([^"]*Download[^"]*)"[^>]*>(.*?)</a>', page, re.S):
                text = re.sub(r"<[^>]+>|\s+", " ", text)
                if "Table 01" in text and "CSV" in text:
                    return ("https://www.caa.co.uk" + href if href.startswith("/") else href), year
        raise RuntimeError("caa_airports: no annual Table 01 CSV found")

    def fetch(self, force=False):
        if not (self.offline and (self.raw_dir / self.TABLE).exists()):
            url, _ = self._table_url()
            self.download(url, self.TABLE, force=force)
        self.download(OURAIRPORTS, self.POSITIONS, force=force)

    def process(self):
        with open(self.raw_dir / self.TABLE, newline="", encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        with open(self.raw_dir / self.POSITIONS, newline="", encoding="utf-8") as f:
            at = {r["ident"]: r for r in csv.DictReader(f)}
        year = int(rows[0]["report_period"])
        airports = []
        for r in rows:
            name = r["airport_name"].strip()
            pax = int(float(r["this_year_pax"] or 0))
            if pax < MIN_PASSENGERS:
                continue
            icao = AIRPORT_ICAO.get(name)
            if not icao or icao not in at:
                raise RuntimeError(f"caa_airports: no ICAO code / position for {name!r}: add it to AIRPORT_ICAO")
            p = at[icao]
            airports.append({"id": p["iata_code"] or icao, "icao": icao, "name": p["name"], "caa_name": name,
                             "city": p["municipality"] or None, "passengers": pax,
                             "lat": float(p["latitude_deg"]), "lon": float(p["longitude_deg"])})
        airports.sort(key=lambda a: -a["passengers"])
        print(f"    {len(airports)} airports with {MIN_PASSENGERS:,}+ passengers in {year}")
        return {"vintage": f"CAA airport data {year}; OurAirports positions", "_files": [self.TABLE, self.POSITIONS],
                "year": year, "airports": airports}
