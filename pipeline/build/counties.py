"""Local authorities: one row per district on the map for the Explorer table (column-oriented).

The metrics are the values behind the lenses (lenses.lad_metrics), plus land-cover shares averaged over the district's
hex samples (world.py `pct`) and the cities.json id of the travel to work area holding most of its residents. Column
keys follow usaciv's counties.json where the meaning carries over ("geoid", "state", "cbsa"), so the browser is shared.
"""

from __future__ import annotations

import json
from collections import Counter

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.paths import WEB_DATA
from ..core.store import load_interim, load_interim_payload, write_web
from .cities import nearest_land
from .lenses import LAD_LENSES, lad_metrics

REQUIRES = ["_world", "ons_geography", "ons_la_ttwa", "ons_gdp", "nomis_population", "nomis_bres", "nisra_bres",
            "nomis_mbu", "ons_gdhi", "uk_hpi", "cities.json"]
PRODUCES = ["counties.json"]

LAND = {  # output key → (world pct key, label, description)
    "forest": ("forest", "Woodland", "Share of the district's land covered by woodland (CORINE 311–313)"),
    "crop": ("crop", "Arable", "Share of the district's land that is arable (CORINE 211 and other crops)"),
    "pasture": ("pasture", "Pasture", "Share of the district's land in pasture or mixed farming (CORINE 231, 242, 243)"),
    "developed": ("developed", "Built-up", "Share of the district's land that is built up (CORINE 111–133)"),
}
LAND_NOTE = (", averaged over the hex samples that fall in the district (each hex's share counted once per sample). "
             "Null for small districts that no sample hits.")


def _field(key, label, fmt, unit, higher_is, source, description):
    return {"key": key, "label": label, "format": fmt, "unit": unit, "higher_is": higher_is,
            "source": source, "description": description}


def fields() -> list[dict]:
    out = [
        _field("geoid", "GSS code", "text", None, "neutral", "ons_geography", "The district's 9-character GSS code."),
        _field("name", "Local authority", "text", None, "neutral", "ons_geography", "Local authority district name."),
        _field("state", "Region", "text", None, "neutral", "ons_geography", "The ITL1 region the district is in."),
        _field("population", "Population", "int", "people", "neutral", "nomis_population",
               "Usual residents at mid-year (ONS, NRS, NISRA mid-year estimates)."),
        _field("land_km2", "Area", "km2", "km²", "neutral", "ons_geography",
               "Area of the district's ultra-generalised outline, clipped to the coastline."),
        _field("density", "Density", "float", "people / km²", "neutral", "nomis_population",
               "Residents per km²: population ÷ area."),
        _field("gdp", "GDP", "gbp", "£ per year", "neutral", "ons_gdp",
               "Gross domestic product at current market prices, counted where the work is done (ONS)."),
        _field("jobs", "Employee jobs", "int", "jobs", "neutral", "nomis_bres",
               "Employee jobs located in the district (BRES: ONS for Great Britain, NISRA for Northern Ireland)."),
    ]
    for key, meta in LAD_LENSES.items():
        out.append(_field(key, meta["name"], meta["format"], meta["unit"], meta["higher_is"], meta["source"],
                          meta["description"].replace(" of the local authorities in each hex", "")
                          .replace(", weighted by population", "")))
    for key, (_, label, desc) in LAND.items():
        out.append(_field(key, label, "pct", "share of land", "neutral", "corine", desc + LAND_NOTE))
    out.append(_field("cbsa", "City", "text", None, "neutral", "ons_la_ttwa",
                      "cities.json id of the travel to work area where most of the district's residents live "
                      "(ONS mid-2019 small-area estimates)."))
    out.append(_field("cell", "Map hex", "int", None, "neutral", "ons_geography",
                      "A representative UK land hex: the one nearest the district's centre point (in its own region "
                      "where possible). Lets a district smaller than a hex still be found on the map."))
    return out


def build() -> None:
    world = load_interim("_world")
    split = load_interim("ons_la_ttwa")["split"]
    pop_payload = load_interim_payload("nomis_population")
    proj, grid, owner = MapProjection(**world["projection"]), HexGrid(**world["grid"]), world["owner"]
    pct, cover = world.get("pct"), world.get("cover")
    region_abbr = {r["code"]: r["abbr"] for r in load_interim("ons_geography")["regions"]}
    city_ids = {c["id"] for c in json.loads((WEB_DATA / "cities.json").read_text())}
    codes, metrics = lad_metrics()

    # Land shares: sum each sample's hex share, per district.
    land_sum = [Counter() for _ in codes]
    land_n = Counter()
    for cell, s in enumerate(world["county_samples"]):
        if not s or not cover[cell] or owner[cell] < 0:
            continue
        for k in s:
            if k < 0:
                continue
            land_n[k] += 1
            for key, (pk, _, _) in LAND.items():
                land_sum[k][key] += pct[pk][cell]

    fs = fields()
    columns = [f["key"] for f in fs]
    rows = []
    for k, code in enumerate(codes):
        m = metrics[code]
        region = world["county_region"][k]
        x, y = proj(m["lon"], m["lat"])
        cell = nearest_land(grid, owner, max(grid.cell_at(x, y), 0), x, y, region)
        parts = split.get(code) or {}
        home = max(parts, key=parts.get) if parts else None
        row = {
            "geoid": code, "name": m["name"], "state": region_abbr[world["states"][region]],
            "population": m["pop"], "land_km2": m["area_km2"], "density": m["density"], "gdp": m["gdp"],
            "jobs": m["jobs"],
            **{key: m[key] for key in LAD_LENSES},
            **{key: (round(land_sum[k][key] / land_n[k] / 100, 4) if land_n[k] else None) for key in LAND},
            "cbsa": home if home in city_ids else None,
            "cell": cell if cell >= 0 else None,
        }
        rows.append([row[c] for c in columns])

    write_web("counties.json", {"vintage": pop_payload["vintage"], "fields": fs, "columns": columns, "rows": rows})
    print(f"    {len(rows)} local authorities, {sum(1 for k in range(len(rows)) if not land_n[k])} without land shares")
