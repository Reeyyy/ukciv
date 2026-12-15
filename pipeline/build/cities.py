"""Cities = travel to work areas (TTWAs, 2011), placed at their ONS label point.

TTWAs are ONS's self-contained labour markets (at least 75% of residents work in the area and 75% of its workers live
there), the closest UK twin of a US metropolitan or micropolitan area. 228 cover the whole UK.

Their borders do not follow local authorities, so population and GDP are built from local authorities: each
authority's latest figure, weighted by the share of its residents who lived in the TTWA (ONS's mid-2019 small-area
estimates, ad hoc release 13386); so are household income (GDHI and its population) and house prices (averaged by
residents). Jobs by industry come straight from BRES, which publishes TTWAs in Great Britain; Northern Ireland's are
NISRA's district figures split the same way. Unemployment is ONS's model-based estimate split the same way (unemployed
and economically active people), or, in Northern Ireland, the Annual Population Survey's direct estimate where it is
published.

Each city keeps its true position (x, y) and gets one land cell for its banner: the cell under the label point,
snapped to the nearest UK land cell when that is water or foreign, and nudged up to 2 rings away when a bigger city
already holds it. For the City view each city also gets its member local authorities, a hex footprint (cells where
most sample points fall inside the TTWA), its yearly population series, ranks among all cities and its 5 nearest peers
by population (see docs/DATA_CONTRACTS.md).
"""

from __future__ import annotations

import math

from ..core.geo import MapProjection, Shape, ShapeIndex
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .ukdata import UK_CODE, Split, house_price, job_areas
from .yields import INDUSTRY_LABELS, YIELDS, economy, growth

REQUIRES = ["_world", "ons_geography", "ons_la_ttwa", "ons_gdp", "nomis_population", "nomis_bres", "nisra_bres",
            "nomis_aps", "nomis_mbu", "ons_gdhi", "uk_hpi"]
PRODUCES = ["cities.json", "nation.json"]

CAPITAL_TTWA = "E30000234"  # London
METRO_MIN_POP = 150_000  # the larger banner style; TTWAs below it draw as towns


def ring_search(grid: HexGrid, start: int, max_rings: int):
    """Yield (ring, cell) for every cell within `max_rings` steps of `start`, nearest rings first."""
    seen = {start}
    frontier = [start]
    yield 0, start
    for ring in range(1, max_rings + 1):
        nxt = []
        for c in frontier:
            for n in grid.neighbours(c):
                if n not in seen:
                    seen.add(n)
                    nxt.append(n)
                    yield ring, n
        frontier = nxt


def nearest_land(grid: HexGrid, owner: list[int], cell: int, x: float, y: float, state: int, max_rings=8):
    """Nearest UK land cell to (x, y), preferring region `state`: the first ring with land, plus one more."""
    found_ring = None
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if found_ring is not None and ring > found_ring + 1:
            break
        if owner[c] < 0:
            continue
        found_ring = ring if found_ring is None else found_ring
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else -1


def free_cell(grid: HexGrid, owner, taken: set, cell: int, x: float, y: float, state: int, max_rings=2):
    """Nearest untaken land cell within `max_rings`, preferring region `state`; None if there is none."""
    best = None
    for ring, c in ring_search(grid, cell, max_rings):
        if owner[c] < 0 or c in taken:
            continue
        cx, cy = grid.center(*grid.col_row(c))
        score = (owner[c] != state, math.hypot(cx - x, cy - y))
        if best is None or score < best[0]:
            best = (score, c)
    return best[1] if best else None


FOOTPRINT_MAJORITY = 4  # of a cell's 7 sample points
PEERS = 5
RANK_KEYS = ["population", "gdp", "gdp_per_capita", "growth"] + [y["key"] for y in YIELDS]


def footprints(world: dict, proj: MapProjection, ttwas: list[dict]) -> dict[str, set[int]]:
    """TTWA code → UK land cells where at least FOOTPRINT_MAJORITY of the 7 sample points fall inside the TTWA."""
    grid = HexGrid(**world["grid"])
    index = ShapeIndex([Shape([[proj(lon, lat) for lon, lat in r] for r in t["rings"]]) for t in ttwas], cell_km=20)
    r = grid.radius
    offsets = [(0.0, 0.0)] + [
        (0.6 * r * math.cos(math.radians(60 * k - 30)), 0.6 * r * math.sin(math.radians(60 * k - 30))) for k in range(6)
    ]
    out: dict[str, set[int]] = {}
    for cell, o in enumerate(world["owner"]):
        if o < 0:
            continue
        cx, cy = grid.center(*grid.col_row(cell))
        votes: dict[int, int] = {}
        for dx, dy in offsets:
            k = index.locate(cx + dx, cy + dy)
            if k >= 0:
                votes[k] = votes.get(k, 0) + 1
        for k, n in votes.items():
            if n >= FOOTPRINT_MAJORITY:
                out.setdefault(ttwas[k]["code"], set()).add(cell)
    return out


