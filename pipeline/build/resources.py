"""Tile resources: the UK's real power stations (DUKES 5.11), placed on the hex map.

Like strategic resources on a Civ tile, but only meaningful sites: each type has a size threshold (stated in its
description). Nuclear, pumped storage, gas and biomass stations are shown one by one. Wind, solar and hydro come as many
small stations (a Highland glen holds a dozen hydro schemes), so those are summed per hex and shown where the hex's
total passes the threshold, named after its largest station. Offshore wind farms stand out at sea, off the hex map, so
each is drawn on the nearest UK coast hex.

Each item is tagged with its region (the hex's owner) and, if any, the city (travel to work area) whose footprint holds
the hex; `summary` totals the mapped sites per type, nationally and per region. `types` is listed in rank order (rarest
or most significant first); the browser uses that order when only one icon fits a hex.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict

from ..core.geo import MapProjection
from ..core.hexgrid import HexGrid
from ..core.store import load_interim, load_interim_payload, write_web
from .infrastructure import SITE_RINGS, Locator

REQUIRES = ["_world", "dukes_power", "ons_geography", "cities.json"]
PRODUCES = ["resources.json"]

SRC = "dukes_power"
GAS_MIN, BIOMASS_MIN, OFFSHORE_MIN = 400, 50, 100  # MW, single stations
OFFSHORE_RINGS = 40  # hexes searched for the nearest coast (Dogger Bank lies about 130 km out)
CLUSTER_MIN = {"wind": 100, "solar": 50, "hydro": 50}  # MW, summed per hex
NOTE = ("Totals of the mapped sites only: each type has a size threshold (see its description), so these are not a "
        "region's or the country's full capacity.")
SAME_HEX = "Stations are summed per hex (many small schemes sit side by side); the hex is named after its largest."


def _t(id, name, emoji, color, description, icon=None):
    return {"id": id, "name": name, "category": "energy", "emoji": emoji, "icon": icon or f"r-{id}", "color": color,
            "unit": "MW", "description": description, "source": SRC}


TYPES = [
    _t("nuclear", "Nuclear power station", "☢️", "#e8d44d",
       "Every nuclear power station in operation. Value is its installed capacity (DUKES 5.11)."),
    _t("pumped_storage", "Pumped-storage hydro", "🔄", "#2f7fb8",
       "Every pumped-storage station: grid batteries made of two reservoirs (Dinorwig, Cruachan, Ffestiniog, Foyers)."),
    _t("offshore_wind", "Offshore wind farm", "🌬️", "#6fc3b8",
       f"Offshore wind farms of at least {OFFSHORE_MIN} MW. The turbines stand out at sea, so each farm is drawn on "
       "the nearest UK coast hex.", icon="r-wind"),
    _t("gas_plant", "Gas power station", "⚡", "#f08a24",
       f"Gas- and oil-fired stations of at least {GAS_MIN} MW: combined-cycle and open-cycle gas turbines."),
    _t("biomass", "Biomass power station", "🌿", "#6a8f2a",
       f"Bioenergy stations (wood pellets, straw, waste wood, energy from waste) of at least {BIOMASS_MIN} MW."),
    _t("hydro", "Hydroelectric schemes", "💧", "#3fa7d6",
       f"Hydroelectric capacity, shown where a hex totals at least {CLUSTER_MIN['hydro']} MW. {SAME_HEX}"),
    _t("wind", "Onshore wind farms", "🌬️", "#9fd8cb",
       f"Onshore wind capacity, shown where a hex totals at least {CLUSTER_MIN['wind']} MW. {SAME_HEX}"),
    _t("solar", "Solar farms", "☀️", "#ffc93c",
       f"Solar farm capacity, shown where a hex totals at least {CLUSTER_MIN['solar']} MW (rooftop solar is not in "
       f"the table). {SAME_HEX}"),
]


def kind_of(s: dict) -> str | None:
    tech, typ = s["technology"], s["type"]
    if tech == "Nuclear":
        return "nuclear"
    if tech == "Pumped Hydro":
        return "pumped_storage"
    if tech == "Wind":
        return "offshore_wind" if typ == "Offshore" else "wind"
    if tech == "Fossil Fuel":
        return "gas_plant"
    if tech == "Bioenergy":
        return "biomass"
    if tech == "Hydro":
        return "hydro"
    if tech == "Solar":
        return "solar"
    return None


def _detail(s: dict) -> str:
    bits = [s["type"] if s["type"] and s["type"] != s["technology"] else s["fuel"]]
    if s["year"]:
        bits.append(f"since {s['year']}")
    if s["company"]:
        bits.append(s["company"])
    return ", ".join(b for b in bits if b)


def farm_name(name: str) -> str:
    """An offshore wind farm's name without its unit or phase suffix: DESNZ lists Walney as Walney 01..04 and Dudgeon
    as Dudgeon BMU 1..4 (balancing mechanism units), which are one farm on the map."""
    name = re.sub(r"\s+(Limited|Ltd)$", "", name.strip(), flags=re.I)
    return re.sub(r"\s+(BMU\s*)?\d+$", "", name, flags=re.I)


def merge_farms(stations: list[dict]) -> list[dict]:
    """Offshore wind units of one farm merged into one station (capacity summed, the largest unit's position)."""
    out, farms = [], defaultdict(list)
    for s in stations:
        if s["technology"] == "Wind" and s["type"] == "Offshore":
            farms[farm_name(s["name"])].append(s)
        else:
            out.append(s)
    for name, units in farms.items():
        top = max(units, key=lambda u: u["mw"])
        years = [u["year"] for u in units if u["year"]]
        out.append({**top, "name": name, "mw": round(sum(u["mw"] for u in units), 1), "year": min(years) if years else None})
    return out


def build() -> None:
    world = load_interim("_world")
    grid, proj = HexGrid(**world["grid"]), MapProjection(**world["projection"])
    loc = Locator(world, grid, proj)
    payload = load_interim_payload("dukes_power")
    stations = merge_farms(payload["data"]["stations"])

    items, skipped = [], defaultdict(int)
    clusters: dict[tuple[str, int], list] = defaultdict(list)
    for s in stations:
        kind = kind_of(s)
        if kind is None:
            skipped["other technology"] += 1
            continue
        at = loc.place(s["lon"], s["lat"], OFFSHORE_RINGS if kind == "offshore_wind" else SITE_RINGS)
        if at is None:
            skipped["off the map"] += 1
            continue
        if kind in CLUSTER_MIN:
            clusters[(kind, at["cell"])].append((s, at))
            continue
        if (kind == "gas_plant" and s["mw"] < GAS_MIN) or (kind == "biomass" and s["mw"] < BIOMASS_MIN) or (
                kind == "offshore_wind" and s["mw"] < OFFSHORE_MIN):
            continue
        items.append({"type": kind, "name": s["name"], "x": at["x"], "y": at["y"], "cell": at["cell"],
                      "value": round(s["mw"]), "detail": _detail(s), "state": at["state"], "cbsa": at["cbsa"]})
    for (kind, cell), members in clusters.items():
        total = sum(s["mw"] for s, _ in members)
        if total < CLUSTER_MIN[kind]:
            continue
        members.sort(key=lambda m: -m[0]["mw"])
        top, at = members[0]
        name = top["name"] if len(members) == 1 else f"{top['name']} and {len(members) - 1} more"
        detail = _detail(top) if len(members) == 1 else f"{len(members)} stations; largest {round(top['mw'])} MW ({_detail(top)})"
        items.append({"type": kind, "name": name, "x": at["x"], "y": at["y"], "cell": cell, "value": round(total),
                      "detail": detail, "state": at["state"], "cbsa": at["cbsa"]})

    order = {t["id"]: k for k, t in enumerate(TYPES)}
    items.sort(key=lambda it: (order[it["type"]], -it["value"]))
    national = {t["id"]: {"count": 0, "value": 0, "unit": "MW"} for t in TYPES}
    states: dict = defaultdict(dict)
    for it in items:
        for row in (national[it["type"]], states[it["state"]].setdefault(it["type"], {"count": 0, "value": 0, "unit": "MW"})):
            row["count"] += 1
            row["value"] += it["value"]
    write_web("resources.json", {
        "vintage": payload["vintage"],
        "types": TYPES,
        "items": items,
        "summary": {"note": NOTE, "national": national, "states": dict(states)},
    })
    per = ", ".join(f"{k} {v['count']}" for k, v in national.items())
    print(f"    {len(items)} sites ({per}); skipped: {dict(skipped)}")


def check(web_dir) -> list[tuple[str, str]]:
    from pathlib import Path

    path = Path(web_dir) / "resources.json"
    if not path.exists():
        return [("NOTE", "resources.json not built (optional; run: build resources --deps)")]
    doc = json.loads(path.read_text())
    mw = sum(it["value"] or 0 for it in doc.get("items", []))
    return [("NOTE", f"resources.json: {len(doc.get('items', []))} mapped power sites, {mw / 1000:.1f} GW in all")]
