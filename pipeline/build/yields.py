"""The game-concept → real-data mapping, in one place.

Each yield is defined once here and exported to the browser, so the UI and the Almanac always describe exactly what
was computed. Gold is GDP (ONS regional accounts); the other yields count employees by industry where they work
(BRES for Great Britain, NISRA's BRES for Northern Ireland). Industry keys are SIC 2007 sections, named so the browser can label them.
"""

from __future__ import annotations

# SIC 2007 section → (key, label). Keys are what jobs/gdp_by_industry dictionaries use.
INDUSTRIES = {
    "A": ("agriculture", "Agriculture, forestry & fishing"),
    "B": ("mining", "Mining & quarrying"),
    "C": ("manufacturing", "Manufacturing"),
    "D": ("energy", "Electricity, gas & steam"),
    "E": ("water", "Water supply & waste"),
    "F": ("construction", "Construction"),
    "G": ("retail", "Wholesale & retail; motor trades"),
    "H": ("transportation", "Transport & storage"),
    "I": ("accommodation", "Accommodation & food"),
    "J": ("information", "Information & communication"),
    "K": ("finance", "Finance & insurance"),
    "L": ("real_estate", "Real estate"),
    "M": ("professional", "Professional, scientific & technical"),
    "N": ("admin", "Administrative & support"),
    "O": ("public_admin", "Public administration & defence"),
    "P": ("education", "Education"),
    "Q": ("health", "Health & social work"),
    "R": ("arts", "Arts, entertainment & recreation"),
    "S": ("other", "Other services"),
    "T": ("households", "Households as employers"),
    "U": ("extraterritorial", "Extraterritorial organisations"),
}
INDUSTRY_LABELS = {key: label for key, label in INDUSTRIES.values()}

BRES_NOTE = ("counted where they work (BRES, September: ONS for Great Britain, NISRA for Northern Ireland; "
             "open-access figures are rounded)")

YIELDS = [
    {
        "key": "food",
        "icon": "y-food",
        "emoji": "🌾",
        "label": "Food",
        "color": "#7fbf3f",
        "unit": "workers",
        "industries": ["agriculture"],
        "description": f"Employees in agriculture, forestry & fishing (SIC A), {BRES_NOTE}. BRES leaves out most "
        "farmers, who are self-employed.",
    },
    {
        "key": "production",
        "icon": "y-production",
        "emoji": "⚙️",
        "label": "Production",
        "color": "#d9823b",
        "unit": "workers",
        "industries": ["manufacturing", "construction", "mining"],
        "description": f"Employees in manufacturing, construction and mining & quarrying (SIC C, F, B), {BRES_NOTE}.",
    },
    {
        "key": "gold",
        "icon": "y-gold",
        "emoji": "💰",
        "label": "Gold",
        "color": "#f2c94c",
        "unit": "gbp",
        "industries": [],
        "description": "Gross domestic product per year at current market prices, in pounds, counted where the work "
        "is done (ONS regional GDP by local authority). Regions and the UK add up their local authorities. A city "
        "(travel to work area) adds up its local authorities' GDP, each weighted by the share of the authority's "
        "residents who live inside the city's area (ONS mid-2019 small-area estimates): an estimate, since GDP is "
        "not published for travel to work areas.",
    },
    {
        "key": "science",
        "icon": "y-science",
        "emoji": "🔬",
        "label": "Science",
        "color": "#4fa3e0",
        "unit": "workers",
        "industries": ["professional", "information"],
        "description": f"Employees in professional, scientific & technical services and information & communication "
        f"(SIC M, J), {BRES_NOTE}.",
    },
    {
        "key": "culture",
        "icon": "y-culture",
        "emoji": "🎭",
        "label": "Culture",
        "color": "#b07ce0",
        "unit": "workers",
        "industries": ["arts"],
        "description": f"Employees in arts, entertainment & recreation (SIC R), {BRES_NOTE}.",
    },
]


def jobs_of(bres_rec: dict | None) -> dict[str, int | None]:
    """BRES employees per industry key; all None when the area has no BRES row."""
    jobs = (bres_rec or {}).get("jobs") or {}
    return {key: jobs.get(section) for section, (key, _) in INDUSTRIES.items()}


def economy(*, population, bres_rec: dict | None, unemployment, gdp, gdp_year: int, income_per_head=None,
            house_price=None) -> dict:
    """Yields + economic profile in the shape of usaciv's (docs/DATA_CONTRACTS.md), plus the UK's household income
    per head (GDHI) and average house price. usaciv fields the UK sources here do not cover (median incomes, rents,
    home values) are null."""
    jobs = jobs_of(bres_rec)
    yields = {}
    for y in YIELDS:
        if y["key"] == "gold":
            yields["gold"] = gdp
        else:
            vals = [jobs[k] for k in y["industries"]]
            yields[y["key"]] = None if any(v is None for v in vals) else sum(vals)
    return {
        "population": population,
        "yields": yields,
        "jobs": jobs,
        "employed": ((bres_rec or {}).get("jobs") or {}).get("total"),
        "median_income": None,
        "median_rent": None,
        "home_value": None,
        "unemployment": unemployment,
        "rent_burden": None,
        "income_per_head": None if income_per_head is None else round(income_per_head),
        "house_price": None if house_price is None else round(house_price),
        "gdp": gdp,
        "gdp_year": gdp_year,
        "gdp_by_industry": None,
        "gdp_undisclosed": None,
        "gdp_estimated": None,
    }


def growth(series: dict | None, years: list[int]) -> float | None:
    """Population change from the first to the last of `years`, as a fraction; None without both ends."""
    if not series:
        return None
    a, b = series.get(str(years[0])), series.get(str(years[-1]))
    if not a or b is None:
        return None
    g = b / a - 1
    return round(g, 4) if abs(g) <= 0.25 else None
