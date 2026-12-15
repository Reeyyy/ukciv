# Data contracts (v2, UK)

The pipeline (Python) and the browser (web/js) agree on these files in `web/data/`. Change a contract here first, then on
both sides. All coordinates are **map km**: Albers equal-area (standard parallels 50.5° and 58.5° N, centre 54.5° N
3° W), origin top-left, y **down** (see `pipeline/core/geo.py`). Per-cell arrays have length `grid.cols * grid.rows`,
with index `row * cols + col` (pointy-top, odd-r layout, see `pipeline/core/hexgrid.py` ⇄ `web/js/hex.js`). `null` always
means "no data". Never write `0` as a stand-in for "unknown".

**Names.** ukciv is a port of usaciv and keeps its JSON field names, so the browser code is shared. Read them as:

| usaciv name | ukciv meaning | code |
|---|---|---|
| state (`states`, `fips`, `abbr`) | ITL1 region: the nine English regions, Wales, Scotland, Northern Ireland (12) | `fips` = ITL code (`TLC`), `abbr` = short code (`NE`) |
| county (`counties`, `geoid`) | local authority district, December 2024 boundaries (361) | GSS code (`E06000001`) |
| city / metro (`cities`, `id`, `cbsa`) | travel to work area, 2011 (228) | GSS code (`E30000234`) |
| `usd` | `gbp`: pounds sterling, current prices | |

## Pipeline conventions

* **Sources** (`pipeline/sources/*.py`) are discovered automatically: any `Source` subclass with `info = SourceInfo(...)`.
  `process()` returns a dict. It may include `"vintage"` (str) and `"_files"` (list of raw-file paths relative to
  `data/raw/<id>/` that this processing actually used; the Almanac cites only those).
* **Builders** (`pipeline/build/*.py`) are discovered automatically: a module with `REQUIRES`, `PRODUCES` and `build()`.
  They run in dependency order. Interims made by builders start with `_`. Helpers without `build()` (e.g. `yields.py`) are fine.
* The **`_world` interim** (made by `world`) holds: `grid`, `projection` (`MapProjection` kwargs), `owner`, `county`,
  `county_samples` (7 local authority indices per UK cell, `[]` for other cells; sample 0 = centre), `states` (ITL codes,
  same order as world.json states), `counties` (GSS codes), `county_region` (per local authority, its index into
  `states`), `water`, `cover`, `pct` (same as world.json). Builders that need to know whether a cell is land must use
  `owner[cell] >= 0`.
* Python is **standard library only**. Downloads go through `Source.download()` (or `Source.download_prefix()` for the
  leading block of a big sorted file), which cache them and record provenance in `data/raw/<id>/manifest.json`;
  `Source.discard(rel_path)` forgets a cached file that turned out to be bad. A file a source assembles itself (the
  CORINE ranged reads) is recorded with `core.fetch.record()`. All of these wrap `core.fetch`.
* Under `--offline` (`core.fetch.OFFLINE`, `Source.offline`) sources skip discovery requests and use the newest complete
  cached data; a download of a file that is not cached raises `OfflineError`.
