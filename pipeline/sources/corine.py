"""Land cover in CORINE's 44 classes, 2018, for the United Kingdom.

Read from OpenGeoHub's EU land-cover map (30 m, EPSG:3035), a cloud-optimised GeoTIFF of 1.7 GB, by ranged requests
for the tiles over the UK only, keeping one 30 m pixel every 240 m (nearest neighbour: the file's own overviews average
class numbers, which mixes up categories). Approach and class table adapted from BenEXN/Europe-Civilization (MIT).
"""

from __future__ import annotations

import concurrent.futures
import json
import os
import re
import struct
import urllib.request

from ..core.cog import decode_tile, read_levels
from ..core.fetch import USER_AGENT, record
from ..core.geo import LambertAzimuthalEllipsoid
from ..core.paths import INTERIM
from ..core.source import Source, SourceInfo

YEAR = 2018
URL = (f"https://s3.ecodatacube.eu/arco/lcv_landcover.hcl_lucas.corine.eml_f_30m_0..0cm_{YEAR}0101_{YEAR}1231"
       "_eumap_epsg3035_v0.2.tif")
SLD_URL = "https://s3.ecodatacube.eu/arco/lcv_landcover.hcl_lucas.corine.eml_f_30m_0..0cm_eumap_epsg3035_v0.2.sld"
HEAD = 524288  # the IFDs and their tile tables sit in the first bytes
STEP = 8  # keep one 30 m pixel in 8 along each axis: a 240 m sample
SAMPLE = "uk_sample.bin"
SAMPLE_META = "uk_sample.json"
RASTER = "corine_uk.bin"  # in data/interim/: one byte per pixel, rows top to bottom
LONLAT_WINDOW = (-8.7, 49.8, 2.0, 61.0)  # the UK (Northern Ireland to East Anglia, the Scillies to Shetland)

# CLC level-3 class → (English name, NLCD-like group code the world builder uses).
# NLCD-like codes: 11 water, 12 ice, 21 green urban, 22/23/24 built-up, 31 barren, 41/42/43 forest, 52 scrub and heath,
# 71 grassland, 81 pasture, 82 crops, 95 wetland.
CLASSES = {
    111: ("Continuous urban fabric", 24), 112: ("Discontinuous urban fabric", 22),
    121: ("Industrial or commercial units", 23), 122: ("Road and rail networks", 23), 123: ("Port areas", 23),
    124: ("Airports", 23), 131: ("Mineral extraction sites", 31), 132: ("Dump sites", 23),
    133: ("Construction sites", 23), 141: ("Green urban areas", 21), 142: ("Sport and leisure facilities", 21),
    211: ("Non-irrigated arable land", 82), 212: ("Permanently irrigated land", 82), 213: ("Rice fields", 82),
    221: ("Vineyards", 82), 222: ("Fruit trees and berry plantations", 82), 223: ("Olive groves", 82),
    231: ("Pastures", 81), 241: ("Annual crops associated with permanent crops", 82),
    242: ("Complex cultivation patterns", 81), 243: ("Agriculture with significant natural vegetation", 81),
    244: ("Agro-forestry areas", 81), 311: ("Broad-leaved forest", 41), 312: ("Coniferous forest", 42),
    313: ("Mixed forest", 43), 321: ("Natural grasslands", 71), 322: ("Moors and heathland", 52),
    323: ("Sclerophyllous vegetation", 52), 324: ("Transitional woodland-shrub", 52),
    331: ("Beaches, dunes, sands", 31), 332: ("Bare rocks", 31), 333: ("Sparsely vegetated areas", 71),
    334: ("Burnt areas", 52), 335: ("Glaciers and perpetual snow", 12), 411: ("Inland marshes", 95),
    412: ("Peat bogs", 95), 421: ("Salt marshes", 95), 422: ("Salines", 95), 423: ("Intertidal flats", 95),
    511: ("Water courses", 11), 512: ("Water bodies", 11), 521: ("Coastal lagoons", 11), 522: ("Estuaries", 11),
    523: ("Sea and ocean", 11),
}


