"""Shared lookups over the UK statistics interims, so cities, regions, lenses and counties combine them the same way.

* Jobs: BRES (Nomis) covers Great Britain; NISRA's BRES covers Northern Ireland. `job_areas()` merges the two and adds
  a United Kingdom record (Great Britain + Northern Ireland).
* Unemployment: the model-based estimate exists for every authority in Great Britain; the direct survey estimate (APS)
  for regions, countries, the UK and some travel to work areas.
* Splitting local authority figures into travel to work areas: see `Split`.
"""

from __future__ import annotations

from ..core.store import load_interim
from ..sources.uk_stats import NI_CODE, SECTIONS

UK_CODE = "K02000001"
GB_CODE = "K03000001"

# House price index codes that differ from the map's local authority codes (Barnsley and Sheffield got new codes in
# the 2021 boundary change that the index uses).
HPI_ALIAS = {"E08000016": "E08000038", "E08000019": "E08000039"}


def job_areas() -> dict[str, dict]:
    """GSS code → {"name", "jobs": {section: employees, "total": employees}}, for Great Britain (BRES), Northern
    Ireland (NISRA) and the UK (their sum)."""
    gb = load_interim("nomis_bres")["areas"]
    ni = load_interim("nisra_bres")["areas"]
    out = {**gb, **ni}
    if GB_CODE in gb and NI_CODE in ni:
        jobs = {}
        for k in [*SECTIONS, "total"]:
            a, b = gb[GB_CODE]["jobs"].get(k), ni[NI_CODE]["jobs"].get(k)
            jobs[k] = None if a is None or b is None else a + b
        out[UK_CODE] = {"name": "United Kingdom", "jobs": jobs}
    return out


def house_price(prices: dict, code: str):
    return prices.get(code, prices.get(HPI_ALIAS.get(code)))


RATE_MIN_COVER = 0.95  # a rate or average may leave out authorities holding up to 5% of the area's residents


class Split:
    """Turns local authority figures into a travel to work area's, using `parts` = [(authority, share of its
    residents who live in the TTWA)] (ONS ad hoc 13386). Totals return None if any part lacks a value; rates and
    averages leave out parts without one when the rest hold at least RATE_MIN_COVER of the area's residents
    (`residents_of(la)` = the authority's population), else return None."""

    def __init__(self, parts: list[tuple[str, float]], residents_of=None):
        self.parts = parts
        self.residents_of = residents_of

    def total(self, value_of):
        """Σ value × share: for counts (people, £, jobs)."""
        acc = 0.0
        for la, share in self.parts:
            v = value_of(la)
            if v is None:
                return None
            acc += v * share
        return acc

    def ratio(self, num_of, den_of):
        """Σ num × share ÷ Σ den × share over the parts that have both: for rates whose parts are counts
        (unemployed ÷ economically active)."""
        have = [(la, s) for la, s in self.parts if num_of(la) is not None and den_of(la) is not None]
        if len(have) < len(self.parts):
            if self.residents_of is None:
                return None
            people = lambda parts: sum((self.residents_of(la) or 0) * s for la, s in parts)
            everyone = people(self.parts)
            if not everyone or people(have) / everyone < RATE_MIN_COVER:
                return None
        num = sum(num_of(la) * s for la, s in have)
        den = sum(den_of(la) * s for la, s in have)
        return num / den if den else None

    def mean(self, value_of, weight_of):
        """Mean of value weighted by weight × share: for averages (house prices, weighted by residents)."""
        return self.ratio(lambda la: None if value_of(la) is None or weight_of(la) is None
                          else value_of(la) * weight_of(la), weight_of)
