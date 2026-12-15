# ukciv: the United Kingdom as a strategy game, built from real data

A visualizer (not a game) that draws the **real** United Kingdom like a turn-based strategy map. Hex terrain comes
from elevation and land-cover data. Cities have yield banners built from GDP and job counts. There are lenses, a
City View for every travel to work area, and region panels. Every number traces back to a public source in the
in-app **Almanac**.

ukciv is a port of [usaciv](https://karpathy.ai/usaciv/) by Andrej Karpathy (MIT): the same static site and data
pipeline, with UK sources in place of the American ones. Its CORINE and spreadsheet readers come from
[Europe-Civilization](https://github.com/BenEXN/Europe-Civilization) (MIT).

It is a static site: plain ES modules and Canvas 2D, with no framework, no npm and no build step. The data is built
by a small Python pipeline that uses only the standard library, from public downloads that need no API keys.

## What's in it

- **The map.** Painted hex terrain on 6 km hexes: woodland, arable patchwork, moor and heath, Highland mountains,
  bog and marsh, towns. Coasts and lakes are smoothed. There are rivers and region colours. Cities grow from villages
  into skylines across several hexes. All art is drawn in code.
- **Regions.** The 12 ITL1 regions and nations (the nine English regions, Wales, Scotland, Northern Ireland) play the
  part of usaciv's states. Click any land hex to open one.
- **Cities.** The 228 travel to work areas (2011): areas where most residents also work, so each city is a whole
  labour market rather than a council boundary.
- **Yields.** The top bar and the city banners show Food, Production, Gold, Science and Culture. Gold is GDP (ONS
  regional accounts). The others are employee jobs by industry (BRES). Click a yield for a report with leaderboards.
- **Lenses.** Colour every hex by population density, growth, GDP per head, unemployment, jobs per resident,
  science and manufacturing jobs, woodland, farmland, moorland and built-up land. The legend is a histogram you can
  brush, and it states the caveats.
- **City View.** Click a city for its population history, jobs and unemployment, GDP and yields with their ranks,
  jobs by industry against Great Britain's mix, its local authorities, its peers, and its hexes on the map.
- **Sharing and navigation.** Every view has a link (the URL hash holds it), and share images are rendered
  off-screen. Search with `/`; press `?` for keyboard help. Works on phones.

Not ported yet: usaciv's resources (power plants, mines), map layers (roads, rail, ports, forts, wonders, trade
routes), the City View's citizens and districts, and the Advisors. Their code is still in `web/js/ext/advisors` and
`web/js/ext/layers` but is not loaded, since their data sources are American.

## Quick start

You need [uv](https://docs.astral.sh/uv/), which fetches a suitable Python for you (3.11+). Nothing else needs
installing.

```bash
uv run python -m pipeline serve        # http://127.0.0.1:8765
```

The built data (`web/data/`, about 1.5 MB) is included, so that is all it takes to run it. `web/` is a self-contained
static site that you can upload to any static host.

To make a deploy package:

```bash
uv run python -m pipeline package      # → ukciv.zip: one file to upload
```

`ukciv.zip` unzips to a `ukciv/` folder: `web/` without the dev pages, plus `ukciv-source.zip` (this whole project,
minus downloads and caches), which the in-app help links to. Once it has an address, add the social-card tags
(`canonical`, `og:url`, `og:image`) to `web/index.html` and set `SITE_URL` in `web/js/app/share.js`.

To rebuild the data from the original publishers:

```bash
uv run python -m pipeline all          # download (cached) → process → build web/data/*.json → check
```

The first full run downloads about 65 MB into `data/raw/`. Land cover is read straight from a 1.7 GB cloud-optimised
GeoTIFF with HTTP range requests, so only the tiles over the UK are fetched. Later runs reuse the cache.

## How it works

```
pipeline/
  core/       shared plumbing: cached downloads with a provenance manifest (fetch.py), the Source base class,
              projections (geo.py: Albers for the map, LAEA for CORINE, British National Grid), hex grid,
              a COG reader (cog.py), an .xlsx reader (xlsx.py), atomic JSON IO (store.py)
  sources/    one module per data source: fetch() raw files, process() → data/interim/<id>.json
  build/      builders that put the sources onto the hex map → web/data/*.json
  check.py    validates web/data against docs/DATA_CONTRACTS.md and prints a data-quality report
tests/        unittest suite (standard library only)
web/
  js/         main.js (app shell), camera, hex grid (mirrors pipeline/core/hexgrid.py),
              render/ (map layers, banners, off-screen snapshots) and render/art/ (all the tile art),
              ui/ (panels, lenses, Almanac, minimap), app/ (app API, search, sharing, URL state),
              ext/ (extensions: the City View)
  data/       the generated JSON the browser loads
  dev/        the art gallery
docs/         DATA_CONTRACTS.md: the shape of every web/data file, shared by pipeline and browser
```

The flow is always **source → interim → builder → web/data**. Sources know nothing about hexes or the UI; builders
put their data onto the shared 6 km hex grid (an Albers equal-area projection), declare `REQUIRES` and `PRODUCES`,
and run in dependency order. `catalog` writes `sources.json` (the Almanac's bibliography, with the URL, sha256, size
and date of every file). `check` is the gate: every line is PASS, NOTE, WARN or FAIL, and any FAIL exits 1.

The JSON keeps usaciv's field names so the browser code is shared: "states" are regions, "counties" are local
authorities and "cities" are travel to work areas. `docs/DATA_CONTRACTS.md` has the full mapping.

### Commands

```bash
uv run python -m pipeline list                        # sources and builders (in build order)
uv run python -m pipeline fetch [source …]            # download raw files (cached; --force re-downloads)
uv run python -m pipeline process [source …]          # raw → data/interim/<source>.json
uv run python -m pipeline build [builder …]           # interim → web/data; up-to-date builders are skipped
uv run python -m pipeline build cities --deps         # …also run the builders `cities` depends on
uv run python -m pipeline build --force               # rebuild everything
uv run python -m pipeline check                       # validate web/data + data-quality report (exit 1 on FAIL)
uv run python -m pipeline all [--offline]             # fetch + process + build + check
uv run python -m pipeline serve [--port 8765]         # serve web/
uv run python -m pipeline package                     # ukciv.zip: the site to upload, with the source inside
uv run python -m unittest discover -s tests           # tests
```

## Data sources

All are public and none needs an API key. The Almanac (open it from the top bar) lists the exact files, URLs,
checksums and caveats.

| Source | Publisher | Used for |
|---|---|---|
| Open Geography: local authorities (Dec 2024), ITL lookup, travel to work areas (2011) | ONS | Land vs. water, region borders, local authority lookup, city footprints |
| Mid-year population estimates | ONS, NRS, NISRA (via Nomis) | Population, growth, yearly city population |
| Business Register and Employment Survey 2024 | ONS (via Nomis) | Food, Production, Science and Culture yields, jobs by industry |
| Annual Population Survey | ONS (via Nomis) | Unemployment |
| Regional GDP by local authority, 1998 to 2024 | ONS | Gold yield (GDP), GDP per head |
| Local authorities by travel to work area (ad hoc 13386) | ONS | Splitting local authority figures into cities |
| CORINE Land Cover 2018 (EcoDataCube COG) | OpenGeoHub, from Copernicus | Land cover |
| ETOPO1 via ERDDAP | NOAA NCEI | Relief, hill-shading, sea depth |
| Natural Earth 1:10m | Natural Earth | Neighbouring countries, lakes, rivers |

### Reading the map honestly

- **Yields are names given to real figures.** Gold is GDP. Food, Production, Science and Culture are employee job
  counts by industry, counted where the work is done.
- **City figures are partly estimated.** ONS publishes population and GDP for local authorities, not travel to work
  areas, so a city's population and GDP are shared out from the authorities it overlaps by where their residents
  lived in 2019. Jobs and unemployment are published for travel to work areas directly.
- **GDP is counted where the work is done**, so areas that draw commuters in (London, Edinburgh, the City of London
  above all) look richer per resident than their residents are.
- **Northern Ireland has no job yields.** BRES covers Great Britain only, so Northern Ireland's job counts are null,
  and national job totals are Great Britain's.
- **Unemployment is a survey.** ONS withholds the rate where the Annual Population Survey sample is too small, which
  is most smaller areas; they show "–".
- **Missing data stays missing:** it is null, never 0.
- **Positions are schematic.** Each hex is about 94 km² and shows the place it covers.

### Credits and terms

The code is MIT-licensed (see [LICENSE](LICENSE)): usaciv by Andrej Karpathy, with the COG and .xlsx readers from
the europeciv contributors' Europe-Civilization. That licence covers the code only, not the data.

The UK statistics and boundaries are under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/)
(contains public sector information licensed under the OGL; contains OS data © Crown copyright and database right
2024). The land cover is CC BY 4.0 (OpenGeoHub, from Copernicus CORINE Land Cover). ETOPO1 and Natural Earth are
public domain.

The look is inspired by turn-based 4X strategy games, but every glyph, icon and texture here is original and drawn
in code. This project is not affiliated with or endorsed by any game publisher.

## Ideas

- Northern Ireland jobs from NISRA's census of employment, so its cities get job yields.
- Resources: power stations (DUKES), mines and quarries, North Sea fields.
- Map layers: motorways, railways, ports and airports.
- Port the Advisors and the City View's districts.
- Household income (ONS GDHI or ASHE) and house prices (UK HPI) lenses.