def _window_3035() -> tuple[float, float, float, float]:
    """EPSG:3035 bounding box (x0, y0, x1, y1) of LONLAT_WINDOW, from points along its edges."""
    laea = LambertAzimuthalEllipsoid()
    lon0, lat0, lon1, lat1 = LONLAT_WINDOW
    pts = []
    for k in range(21):
        t = k / 20
        lon, lat = lon0 + t * (lon1 - lon0), lat0 + t * (lat1 - lat0)
        pts += [laea(lon, lat0), laea(lon, lat1), laea(lon0, lat), laea(lon1, lat)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


class Corine(Source):
    info = SourceInfo(
        id="corine",
        title=f"Land cover {YEAR}, CORINE nomenclature (OpenGeoHub EcoDataCube)",
        publisher="OpenGeoHub Foundation (Geo-harmonizer project), from CORINE Land Cover (Copernicus) and LUCAS (Eurostat)",
        homepage="https://ecodatacube.eu/",
        license="CC BY 4.0",
        description=f"A {YEAR} land-cover map of Europe in the 44 classes of CORINE Land Cover, predicted at 30 m by "
        "machine learning on Landsat imagery, trained on CORINE and on the LUCAS survey points (Witjes et al., 2022). "
        "Only the tiles over the UK are read, keeping one 30 m pixel every 240 m. Each hex's biome (forest, moor and "
        "heath, grassland, pasture, cropland, wetland, town) and its land shares come from the points inside it.",
        used_for=["Hex land cover (biomes)", "Shares of forest, cropland, pasture, built-up land"],
    )

    def _reader(self):
        """read(offset, n) over the cached head of the file and, when the full-resolution IFD was written at the
        end of the file, its cached tail."""
        head = (self.raw_dir / "head.bin").read_bytes()
        tail_start = struct.unpack("<Q", head[8:16])[0]
        tail_path = self.raw_dir / "tail.bin"
        tail = tail_path.read_bytes() if tail_path.exists() else b""

        def read(off, n):
            if off + n <= len(head):
                return head[off:off + n]
            if tail and tail_start <= off and off + n <= tail_start + len(tail):
                return tail[off - tail_start:off - tail_start + n]
            raise LookupError(f"bytes {off}-{off + n} are not cached")
        return read

    def fetch(self, force=False):
        self.download(URL, "head.bin", force=force, headers={"Range": f"bytes=0-{HEAD - 1}"}, expect_binary=True)
        head = (self.raw_dir / "head.bin").read_bytes()
        if head[:4] != b"II+\x00":
            raise ValueError("the land-cover file is not a little-endian BigTIFF")
        tail_start = struct.unpack("<Q", head[8:16])[0]
        if tail_start >= HEAD:  # the full-resolution IFD sits at the end of the file
            self.download(URL, "tail.bin", force=force, headers={"Range": f"bytes={tail_start}-"}, expect_binary=True)
        self.download(SLD_URL, "legend.sld", force=force)
        if (self.raw_dir / SAMPLE).exists() and not force:
            return
        if self.offline:
            raise RuntimeError("corine: the UK sample is not cached and --offline")
        self._sample_uk()

    def _sample_uk(self):
        full = read_levels(self._reader())[0]
        sx, sy = full.scale[0], full.scale[1]
        left, top = full.tie[3], full.tie[4]
        x0, y0, x1, y1 = _window_3035()
        tw, th = full.tile_w, full.tile_h
        c0, c1 = int((x0 - left) / sx) // tw, int((x1 - left) / sx) // tw
        r0, r1 = int((top - y1) / sy) // th, int((top - y0) / sy) // th
        cols, rows = (c1 - c0 + 1) * tw // STEP, (r1 - r0 + 1) * th // STEP
        per = tw // STEP
        out = bytearray(cols * rows)

        def fetch_row(tr):
            ids = [tr * full.tiles_across + tc for tc in range(c0, c1 + 1)]
            spans = [(full.offsets[t], full.counts[t]) for t in ids if full.counts[t]]
            if not spans:
                return tr, b"", 0
            start = min(o for o, _ in spans)
            end = max(o + n for o, n in spans)
            req = urllib.request.Request(URL, headers={"User-Agent": USER_AGENT, "Range": f"bytes={start}-{end - 1}"})
            for attempt in range(4):
                try:
                    with urllib.request.urlopen(req, timeout=300) as r:
                        return tr, r.read(), start
                except OSError:
                    if attempt == 3:
                        raise
            return tr, b"", 0

        done = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            for tr, data, start in pool.map(fetch_row, range(r0, r1 + 1)):
                for tc in range(c0, c1 + 1):
                    t = tr * full.tiles_across + tc
                    off, n = full.offsets[t], full.counts[t]
                    if not n:
                        continue
                    tile = decode_tile(full, data[off - start:off - start + n])
                    for i in range(per):
                        gy = (tr - r0) * per + i
                        src = (i * STEP + STEP // 2) * tw
                        row = tile[src:src + tw][STEP // 2::STEP]
                        gx = (tc - c0) * per
                        out[gy * cols + gx:gy * cols + gx + per] = row[:per]
                done += 1
                if done % 10 == 0:
                    print(f"    {done}/{r1 - r0 + 1} rows of tiles", flush=True)
        tmp = self.raw_dir / f".{SAMPLE}.tmp"
        tmp.write_bytes(bytes(out))
        os.replace(tmp, self.raw_dir / SAMPLE)
        meta = {"cols": cols, "rows": rows, "pixel_m": sx * STEP,
                "x0": left + c0 * tw * sx, "y0": top - r0 * th * sy}  # outer edges of the sampled block
        (self.raw_dir / SAMPLE_META).write_text(json.dumps(meta))
        record(self.id, SAMPLE, URL, f"built here: one 30 m pixel every {sx * STEP:.0f} m over the UK, "
                                     "read from the file's full-resolution tiles")
        record(self.id, SAMPLE_META, URL, "extent of the sample above")

    def process(self):
        meta = json.loads((self.raw_dir / SAMPLE_META).read_text())
        values = {}
        for q, label in re.findall(r'quantity="(\d+)" label="([^"]+)"', (self.raw_dir / "legend.sld").read_text()):
            code = int(label.split(" - ")[1])
            if code in CLASSES:
                values[int(q)] = code
        raster = (self.raw_dir / SAMPLE).read_bytes()
        INTERIM.mkdir(parents=True, exist_ok=True)
        tmp = INTERIM / f".{RASTER}.{os.getpid()}.tmp"
        tmp.write_bytes(raster)
        os.replace(tmp, INTERIM / RASTER)
        counts = {}
        for v in raster[::97]:
            counts[v] = counts.get(v, 0) + 1
        print(f"    {meta['cols']}×{meta['rows']} pixels of {meta['pixel_m']:.0f} m; commonest values: "
              f"{sorted(counts.items(), key=lambda t: -t[1])[:8]}")
        return {
            "vintage": f"OpenGeoHub EU land cover {YEAR} (CORINE classes), 30 m map sampled every {meta['pixel_m']:.0f} m",
            "_files": ["head.bin", "legend.sld", SAMPLE, SAMPLE_META]
            + (["tail.bin"] if (self.raw_dir / "tail.bin").exists() else []),
            "raster": RASTER,
            "crs": "EPSG:3035",
            "cols": meta["cols"], "rows": meta["rows"], "pixel": meta["pixel_m"],
            # outer left and top edges of the sample (EPSG:3035 metres); pixel (c, r) is the 30 m value near the
            # centre of the block [x0 + c·pixel, x0 + (c+1)·pixel) × (y0 − (r+1)·pixel, y0 − r·pixel]
            "x0": meta["x0"], "y0": meta["y0"],
            "values": {str(v): code for v, code in values.items()},
            "classes": {str(code): name for code, (name, _) in CLASSES.items()},
            "nlcd": {str(code): nlcd for code, (_, nlcd) in CLASSES.items()},
        }
