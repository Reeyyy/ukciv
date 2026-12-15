"""Lenses = per-hex map overlays built from local authority data (and land cover).

Each UK hex is sampled at 7 points (see world.py). A local authority's population is spread over the hexes in
proportion to how many of all its sample points fall in each hex, so everyone is counted exactly once. Small
authorities that no sample point hits (the City of London, the Isles of Scilly) are added in full to the hex holding
their centre, or to the nearest UK land hex if that centre lies on water. Density = people ÷ the hex's land area;
every other lens is the mean of the authorities in the hex, weighted by those people.
"""

from __future__ import annotations

import math
from collections import Counter

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import nearest_land
from .ukdata import house_price, job_areas
from .yields import growth

REQUIRES = ["_world", "ons_geography", "ons_gdp", "nomis_population", "nomis_bres", "nisra_bres", "nomis_mbu",
            "ons_gdhi", "uk_hpi"]
PRODUCES = ["lenses.json"]

GROUPS = [
    {"id": "people", "name": "People"},
    {"id": "prosperity", "name": "Prosperity"},
    {"id": "knowledge", "name": "Knowledge"},
    {"id": "land", "name": "Land"},
]


def nice(v: float, up: bool) -> float:
    """v rounded outward (up or down) to 2 significant digits."""
    if v == 0:
        return 0
    mag = 10 ** (math.floor(math.log10(abs(v))) - 1)
    return round((math.ceil if up else math.floor)(v / mag) * mag, 10)


def percentile_domain(values: list, log: bool) -> list[float] | None:
    """[2nd, 98th] percentile of the non-null hex values, rounded outward; positive values only on a log scale."""
    vals = sorted(v for v in values if v is not None and (v > 0 or not log))
    if not vals:
        return None
    lo, hi = vals[int(0.02 * (len(vals) - 1))], vals[int(0.98 * (len(vals) - 1))]
    lo, hi = nice(lo, False), nice(hi, True)
    return [lo, hi] if hi > lo else [lo, nice(vals[-1], True)]


DOMAIN_NOTE = " Colours span the 2nd–98th percentile of hexes; values beyond are drawn at the end colours."
JOBS_SOURCE = "BRES: ONS for Great Britain, NISRA for Northern Ireland"


def ring_area_km2(rings: list, proj: MapProjection) -> float:
    """Area of a polygon given as lon/lat rings (holes wound the other way), in the equal-area map projection."""
    total = 0.0
    for ring in rings:
        pts = [proj(lon, lat) for lon, lat in ring]
        total += sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1])) / 2
    return abs(total)


def share(jobs: dict | None, sections: list[str]) -> float | None:
    if not jobs or not jobs.get("total") or any(jobs.get(s) is None for s in sections):
        return None
    return sum(jobs[s] for s in sections) / jobs["total"]