* **Builder checks.** Any module in `pipeline/build/` may define `check(web_dir: Path) -> list[(level, message)]`, level one
  of `PASS`, `NOTE`, `WARN`, `FAIL`. `pipeline check` discovers and runs them after its own checks (section "builder
  checks", each line prefixed with the module name), so a new builder never edits `pipeline/check.py`. Rules: read only
  `web_dir` (tests point it at a tiny synthetic dataset); report a **missing output as a NOTE** (never WARN/FAIL: the unit
  tests run every discovered check against a dataset without your files); a check that raises is reported as a FAIL.
* **UK statistics interims** (`pipeline/sources/uk_stats.py`), all keyed by GSS code:
  * `nomis_population`: `{year, years, areas: {code: {name, pop: {year: residents}}}}` for the UK, countries, regions
    and local authorities (mid-year estimates, five latest years).
  * `nomis_bres`: `{year, areas: {code: {jobs: {section letter A..U and "total": employees}}}}` for Great Britain,
    regions, local authorities and TTWAs (no Northern Ireland).
  * `nisra_bres`: the same shape for Northern Ireland (`N92000002`) and its 11 districts (NISRA's BRES tables; T and U
    are 0). `build/ukdata.py job_areas()` merges the two and adds a UK record (`K02000001`).
  * `nomis_aps`: `{period, rate: {code: fraction | null}}` (null where Nomis withholds the estimate).
  * `nomis_mbu`: `{period, rate: {code: fraction}, count: {code: unemployed}}`: ONS model-based unemployment for Great
    Britain's local authorities (none for Northern Ireland, the City of London or the Isles of Scilly).
  * `ons_gdp`: `{year, gdp: {local authority code: £}}`.
  * `ons_gdhi`: `{year, total: {code: £}, population: {code: residents}, per_head: {code: £}}`, gross disposable
    household income for every local authority.
  * `uk_hpi`: `{month, price: {code: £}}`, the UK House Price Index average price for the latest month (codes as the
    index publishes them; `ukdata.house_price()` maps the two 2021 code changes).
  * `dukes_power`: `{as_of, stations: [{id, name, company, technology, type, fuel, mw, region, country, year, lon,
    lat}]}` (DUKES 5.11, positions from its British National Grid coordinates).
  * `natural_earth_roads`: Natural Earth 1:10m roads and railways inside the map's bounding box.
  * `dft_ports`: `{year, ports: [{id, name, group, rank, tonnes, lon, lat, river}]}` (positions from `PORT_AT`).
  * `caa_airports`: `{year, airports: [{id (IATA), icao, name, city, passengers, lon, lat}]}`.
  * `ons_la_ttwa`: `{split: {local authority code: {TTWA code: residents in 2019}}}`, on 2024 authorities (the 2023
    mergers are summed from their predecessors).

## world.json

```jsonc
{
  "version": 2,
  "grid": {"radius": 6, "cols": 76, "rows": 150},
  "width": 775.7, "height": 1337.7, "margin": 60,
  "owner":  [int],   // -1 water, -2 foreign land (Ireland, France, the Isle of Man, the Channel Islands), >=0 index into states
  "county": [int],   // index into counties, -1 if none
  "elev":   [int],   // metres. Land: mean of land samples only. Water: mean of the hex's ETOPO samples below sea
                     // level (its depth, <= 0); lakes: min(mean, 0); -4000 where ETOPO has no samples
  "elev_max": [int], // optional: metres, the highest land sample in the hex (0 for water); the art uses it for snow
  "water":  [int],   // 0 land, 1 ocean, 2 coast (next to land or shallower than 200 m), 3 lake
  "relief": [int],   // 0 flat, 1 hills, 2 mountains, 3 peaks. 0 for water. A hex whose lower 60% of land samples is
                     // flat lowland is eased one class (valley floors)
  "cover":  [int],   // land-cover id (see tables.cover). 0 = unknown/none (water, foreign land)
  "pct": {           // share of the cell's land samples, 0..100 ints (UK cells; 0 elsewhere)
    "forest": [int], "crop": [int], "pasture": [int], "grass": [int], "shrub": [int],
    "wetland": [int], "developed": [int]
  },
  "tables": {
    "water":  [{"id": 0, "name": "Land"}, {"id": 1, "name": "Ocean", "color": "#1b4266", "rule": "..."}, ...],
    "relief": [{"id": 0, "name": "Flat", "rule": "..."}, ...],
    "cover":  [{"id": 1, "key": "forest_deciduous", "name": "Broadleaf woodland", "color": "#4f7a35", "nlcd": [41], "rule": "..."}, ...]
  },
  "states":   [{"fips": "TLC", "abbr": "NE", "name": "North East"}],
  "counties": [{"geoid": "E06000001", "name": "Hartlepool"}],
  "rivers":   [{"name": "Thames", "rank": 6, "pts": [x0, y0, x1, y1, ...]}]   // Natural Earth scalerank; clipped to the map
}
```

Cover ids (fixed, shared with usaciv's art): 0 none · 1 forest_deciduous (broadleaf woodland) · 2 forest_evergreen
(conifer) · 3 forest_mixed · 4 scrub (moor & heath) · 5 grassland (rough grassland) · 6 pasture · 7 cropland (arable) ·
8 wetland (bog & marsh) · 9 urban · 10 barren (rock & sand) · 11 ice. Land cover is CORINE Land Cover 2018, sampled on a
0.5 km lattice per hex; `pipeline/sources/corine.py` maps each CORINE class to an NLCD-like group code (the `nlcd`
lists), so the grouping rules read the same as usaciv's. A cell is **urban** if built-up land (CORINE 111-133) is ≥ 30%
of its land samples. Each table entry's `rule` states its exact recipe.

## cities.json

A list of travel to work areas, sorted by population, descending:

```jsonc
{
  "id": "E30000239",              // TTWA (2011) GSS code
  "name": "Manchester", "full": "Manchester travel to work area",
  "states": ["NW", "EM"], "metro": true, "capital": false,   // metro: 150,000+ residents; capital: London
  "x": 446.8, "y": 886.0,         // the TTWA's ONS label point (map km)
  "cell": 7491,                   // land cell (owner >= 0), unique per city where possible; banners anchor here
  "population": 2943700, "employed": 1479000,               // employed: BRES employee jobs located in the area
  "yields": {"food": 300, "production": 163300, "gold": 1.17e11, "science": 239000, "culture": 33000},  // any may be null
  "jobs": {"agriculture": 300, "...": null},                 // BRES employees per industry key (yields.py INDUSTRIES)
  "median_income": null, "median_rent": null, "home_value": null, "rent_burden": null,   // not covered: always null
  "income_per_head": 36356,                                 // £ gross disposable household income per resident (GDHI)
  "house_price": 541526,                                    // £ average house price (UK HPI)
  "unemployment": 0.042,                                    // 0..1 (model-based, apportioned), or null
  "gdp": 1.17e11, "gdp_year": 2024,                         // £, current prices (apportioned, see below)
  "gdp_by_industry": null, "gdp_undisclosed": null, "gdp_estimated": null,   // not covered: always null
  "growth": 0.0512, "growth_years": [2021, 2025],
  "counties": ["E06000008", "..."],                         // local authorities with residents in the TTWA, sorted
  "footprint": [7400, 7401, "..."],                         // UK land cells of the area, sorted (see below)
  "pop_series": {"2021": 2800255, "...": 2943700},          // apportioned mid-year estimates
  "ranks": {"population": 2, "gdp": 2, "gdp_per_capita": 46, "growth": 29,
            "food": 39, "production": 2, "gold": 2, "science": 2, "culture": 2},   // 1 = top; null if value null
  "peers": ["E30000169", "..."]                             // ids of the 5 cities closest in population
}
```

* **Apportioning** (`build/ukdata.py Split`). ONS publishes most figures for local authorities, not TTWAs; `share` is
  the fraction of an authority's residents who lived in the TTWA in mid-2019 (ONS ad hoc 13386, `ons_la_ttwa`).
  * Totals (`population`, `pop_series`, `gdp`, Northern Ireland's `employed` and `jobs`) are `Σ value × share`, and
    null if any authority lacks a value.
  * Rates are ratios of apportioned counts: `unemployment` = Σ unemployed × share ÷ Σ economically active × share
    (active = model-based count ÷ rate); `income_per_head` = Σ GDHI × share ÷ Σ GDHI population × share. Averages
    (`house_price`) are weighted by residents × share. Both leave out authorities without a value when the rest hold at
    least 95% of the TTWA's residents (Penzance without the Isles of Scilly), else they are null.
  * Great Britain's `employed` and `jobs` are BRES's own TTWA figures. Northern Ireland's 10 TTWAs have null
    `unemployment` (no model-based estimates there), falling back to APS where Nomis publishes a TTWA rate.
* **`footprint`**: the hexes that make up the area on the map (City View). A UK land cell belongs to a TTWA when at least
  4 of its 7 sample points fall inside the TTWA's boundary. The city's own `cell` is always included, so `footprint` is
  never empty.
* **`ranks`**: rank among all cities in cities.json, 1 = highest, for `population`, `gdp`, `gdp_per_capita`
  (`gdp / population`), `growth` (1 = fastest growing) and each yield key. `null` where the value is null; non-null ranks
  are a permutation of 1..N, ties broken by population.
* **`peers`**: the 5 other cities whose population is closest to this one's, by ratio (|log(p / q)|), nearest first.

**Growth** (cities, states and `nation.nation`): `growth = population(end) / population(start) - 1`, a fraction, over
`growth_years = [start, end]`, the first and last of the five latest mid-year estimates; `end` equals nation.json `year`.
`growth` is **null** (never a guess) when |growth| > 25% (a sanity cap) or a year is missing. `check` fails if a state or
the nation has none while `growth_years` is set, if rows disagree on `growth_years`, or if it does not end at
nation.json `year`.

## states.json

A list of the 12 regions in the same order as world.json `states`, each with the same economic fields as a city plus
`fips` (ITL code), `gss` (the region's GSS code, `E12000001`, `W92000004`, …), `abbr`, `name`, `growth`/`growth_years`,
`ranks: {yieldKey: 1..12}` (1 = largest) and `label: {x, y, angle, size}`: an optional suggested anchor for the big
region name, `angle` in degrees clockwise, `size` a suggested font height in map km, clamped to 6..40 km. A region's
population, jobs and unemployment are its own published figures; its GDP is the sum of its local authorities, its
`income_per_head` is its authorities' total GDHI ÷ their population, and its `house_price` is the index's own figure.

Also, per region: `"land"`: land-cover shares as **0..1 fractions** (the mean of world.json `pct` over the region's cells
that have land-cover samples; keys are world.json `pct` keys), and `"energy": null` (no resource sites in this build).

## nation.json

```jsonc
{
  "vintage": "Mid-2025 population estimates", "year": 2025,
  "gdp_vintage": "ONS regional GDP, 2024 (provisional), current prices",
  "jobs_vintage": "BRES 2024 (open access); NI BRES 2024",
  "unemployment_vintage": "Model-based unemployment, Jul 2025-Jun 2026",
  "income_vintage": "ONS regional GDHI, 2024", "house_price_vintage": "UK HPI, 2026-09",
  "nation": { /* same economic shape as a city, for the UK: jobs = BRES (GB) + NISRA (NI); unemployment = APS */ },
  "yields": [{"key": "food", "icon": "y-food", "emoji": "🌾", "label": "Food", "color": "#7fbf3f",
              "unit": "workers|gbp", "industries": ["agriculture"], "description": "..."}],
  "industries": {"agriculture": "Agriculture, forestry & fishing"},
  "gdp_industries": {"...": "..."}
}
```

## lenses.json

Produced by `pipeline/build/lenses.py`.

```jsonc
{
  "vintage": "Mid-2025 population estimates",
  "groups": [{"id": "people", "name": "People"}, {"id": "prosperity", "name": "Prosperity"},
             {"id": "knowledge", "name": "Knowledge"}, {"id": "land", "name": "Land"}],
  "lenses": [{
    "id": "density", "group": "people", "name": "Population", "icon": "pop", "emoji": "👥",
    "unit": "people / km²", "format": "int|gbp|pct|float|minutes|years|category",   // pct values are -1..1 fractions
    "scale": "log|linear", "domain": [1, 2000],   // 2nd-98th percentile of the hex values, computed at build time
    "ramp": ["#..", "..."], "higher_is": "good|bad|neutral",
    "source": "nomis_population", "description": "...",
    "values": [number|null],       // per cell; null on non-UK cells
    "note": "..."                  // optional: a short caveat the legend always shows (why some hexes are blank)
  }]
}
```

Lenses: `density`, `growth` (people); `gdp_per_head`, `income`, `house_price`, `unemployment`, `jobs_ratio`,
`manufacturing_share` (prosperity);
`science_share` (knowledge); `forest`, `farmland`, `moorland`, `developed` (land). Each UK hex is sampled at 7 points;
a local authority's people are spread over the hexes in proportion to its sample points there, and small authorities no
sample hits are added to the hex holding their centre (snapped to the nearest land hex if that is water). Density =
people ÷ the hex's land area; every other local authority lens is the mean of the authorities in the hex, weighted by
those people. A lens with a `note` may have many null hexes for the stated reason (no model-based unemployment in
Northern Ireland); `check` reports those null shares as NOTEs rather than WARNs.

**Categorical lenses** (`"format": "category"`, none in this build): each value is an integer index into `categories`
(or null); `"categories": [{"id", "name", "color", "description"?}]` (≥ 2), `ramp` = the categories' colours in order,
`"scale": "linear"`, `"domain": [0, n - 1]`. `check` enforces all of this.

## resources.json

Optional. Produced by `pipeline/build/resources.py` from DUKES 5.11: the UK's power stations, each type above a size
threshold.

```jsonc
{
  "vintage": "DUKES 5.11, stations operational at the end of May 2026",
  "types": [{"id": "nuclear", "name": "Nuclear power station", "category": "energy", "emoji": "☢️", "icon": "r-nuclear",
             "color": "#e8d44d", "unit": "MW", "description": "...", "source": "dukes_power"}],   // in rank order
  "items": [{"type": "nuclear", "name": "Heysham 2", "x": 400.7, "y": 819.9, "cell": 7031, "value": 1240,
             "detail": "AGR, since 1988, EDF Energy", "state": "NW", "cbsa": "E30000076"}],
  "summary": {"note": "...", "national": {"nuclear": {"count": 5, "value": 5883, "unit": "MW"}},
              "states": {"NW": {"nuclear": {"count": 2, "value": 2300, "unit": "MW"}}}}
}
```

Types: `nuclear`, `pumped_storage`, `offshore_wind`, `gas_plant`, `biomass` (single stations), and `hydro`, `wind`,
`solar` (stations summed per hex, named after the largest, shown where the hex total passes the threshold). Offshore
wind units of one farm (Walney 01..04, Dudgeon BMU 1..4) are merged, and each farm is placed on the nearest UK coast hex
(up to 40 hexes out). `state` is the region abbr of the hex, `cbsa` the TTWA whose footprint holds it, or null.
`summary` totals must equal the items (`check` recomputes them). States' `energy` stays null (only usaciv's Advisors
read it).

## counties.json

One row per local authority on the map (world.json `counties` order), **column-oriented**:

```jsonc
{
  "vintage": "Mid-2025 population estimates",
  "fields": [{"key": "population", "label": "Population", "format": "int", "unit": "people", "higher_is": "neutral",
              "source": "nomis_population", "description": "..."}],    // one entry per column, in column order
  "columns": ["geoid", "name", "state", "population", "land_km2", "density", "gdp", "jobs", "gdp_per_head",
              "unemployment", "growth", "jobs_ratio", "science_share", "manufacturing_share",
              "forest", "crop", "pasture", "developed", "cbsa", "cell"],
  "rows": [["E06000001", "Hartlepool", "NE", 99656, 96.2, 1035.4, 2073000000, 31000, 20802, 0.052, 0.0765, ..., "E30000215", 6356]]
}
```

`rows[i][j]` is column `columns[j]` of local authority i; `fields` describes each column (`fields[j].key == columns[j]`).
`format` is one of the lens formats plus `text` (geoid, name, state, cbsa) and `km2`; `pct` values are **-1..1
fractions**. Metrics are computed exactly as the matching lenses. `land_km2` is the authority's boundary area (BUC
boundaries, so it includes some estuary). Land shares (`forest`, `crop`, `pasture`, `developed`) are the mean of the hex
shares over the authority's sample points, `null` for small authorities no sample hits. `cbsa` is the TTWA holding most
of the authority's residents. `cell` is a representative UK land cell near the authority's centre point.

## infrastructure.json

Optional; produced by `pipeline/build/infrastructure.py` and drawn by `web/js/ext/layers` (loaded eagerly after the
first frame).

```jsonc
{
  "version": 1,
  "vintage": {"roads": "Natural Earth v5.1.2 (1:10m)", "rail": "...", "ports": "DfT port freight statistics, 2025",
              "airports": "CAA airport data 2025; OurAirports positions"},
  "sources": ["natural_earth_roads", "dft_ports", "caa_airports"],
  "rules": {"roads": "...", "rail": "...", "ports": "...", "airports": "..."},   // how each layer was built
  "road_classes": [{"id": "motorway", "name": "Motorway"}, {"id": "major", "name": "Major road"}],
  "rail_tiers": [{"id": "main", "name": "Main line"}, {"id": "secondary", "name": "Secondary line"}],
  "hubs": {"L": "Major airport (20 million+ passengers)", "M": "...", "S": "...", "N": "..."},
  "roads": [[cellA, cellB, class, "A99"]],   // a link between two neighbouring hex centres, with a route name or null
  "rail": [[cellA, cellB, tier]],
  "ports": [{"id": "GBLON", "name": "London", "type": "coastal|inland", "rank": 1, "tons": 56584317,  // metric tonnes
             "group": "Thames and Kent", "year": 2025, "x", "y", "cell", "county", "cbsa", "state"}],
  "airports": [{"id": "LHR", "name": "London Heathrow Airport", "city": "London", "hub": "L", "passengers": 84462273,
                "year": 2025, "x", "y", "cell", "county", "cbsa", "state"}]
}
```

## Other optional files

usaciv's other optional files (`citizens`, `districts`, `trade`, `military`, `wonders`, `disasters`) are **not built**
by ukciv: their sources are American (ACS, BLS QCEW, BTS, DMDC, FEMA). The Advisors extension that reads them
(`web/js/ext/advisors`) is kept in the tree for a later port but is not loaded (`web/js/ext/index.js`); the layers
extension handles their absence. Their contracts are in usaciv's version of this document (the baseline commit).

## sources.json

A list of `{id, title, publisher, homepage, license, description, used_for, vintage, files: [{file, url, retrieved, sha256, bytes}]}`.
`files` lists only files the latest `process()` used (`_files`), or every manifest entry if the source didn't say. A file
saved by `download_prefix()` has a `partial` note in the manifest, and its `sha256`/`bytes` describe the saved part.

## Browser module boundaries (web/js)

* `world.js`: `prepareWorld(world, cities, extras) → w` with `w.grid`, `w.raw`, `w.stateColor[]`, `w.cityByCell: Map<cell, city>`;
  `applyLens(w, lens, band = null)` sets `w.colors`/`w.rgb`; exports `WATER = -1`, `FOREIGN = -2`.
* `camera.js`: `Camera` with `fit()`, `toScreen()`, `toWorld()`, `zoomAt()`, `panBy()`, `centerOn()`, `flyTo(x, y, scale, ms)`,
  `step(dt) → bool stillMoving`, `view()`.
* `render/*`: map drawing and banners. `main.js` owns input, state and wiring. `ui/*` owns DOM panels.
* The `state` object (owned by `main.js`, read by `render/*`): `cities`, `lens` (a lenses.json lens or null = terrain),
  `band` (`[t0, t1]` in normalised lens units 0..1, or null: cells outside are dimmed, see `applyLens`), `hoverCell`,
  `selectedCity` (a city object or null), `selectedState` (a state index, abbr, fips or `{index|abbr|fips}`, or null;
  resolved with `world.js` `stateIndex(w, ref)`), `showResources`.
* `render/snapshot.js`: `renderToCanvas(target, cam, w, state, nation, opts) → {cam, hits}` draws a full frame off-screen
  (share images, OG cards) without touching the on-screen cache. `target` is a canvas, OffscreenCanvas or 2D context;
  `opts`: `banners = true`, `overlay = true`, `dpr = 1`, `fit = "contain"|"cover"|"same"`, or an explicit `scale`, `x`, `y`.

## Browser extension API (window.__app; main.js "extension API", app/api.js)

Extensions live in `web/js/ext/<name>/index.js` and export `install(app)`; `ext/index.js` loads `cityView`, `advisors` and
`layers` (roads, rail, forts, ports, airports, wonders and trade routes). The API:

**Data.**
* `app.data.<name>`: the core files (`world`, `cities`, `states`, `nation`, `lenses`, `resources`, `sources`) are loaded
  before anything runs. Optional files: `undefined` until loaded, `null` when missing (404) or invalid.
* `app.loadData(name) → Promise<data | null>`: loads `data/<name>.json` once (cached promise; later calls return the same
  promise) and sets `app.data[name]`. Emits `"data"` `{name, data}` when it arrives. `infrastructure`, `military`,
  `wonders`, `trade` are requested automatically right after the first frame; `citizens`, `districts`, `disasters` (and
  `counties`) only when something calls `loadData`. `app.loadCounties()` = `app.loadData("counties")`.

**Static map layers** (art that belongs in the cached map, drawn once per cache render):

```js
const off = app.registerStaticLayer({
  id: "roads",                 // unique; registering the same id again replaces the layer
  z: 55,                       // where it draws among the built-in steps (app.layerZ / render/map.js Z)
  draw(ctx, vp, w, o) {},      // required. ctx starts in world km (saved/restored around the call)
  visible() { return on; },    // optional; false = not drawn, not hit-tested (part of the cache key)
  sig() { return "v1"; },      // optional; any string that changes when the art must re-render (cache key)
  minRpx: 6, maxRpx: Infinity, // optional zoom range in hex radius css px (drawn when minRpx <= Rpx < maxRpx)
  hit(xKm, yKm, Rpx) { return item | null; },   // optional hover / click test, pointer in world km
  tooltip(item) { return "<b>html</b>" | {text: "plain"} | null; },  // optional; a string is HTML: escape data yourself
  click(item, ev) { return true; },             // optional; true consumes the click (see below)
  warm(ctx, vp, w, o) {},      // optional; paint sprites for vp's zoom in idle time (stamps may land anywhere)
  snapshot: true,              // default true: drawn into share images too
});
off();   // or app.unregisterStaticLayer("roads" | layer)
```

* `o` = `{Rpx, s, dpr, lod, lens, selectedCity, showResources, snapshot, app, cells, range: {r0, r1, c0, c1},
  world(), screen(), toScreen(x, y) → [css px]}`. `cells` are the visible cell indices; `o.screen()` switches ctx to
  screen css px of the cache canvas (use `o.toScreen`), `o.world()` back. Use sprites (`render/art/sprites.js`
  getSprite/drawSprite) for anything richer than a few paths.
* Built-in z steps: `WATER 10`, `LAND 20` (land tiles), `GRID 30`, `GLYPHS 40` (terrain), `RIVERS_BORDERS 50`, `CITIES 60`
  (city tiles), `FOG 70` (edge mist), `RESOURCES 80` (screen-space icons), `LABELS 90` (state names). A layer with z
  between two steps draws after the lower one; equal to a step = right after it. Suggested slots: 45 terrain
  improvements, **55 roads and rail**, 58 restricted ground / protected land hatching, **65 sites** (ports, airports,
  forts, wonders, plaques), **85 trade routes** (above resources, under state names).
* The cache key includes every layer's id, `visible()` and `sig()`, so toggling or restyling re-renders the cache and
  nothing else does. Errors in `draw`/`hit`/`sig`/... are logged once per layer and the layer is skipped.
* **Performance**: nothing may animate continuously (an idle map draws no frames); keep each layer under ~3 ms per cache
  render at typical zooms (time it with `drawStatic(..., {layers: app.staticLayers(), timings: T})`: it reports
  `layer:<id>`); precompute geometry once (not per draw); cull to `vp`.
* `app.staticLayers()` lists the registered layers; `app.hitLayer(mx, my)` (screen css px) → `{layer: id, item} | null`.

**Hover and click.** The hover tooltip asks the layers (highest z first, only those drawn at the current zoom) after the
city banners: the first non-null `hit()` wins and its `tooltip(item)` is shown (the cell tooltip otherwise). The
`"hover"` event payload is `{cell, city, resource, x, y, layer, item}` (`layer` = id or null). A click builds
`ev = {cell, city, resource, state, x, y, pointerType, layer, item}`; outside a mode the layer's `click(item, ev)` goes
first (true consumes it), then the `"mapclick"` handlers, then the default (select city/state). While a mode is active
(City View, advisors) the `"mapclick"` handlers go first and the layer's `click` only after them.

**Map toggles.** `app.ui.addMapToggle({id, label, icon, get() → bool, set(on), title?, default?}) → remove()`: a switch
in the "Map" menu next to the Resources toggle in the lens dock (one button + a small menu, so it fits phones). `set` is
yours (flip the state your layer's `visible()` reads); main redraws. The hash key `layers` lists the switches that are on
(`#layers=roads,rail,military`, `layers=none`) and is written only while some switch differs from its default; switches
added after load are set from it, and ids whose extension has not loaded yet stay in the URL. `app.ui.mapToggles()` →
`[{id, label, on}]`. `app.ui.setMapToggle(id, on) → bool` switches one from code exactly as the menu would (redraw,
hash), e.g. an advisor's "show roads, rail and forts" button; false if no toggle has that id (yet).

**URL.** Core keys: `lens`, `city` (TTWA code), `state` (region), `at`, plus extension keys (`view`, ...).
* `#state=` accepts an ITL1 code (`TLC`), a short code (`NE`, `ne`) or a region name (`North East`); a link keeps the
  form it was opened with.
* `at=x,y,z`: `x`, `y` = the map-km point at the centre of the screen (rounded), and `z` = **log2(camera scale ÷
  home-fit scale)**, the zoom relative to the "whole country fits" view: `0` = home framing, `1` = twice as close,
  negative = zoomed out past it. It is relative so a link frames the same area on any screen size; it is *not* the
  absolute scale (css px per km) that `app.flyTo(x, y, scale)` and `camera.scale` use. Convert with
  `scale = fitScale × 2^z`. `at` is written only once the user (or an extension) has moved the camera.
* When the hash is written: during a fly-to the link names the **destination** right away (within one 350 ms debounce
  of the flight starting); after a pan or wheel zoom it catches up 350 ms after the camera settles; `app.setMode`
  writes it on the next task. Lens, selection and mode changes push a history entry (Back undoes them); camera moves
  replace the current one. `app.hash.flush()` writes immediately (Share calls it before copying).

**Optional state and debug handles** (not data contracts; don't rely on them from other extensions without asking):
* `state.cityBadges`: an optional `Map<city id, {label, color: "#rrggbb"}>` that `render/banners.js` reads to draw a
  city-type tab on banners that show their yield row. Nothing fills it in this build (usaciv's City View did, from
  districts.json); absent = no tabs.
* `app.cityView.model`: read-only getter on the City View's current model (debugging).
* `app.mapArt = {model, on, layers}`: added by `ext/layers` for debugging. `model` holds `installations`, `ports`,
  `airports`, `wonders`, each item `{data (the json row), cell, x, y}`. The layers' hit items have the shape
  `{kind: "fort"|"range"|"port"|"airport"|"wonder"|"route", data}` (route items: `data.route` with `a`/`b`); the
  advisors rely on that shape for map-to-dashboard links, so keep it.

**Who reads which fields.** The City View reads cities.json (every field above), nation.json `jobs`, `industries`
and `yields`, lenses.json `density`, world.json `pct`, and counties.json `geoid`, `name`, `state`, `population`,
`density` and `gdp_per_head`. Update `web/js/ext/cityView` when renaming one of those.

**Lenses.** Legend ticks print numbers only (plus short units: %, £, min, /km²); a longer `unit` is printed once under
the ticks, so keep `unit` a plain phrase ("adherents per 100 residents"), not part of the number. `lens.note` is shown in the legend; `format: "category"` lenses get a swatch legend (see lenses.json).
