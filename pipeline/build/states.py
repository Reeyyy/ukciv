"""Regions (ITL1: the nine English regions, Wales, Scotland, Northern Ireland) in the place of usaciv's states.

Each gets the same economic profile as a city, ranks, and a label anchor. Population is the mid-year estimate; GDP
the sum of its local authorities; jobs by industry from BRES (NISRA's for Northern Ireland); unemployment from the
APS; household income the sum of its local authorities' GDHI over their population; house prices from the UK HPI.
Also land-cover shares over the region's hexes.

Ranks are among the 12 regions (1 = largest). The label anchor is the region's "pole of inaccessibility" on the hex
map (the hex farthest from the border, by hex steps, or one nearly as deep that fits a bigger name), turned along the
region's long axis when that helps, and sized to fit the run of the region's own hexes through the anchor.
"""

from __future__ import annotations

import math
from collections import deque

from ..core.hexgrid import HexGrid
from ..core.store import load_interim, write_web
from ..sources.ons_geography import GSS_REGION
from .ukdata import job_areas
from .yields import YIELDS, economy, growth

REQUIRES = ["_world", "ons_geography", "ons_gdp", "nomis_population", "nomis_bres", "nisra_bres", "nomis_aps",
            "ons_gdhi", "uk_hpi"]
PRODUCES = ["states.json"]

MIN_LABEL_KM, MAX_LABEL_KM = 6.0, 40.0  # suggested font height range, map km


def label_anchor(grid: HexGrid, owner: list[int], s: int, name: str) -> dict | None:
    """{x, y, angle, size} for state index `s`, or None if it owns no hex (e.g. DC).

    angle: degrees, clockwise on screen (y down), in (-90, 90]. size: suggested font height in map km.
    """
    cells = [i for i, o in enumerate(owner) if o == s]
    if not cells:
        return None
    # Multi-source BFS from the border hexes inward.
    dist = {}
    queue = deque()
    for c in cells:
        nb = grid.neighbours(c)
        if len(nb) < 6 or any(owner[n] != s for n in nb):
            dist[c] = 0
            queue.append(c)
    while queue:
        c = queue.popleft()
        for n in grid.neighbours(c):
            if owner[n] == s and n not in dist:
                dist[n] = dist[c] + 1
                queue.append(n)
    pts = {c: grid.center(*grid.col_row(c)) for c in cells}
    mx = sum(p[0] for p in pts.values()) / len(cells)
    my = sum(p[1] for p in pts.values()) / len(cells)

    # Principal axis of the hex centres. Labels stay horizontal unless tilting them
    # along a clearly elongated state (at most 45°) allows a much bigger name.
    sxx = sum((p[0] - mx) ** 2 for p in pts.values())
    syy = sum((p[1] - my) ** 2 for p in pts.values())
    sxy = sum((p[0] - mx) * (p[1] - my) for p in pts.values())
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)  # (-90°, 90°], clockwise on screen
    angles = [0.0] + ([theta] if 1 <= abs(math.degrees(theta)) <= 45 else [])
    step = grid.radius / 4

    def reach(x: float, y: float, ux: float, uy: float) -> float:
        """Distance (km) from (x, y) along (ux, uy) before leaving the state's hexes."""
        t = 0.0
        while True:
            c = grid.cell_at(x + (t + step) * ux, y + (t + step) * uy)
            if c < 0 or owner[c] != s:
                return t + step / 2
            t += step

    def fit(c: int, t: float) -> float:
        """Font height (km) for a label centred on hex c at angle t: ~0.6 em per character
        over 90% of the local run through c, and no taller than 80% of the local breadth.
        The run is then re-measured along the label's top and bottom edges (twice), so the
        whole box, not just its centre line, stays inside the state."""
        (x, y), ux, uy = pts[c], math.cos(t), math.sin(t)
        across = 2 * min(reach(x, y, -uy, ux), reach(x, y, uy, -ux))
        h, offsets = 0.8 * across, [0.0]
        for _ in range(3):
            along = min(
                2 * min(reach(x - o * uy, y + o * ux, ux, uy), reach(x - o * uy, y + o * ux, -ux, -uy))
                for o in offsets
            )
            h = min(h, 0.9 * along / (0.6 * max(len(name), 4)))
            offsets = [0.0, h / 2, -h / 2]
        return h

    # Candidates: the pole of inaccessibility and hexes nearly as deep; pick the one (and angle)
    # that fits the biggest label, a tilted label only if it is 25% bigger than a flat one.
    far = max(dist.values())
    best = None
    for c in cells:
        if dist[c] < far - 1:
            continue
        for t in angles:
            size = fit(c, t) / (1.25 if t else 1.0)
            score = (round(size), -math.hypot(pts[c][0] - mx, pts[c][1] - my))
            if best is None or score > best[0]:
                best = (score, c, t, size * (1.25 if t else 1.0))
    _, pole, angle, size = best
    px, py = pts[pole]
    return {
        "x": round(px, 1),
        "y": round(py, 1),
        "angle": round(math.degrees(angle), 1),
        "size": round(max(MIN_LABEL_KM, min(MAX_LABEL_KM, size)), 1),
    }