# Local authority lenses: id → (metric key in lad_metrics, lens metadata).
LAD_LENSES = {
    "gdp_per_head": {
        "group": "prosperity", "name": "GDP per head", "icon": "y-gold", "emoji": "💷",
        "unit": "GDP per resident, £", "format": "gbp", "scale": "log", "higher_is": "good",
        "ramp": ["#3a1c0b", "#7a4413", "#b8781f", "#e3b23c", "#f6e27f", "#fffbe0"],
        "source": "ons_gdp",
        "description": "Gross domestic product of the local authorities in each hex divided by their residents "
        "(ONS regional GDP; mid-year population estimates), weighted by population. GDP is counted where people "
        "work, so commuter belts look poorer and city centres (the City of London above all) richer than their "
        "residents are: see Household income for what residents have.",
    },
    "income": {
        "group": "prosperity", "name": "Household income", "icon": "l-income", "emoji": "👛",
        "unit": "disposable income per resident, £", "format": "gbp", "scale": "log", "higher_is": "good",
        "ramp": ["#0d1b2a", "#1b3a5c", "#2f6690", "#5fa3c7", "#a8d5e2", "#f1faee"],
        "source": "ons_gdhi",
        "description": "Gross disposable household income per resident: what households have to spend or save after "
        "taxes and benefits, counted where they live (ONS regional GDHI), weighted by population.",
    },
    "house_price": {
        "group": "prosperity", "name": "House prices", "icon": "l-home", "emoji": "🏠",
        "unit": "average price, £", "format": "gbp", "scale": "log", "higher_is": "neutral",
        "ramp": ["#1a1423", "#3d2645", "#832161", "#da4167", "#f0a868", "#fbe7c6"],
        "source": "uk_hpi",
        "description": "Average price of a home sold in the local authority in the latest month of the UK House "
        "Price Index (mix-adjusted), weighted by population.",
        "note": "The Isles of Scilly are blank: the index does not cover them.",
    },
    "unemployment": {
        "group": "prosperity", "name": "Unemployment", "icon": "unemployment", "emoji": "📉",
        "unit": "share of the economically active", "format": "pct", "scale": "linear", "higher_is": "bad",
        "ramp": ["#03051a", "#4c1d4b", "#a11a5b", "#e83f3f", "#f69c73", "#faebdd"],
        "source": "nomis_mbu",
        "description": "Unemployment rate of people aged 16 and over: ONS's model-based estimate for each local "
        "authority (the Annual Population Survey's latest four quarters, combined with the claimant count), "
        "weighted by population.",
        "note": "Northern Ireland, the City of London and the Isles of Scilly are blank: ONS models Great Britain only, "
        "and not its two smallest authorities.",
    },
    "growth": {
        "group": "people", "name": "Growth", "icon": "pop", "emoji": "📈",
        "unit": "population change", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": ["#2b0f3a", "#5b3a8a", "#9a8fc0", "#e6e1d6", "#7fbf8f", "#1f7a4f"],
        "source": "nomis_population",
        "description": "Change in the resident population between the first and last of the five latest mid-year "
        "estimates, weighted by population.",
    },
    "jobs_ratio": {
        "group": "prosperity", "name": "Jobs", "icon": "d-commercial-hub", "emoji": "🏢",
        "unit": "employee jobs per resident", "format": "float", "scale": "log", "higher_is": "neutral",
        "ramp": ["#0b2a2e", "#165a5c", "#2f8f83", "#7cc29a", "#d4ecb0", "#ffffe0"],
        "source": "nomis_bres",
        "description": f"Employee jobs located in the local authority ({JOBS_SOURCE}) per resident (mid-year "
        "estimate), weighted by population: above 1 where people commute in.",
    },
    "science_share": {
        "group": "knowledge", "name": "Science jobs", "icon": "y-science", "emoji": "🔬",
        "unit": "share of employee jobs", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": ["#08203e", "#0f4c81", "#2a7fc1", "#5fa8e0", "#a6d1f2", "#eaf5ff"],
        "source": "nomis_bres",
        "description": "Share of employee jobs in professional, scientific & technical services and information & "
        f"communication (SIC M and J: the Science yield; {JOBS_SOURCE}), weighted by population.",
    },
    "manufacturing_share": {
        "group": "prosperity", "name": "Manufacturing", "icon": "i-manufacturing", "emoji": "🏭",
        "unit": "share of employee jobs", "format": "pct", "scale": "linear", "higher_is": "neutral",
        "ramp": ["#1a0a2e", "#3f1d6b", "#6a3fa0", "#9a72c9", "#c9a9e6", "#f3e8ff"],
        "source": "nomis_bres",
        "description": f"Share of employee jobs in manufacturing (SIC C; {JOBS_SOURCE}), weighted by population.",
    },
}

LAND_LENSES = {
    "forest": (
        ["forest"],
        {
            "name": "Woodland", "icon": "l-forest", "emoji": "🌲",
            "ramp": ["#0b1f0f", "#14401c", "#1f6b2b", "#3a9443", "#7fc07a", "#d5efcd"],
            "description": "Share of the hex's land covered by broad-leaved, coniferous or mixed woodland (CORINE 311–313).",
        },
    ),
    "farmland": (
        ["crop", "pasture"],
        {
            "name": "Farmland", "icon": "l-farmland", "emoji": "🚜",
            "ramp": ["#141d05", "#2f4510", "#557019", "#84a02a", "#b8cf55", "#eef7b8"],
            "description": "Share of the hex's land that is arable, pasture or mixed farming (CORINE 2xx).",
        },
    ),
    "moorland": (
        ["shrub"],
        {
            "name": "Moor & heath", "icon": "terrain", "emoji": "🟫",
            "ramp": ["#1a120c", "#3d2a1d", "#6b4c33", "#9a7f6a", "#c9b49d", "#f3eadf"],
            "description": "Share of the hex's land that is moor, heath or scrub (CORINE 322, 324).",
        },
    ),
    "developed": (
        ["developed"],
        {
            "name": "Built-up", "icon": "l-developed", "emoji": "🏙️",
            "ramp": ["#121218", "#2c2c3c", "#4b4b66", "#727294", "#a3a3c2", "#e2e2f0"],
            "description": "Share of the hex's land that is built up: housing, industry, roads, ports and airports "
            "(CORINE 111–133; parks and sports grounds are not counted).",
        },
    ),
}