def add_ranks(cities: list[dict]) -> None:
    """ranks: 1 = highest among all cities, null where the value is null (cities are sorted by population,
    so ties keep population order). peers: the PEERS cities closest in population (by ratio)."""
    def value(c, key):
        if key == "gdp_per_capita":
            return c["gdp"] / c["population"] if c.get("gdp") is not None and c.get("population") else None
        if key in ("population", "gdp", "growth"):
            return c.get(key)
        return c["yields"].get(key)

    for c in cities:
        c["ranks"] = {}
    for key in RANK_KEYS:
        have = [c for c in cities if value(c, key) is not None]
        have.sort(key=lambda c: -value(c, key))  # stable: ties stay in population order
        for r, c in enumerate(have, 1):
            c["ranks"][key] = r
        for c in cities:
            c["ranks"].setdefault(key, None)
    for i, c in enumerate(cities):
        lp = math.log(c["population"])
        near = sorted((abs(math.log(o["population"]) - lp), j) for j, o in enumerate(cities) if j != i)
        c["peers"] = [cities[j]["id"] for _, j in near[:PEERS]]


def apportion(split: dict[str, dict[str, int]]) -> dict[str, list[tuple[str, float]]]:
    """TTWA code → [(local authority, share of the authority's residents living in the TTWA)]."""
    out: dict[str, list[tuple[str, float]]] = {}
    for la, parts in split.items():
        total = sum(parts.values())
        for ttwa, n in parts.items():
            if total and n:
                out.setdefault(ttwa, []).append((la, n / total))
    return out


