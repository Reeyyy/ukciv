from ..core.geo import bbox_intersects, geojson_lines, geojson_rings, load_geojson
from ..core.source import Source, SourceInfo

# Pinned to a release tag so the content (and sha256) cannot change under the same URL.
TAG = "v5.1.2"
BASE = f"https://raw.githubusercontent.com/nvkelso/natural-earth-vector/{TAG}/geojson"
BBOX = (-14.0, 47.5, 6.0, 63.0)  # lon/lat window around the British Isles and the map margin


class NaturalEarth(Source):
    info = SourceInfo(
        id="natural_earth",
        title="Natural Earth 1:10m (countries, lakes, rivers)",
        publisher="Natural Earth",
        homepage="https://www.naturalearthdata.com/",
        license="Public domain",
        description="Neighbouring land (Ireland, the Isle of Man, the Channel Islands, France, Belgium, the Netherlands, Norway; shown fogged), lakes, and rivers (the global set plus its European supplement). "
        f"Files are pinned to the natural-earth-vector release {TAG}.",
        used_for=["Foreign land (Ireland, the Isle of Man, the Channel Islands, the Continent)", "Lakes", "Rivers"],
    )

    FILES = ["ne_10m_admin_0_countries", "ne_10m_lakes", "ne_10m_lakes_europe", "ne_10m_rivers_lake_centerlines",
             "ne_10m_rivers_europe"]

    def _path(self, name):
        return f"{TAG}/{name}.geojson"

    def fetch(self, force=False):
        for name in self.FILES:
            self.download(f"{BASE}/{name}.geojson", self._path(name), force=force)

    def _features(self, name):
        return load_geojson(self.raw_dir / self._path(name))

    def process(self):
        # Every country but the UK with land in the window (Ireland, the Isle of Man and the Channel Islands, which
        # are Crown Dependencies rather than part of the UK, and the Continent), keeping only its rings there, so
        # foreign coasts inside the map are land rather than sea.
        countries = []
        for f in self._features("ne_10m_admin_0_countries"):
            if f["properties"].get("ADM0_A3") == "GBR":
                continue
            rings = [r for r in geojson_rings(f["geometry"]) if bbox_intersects(r, BBOX)]
            if rings:
                countries.append({"name": f["properties"]["ADMIN"], "rings": rings})
        lakes = []
        for f in self._features("ne_10m_lakes") + self._features("ne_10m_lakes_europe"):
            rings = geojson_rings(f["geometry"])
            if rings and bbox_intersects(rings[0], BBOX):
                lakes.append({"name": f["properties"].get("name"), "rings": rings})
        rivers = []
        for f in self._features("ne_10m_rivers_lake_centerlines") + self._features("ne_10m_rivers_europe"):
            p = f["properties"]
            for line in geojson_lines(f["geometry"]):
                if bbox_intersects(line, BBOX):
                    rivers.append(
                        {"name": p.get("name"), "rank": int(p.get("scalerank") or 10), "featurecla": p.get("featurecla"), "line": line}
                    )
        return {
            "vintage": f"Natural Earth {TAG} (1:10m)",
            "_files": [self._path(n) for n in self.FILES],
            "countries": countries,
            "lakes": lakes,
            "rivers": rivers,
        }