def lad_metrics() -> tuple[list[str], dict[str, dict]]:
    """(local authority codes in world order, code → metrics) shared by the lenses and counties.json."""
    world = load_interim("_world")
    geo = load_interim("ons_geography")
    gdp = load_interim("ons_gdp")["gdp"]
    pop = load_interim("nomis_population")
    bres = job_areas()
    mbu = load_interim("nomis_mbu")["rate"]
    gdhi = load_interim("ons_gdhi")["per_head"]
    prices = load_interim("uk_hpi")["price"]
    proj = MapProjection(**world["projection"])
    lads = {l["code"]: l for l in geo["lads"]}
    out = {}
    for code in world["counties"]:
        series = (pop["areas"].get(code) or {}).get("pop")
        p = (series or {}).get(str(pop["year"]))
        jobs = (bres.get(code) or {}).get("jobs")
        area = ring_area_km2(lads[code]["rings"], proj)
        g = gdp.get(code)
        out[code] = {
            "name": lads[code]["name"], "lon": lads[code]["lon"], "lat": lads[code]["lat"],
            "pop": p, "area_km2": round(area, 1), "density": round(p / area, 1) if p and area else None,
            "gdp": g, "gdp_per_head": round(g / p) if g is not None and p else None,
            "income": gdhi.get(code), "house_price": house_price(prices, code),
            "unemployment": mbu.get(code), "growth": growth(series, pop["years"]),
            "jobs": (jobs or {}).get("total"),
            "jobs_ratio": round(jobs["total"] / p, 3) if jobs and jobs.get("total") is not None and p else None,
            "science_share": None if share(jobs, ["M", "J"]) is None else round(share(jobs, ["M", "J"]), 4),
            "manufacturing_share": None if share(jobs, ["C"]) is None else round(share(jobs, ["C"]), 4),
        }
    return world["counties"], out


def build() -> None:
    world = load_interim("_world")
    pop_payload = load_interim_payload("nomis_population")
    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    samples = world["county_samples"]
    hex_area = 1.5 * math.sqrt(3) * grid.radius**2
    codes, metrics = lad_metrics()
    county = [metrics[c] if metrics[c]["pop"] is not None else None for c in codes]

    total_hits = Counter(k for s in samples for k in s if k >= 0)

    # Unsampled authorities go to the hex holding their centre (moved onto UK land if needed).
    small_by_cell: dict[int, list[int]] = {}
    moved = []
    for k, c in enumerate(county):
        if not c or total_hits[k]:
            continue
        x, y = proj(c["lon"], c["lat"])
        cell = grid.cell_at(x, y)
        if cell < 0 or not samples[cell]:
            cell = nearest_land(grid, owner, max(cell, 0), x, y, world["county_region"][k])
            moved.append(c["name"])
        small_by_cell.setdefault(cell, []).append(k)

    people = [None] * grid.size
    weights: list[list[tuple[int, float]]] = [[] for _ in range(grid.size)]
    density = [None] * grid.size
    for i, s in enumerate(samples):
        if not s:
            continue
        parts = [(k, county[k]["pop"] * hits / total_hits[k]) for k, hits in Counter(x for x in s if x >= 0).items() if county[k]]
        parts += [(k, county[k]["pop"]) for k in small_by_cell.get(i, [])]
        land = sum(1 for x in s if x >= 0) or 1  # a hex whose samples all miss authorities still counts its centre
        weights[i] = parts
        if parts:
            people[i] = sum(p for _, p in parts)
            density[i] = round(people[i] / (hex_area * land / len(s)), 2)

    total_lads = sum(c["pop"] for c in county if c)
    total_hexes = sum(p for p in people if p)
    print(f"    population on hexes {total_hexes:,.0f} of {total_lads:,.0f} ({total_hexes / total_lads:.4%})")
    if moved:
        print(f"    {len(moved)} unsampled local authorities moved off water: {', '.join(moved)}")

    lenses = [
        {
            "id": "density", "group": "people", "name": "Population", "icon": "pop", "emoji": "👥",
            "unit": "people / km²", "format": "int", "scale": "log",
            "ramp": ["#1b1035", "#4b2377", "#9a3b8a", "#e0645e", "#f9b24a", "#fff3a8"], "higher_is": "neutral",
            "source": "nomis_population",
            "description": "Residents per km² of land. Each local authority's population (mid-year estimate) is "
            "spread over its hexes in proportion to how much of the authority each hex covers.",
            "values": density,
        }
    ]
    for lid, meta in LAD_LENSES.items():
        values = [None] * grid.size
        for i, parts in enumerate(weights):
            vals = [(county[k][lid], p) for k, p in parts if county[k][lid] is not None]
            wsum = sum(p for _, p in vals)
            if wsum:
                v = sum(v * p for v, p in vals) / wsum
                values[i] = round(v, 4) if meta["format"] in ("pct", "float") else round(v)
        lenses.append({"id": lid, **meta, "values": values})

    pct = world.get("pct")
    cover = world.get("cover") or [1] * grid.size  # cover 0 = no land-cover samples: no data, not 0%
    for lid, (keys, meta) in LAND_LENSES.items():
        values = [
            round(sum(pct[k][i] for k in keys) / 100, 2) if owner[i] >= 0 and cover[i] else None
            for i in range(grid.size)
        ]
        lenses.append({"id": lid, "group": "land", **meta, "unit": "share of land", "format": "pct",
                       "scale": "linear", "higher_is": "neutral", "source": "corine", "values": values})

    for lens in lenses:
        if "domain" in lens:
            continue
        lens["domain"] = percentile_domain(lens["values"], lens["scale"] == "log")
        lens["description"] += DOMAIN_NOTE

    groups = [g for g in GROUPS if any(l["group"] == g["id"] for l in lenses)]
    write_web("lenses.json", {"vintage": pop_payload["vintage"], "groups": groups, "lenses": lenses})