PCT_KEYS = ["forest", "crop", "pasture", "grass", "shrub", "wetland", "developed"]


def land_shares(world: dict, s: int) -> dict | None:
    """Mean world `pct` (0..100) over the region's cells with land-cover samples, as 0..1 fractions."""
    pct, cover, owner = world.get("pct"), world.get("cover"), world["owner"]
    if not pct or not cover:
        return None
    cells = [i for i, o in enumerate(owner) if o == s and cover[i]]
    if not cells:
        return None
    return {k: round(sum(pct[k][i] for i in cells) / len(cells) / 100, 3) for k in PCT_KEYS}


def build() -> None:
    world = load_interim("_world")
    geo = load_interim("ons_geography")
    gdp = load_interim("ons_gdp")
    pop = load_interim("nomis_population")
    bres = job_areas()
    aps = load_interim("nomis_aps")["rate"]
    gdhi = load_interim("ons_gdhi")
    prices = load_interim("uk_hpi")["price"]
    grid = HexGrid(**world["grid"])
    owner = world["owner"]
    meta = {r["code"]: r for r in geo["regions"]}
    gss_of = {itl: gss for gss, itl in GSS_REGION.items()}
    lad_region = dict(zip(world["counties"], (world["states"][i] for i in world["county_region"])))
    years = pop["years"]

    states = []
    for i, code in enumerate(world["states"]):
        m, gss = meta[code], gss_of[code]
        series = (pop["areas"].get(gss) or {}).get("pop")
        lads = [la for la, r in lad_region.items() if r == code]
        vals = [gdp["gdp"].get(la) for la in lads]
        total_gdp = None if any(v is None for v in vals) else sum(vals)
        income = sum(gdhi["total"][la] for la in lads) / sum(gdhi["population"][la] for la in lads)
        econ = economy(population=(series or {}).get(str(pop["year"])), bres_rec=bres.get(gss),
                       unemployment=aps.get(gss), gdp=total_gdp, gdp_year=gdp["year"], income_per_head=income,
                       house_price=prices.get(gss))
        states.append(
            {
                "fips": code,
                "gss": gss,
                "abbr": m["abbr"],
                "name": m["name"],
                **econ,
                "growth": growth(series, years),
                "growth_years": [years[0], years[-1]],
                "ranks": {},
                "label": label_anchor(grid, owner, i, m["name"]),
                "land": land_shares(world, i),
                "energy": None,
            }
        )
    for y in YIELDS:
        key = y["key"]
        ranked = sorted((s for s in states if s["yields"][key] is not None), key=lambda s: -s["yields"][key])
        for r, s in enumerate(ranked, 1):
            s["ranks"][key] = r
        for s in states:
            s["ranks"].setdefault(key, None)
    write_web("states.json", states)
    no_label = [s["abbr"] for s in states if not s["label"]]
    print(f"    {len(states)} regions" + (f"; no hexes (no label anchor): {', '.join(no_label)}" if no_label else ""))