def build() -> None:
    world = load_interim("_world")
    geo = load_interim("ons_geography")
    split = load_interim("ons_la_ttwa")["split"]
    gdp_data = load_interim("ons_gdp")
    pop_payload = load_interim_payload("nomis_population")
    pop = pop_payload["data"]
    bres_payload = load_interim_payload("nomis_bres")
    bres = bres_payload["data"]["areas"]
    jobs_by_area = job_areas()
    aps = load_interim("nomis_aps")["rate"]
    mbu = load_interim("nomis_mbu")
    gdhi = load_interim("ons_gdhi")
    prices = load_interim("uk_hpi")["price"]
    proj = MapProjection(**world["projection"])
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    years = pop["years"]
    regions = world["states"]
    region_abbr = {r["code"]: r["abbr"] for r in geo["regions"]}
    lad_region = dict(zip(world["counties"], (regions[i] for i in world["county_region"])))

    missing_la = sorted(set(split) - set(world["counties"]))
    if missing_la:
        raise RuntimeError(f"local authorities in the TTWA split but not on the map: {missing_la}")
    parts_of = apportion(split)

    def la_pop(la, year=pop["year"]):
        return (pop["areas"].get(la) or {}).get("pop", {}).get(str(year))

    def active(la):
        """Economically active residents behind the model-based rate: unemployed ÷ rate."""
        n, r = mbu["count"].get(la), mbu["rate"].get(la)
        return None if n is None or not r else n / r

    def split_jobs(split: Split) -> dict | None:
        """A TTWA's jobs from its districts' (Northern Ireland: NISRA publishes districts, not TTWAs)."""
        keys = list((jobs_by_area.get(split.parts[0][0]) or {}).get("jobs") or {})
        if not keys:
            return None
        jobs = {}
        for k in keys:
            v = split.total(lambda la: ((jobs_by_area.get(la) or {}).get("jobs") or {}).get(k))
            jobs[k] = None if v is None else round(v)
        return {"jobs": jobs}

    cities = []
    no_gdp, no_jobs, no_rate, split_job_areas = [], [], [], []
    for t in geo["ttwas"]:
        code = t["code"]
        parts = parts_of.get(code)
        if not parts:
            raise RuntimeError(f"TTWA {code} {t['name']} has no local authority in the split")
        split = Split(parts, la_pop)
        series = {}
        for y in years:
            v = split.total(lambda la, y=y: la_pop(la, y))
            series[str(y)] = round(v) if v is not None else None
        population = series[str(pop["year"])]
        gdp = split.total(lambda la: gdp_data["gdp"].get(la))
        gdp = round(gdp) if gdp is not None else None
        bres_rec = bres.get(code)
        if bres_rec is None:
            bres_rec = split_jobs(split)
            if bres_rec is not None:
                split_job_areas.append(t["name"])
        rate = split.ratio(lambda la: mbu["count"].get(la), active)
        rate = round(rate, 4) if rate is not None else aps.get(code)
        income = split.ratio(lambda la: gdhi["total"].get(la), lambda la: gdhi["population"].get(la))
        price = split.mean(lambda la: house_price(prices, la), la_pop)
        x, y = proj(t["lon"], t["lat"])
        # Regions the city spans, largest share of its residents first.
        reg: dict[str, float] = {}
        for la, share in parts:
            r = lad_region[la]
            reg[r] = reg.get(r, 0) + share * ((pop["areas"].get(la) or {}).get("pop", {}).get(str(pop["year"])) or 0)
        states = [region_abbr[r] for r, _ in sorted(reg.items(), key=lambda kv: -kv[1])]
        econ = economy(population=population, bres_rec=bres_rec, unemployment=rate, gdp=gdp,
                       gdp_year=gdp_data["year"], income_per_head=income, house_price=price)
        if gdp is None:
            no_gdp.append(t["name"])
        if bres_rec is None:
            no_jobs.append(t["name"])
        if rate is None:
            no_rate.append(t["name"])
        cities.append({
            "id": code,
            "name": t["name"],
            "full": f"{t['name']} travel to work area",
            "states": states,
            "metro": bool(population and population >= METRO_MIN_POP),
            "capital": code == CAPITAL_TTWA,
            "x": round(x, 1),
            "y": round(y, 1),
            "cell": grid.cell_at(x, y),
            **econ,
            "growth": growth(series, years),
            "growth_years": [years[0], years[-1]],
            "counties": sorted(la for la, _ in parts),
            "pop_series": series,
        })
    cities = [c for c in cities if c["population"]]
    cities.sort(key=lambda c: -c["population"])

    # Banner cells: on UK land, one city per cell where possible (bigger cities choose first).
    state_index = {region_abbr[code]: i for i, code in enumerate(regions)}
    taken: set[int] = set()
    snapped, moved, shared = [], [], []
    for c in cities:
        state = state_index.get(c["states"][0], -1)
        cell = c["cell"]
        if cell < 0 or owner[cell] < 0:
            cell = nearest_land(grid, owner, max(cell, 0), c["x"], c["y"], state)
            snapped.append(c["name"])
        if cell in taken:
            alt = free_cell(grid, owner, taken, cell, c["x"], c["y"], state)
            if alt is None:
                shared.append(c["name"])
            else:
                cell = alt
                moved.append(c["name"])
        taken.add(cell)
        c["cell"] = cell

    feet = footprints(world, proj, geo["ttwas"])
    own_only = []
    for c in cities:
        cells = feet.get(c["id"], set())
        if c["cell"] not in cells:
            if not cells:
                own_only.append(c["name"])
            cells = cells | {c["cell"]}
        c["footprint"] = sorted(cells)
    add_ranks(cities)

    print(f"    {len(cities)} cities (travel to work areas)")
    for label, items in (
        ("snapped off water/foreign cells", snapped),
        ("moved to a free neighbouring cell", moved),
        ("still sharing a cell", shared),
        ("without GDP", no_gdp),
        ("with jobs split from district figures (NISRA)", split_job_areas),
        ("without jobs", no_jobs),
        ("without an unemployment rate", no_rate),
        ("with a one-hex footprint", own_only),
    ):
        if items:
            print(f"    {len(items)} {label}: {', '.join(items[:8])}{' …' if len(items) > 8 else ''}")

    uk_pop = pop["areas"][UK_CODE]["pop"]
    nation = economy(population=uk_pop[str(pop["year"])], bres_rec=jobs_by_area.get(UK_CODE),
                     unemployment=aps.get(UK_CODE), gdp=sum(gdp_data["gdp"].values()), gdp_year=gdp_data["year"],
                     income_per_head=sum(gdhi["total"].values()) / sum(gdhi["population"].values()),
                     house_price=prices.get(UK_CODE))
    nation["growth"] = growth(uk_pop, years)
    nation["growth_years"] = [years[0], years[-1]]
    write_web("cities.json", cities)
    write_web(
        "nation.json",
        {
            "vintage": pop_payload["vintage"],
            "year": pop["year"],
            "gdp_vintage": load_interim_payload("ons_gdp")["vintage"],
            "jobs_vintage": f"{bres_payload['vintage']}; {load_interim_payload('nisra_bres')['vintage']}",
            "unemployment_vintage": load_interim_payload("nomis_mbu")["vintage"],
            "income_vintage": load_interim_payload("ons_gdhi")["vintage"],
            "house_price_vintage": load_interim_payload("uk_hpi")["vintage"],
            "nation": nation,
            "yields": YIELDS,
            "industries": INDUSTRY_LABELS,
            "gdp_industries": INDUSTRY_LABELS,
        },
    )
