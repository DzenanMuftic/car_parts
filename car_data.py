"""
Car data for the AutoHub Parts assistant.

SILUX_CARS  – full car picker data extracted live from silux.hr
              structure: { "Brand": { "Model": { "year_range": silux_id } } }

BOSNIA_POPULAR – most common cars on the Bosnian market, ordered by popularity
FUEL_TYPES     – supported fuel types
COMMON_PARTS   – frequently searched parts
"""

import json, os

# ---------------------------------------------------------------------------
# silux.hr car picker data  (extracted from their homepage JS bundle)
# ---------------------------------------------------------------------------
_SILUX_JSON = os.path.join(os.path.dirname(__file__), "silux_cars.json")

def _load_silux() -> dict:
    if os.path.exists(_SILUX_JSON):
        with open(_SILUX_JSON, encoding="utf-8") as f:
            return json.load(f)
    return {}

SILUX_CARS: dict = _load_silux()

# Convenience: flat brand list (sorted, stripped)
SILUX_BRANDS: list[str] = sorted(b.strip() for b in SILUX_CARS)


def get_silux_models(brand: str) -> dict:
    """Return { model: { year_range: id } } for the given brand."""
    for key in SILUX_CARS:
        if key.strip().lower() == brand.strip().lower():
            return SILUX_CARS[key]
    return {}


def get_silux_years(brand: str, model: str) -> dict:
    """Return { year_range: silux_id } for the given brand+model."""
    models = get_silux_models(brand)
    for key in models:
        if key.strip().lower() == model.strip().lower():
            return models[key]
    return {}


def get_silux_id(brand: str, model: str, year_range: str) -> int | None:
    """Return the numeric silux car-ID for brand / model / year_range."""
    years = get_silux_years(brand, model)
    for key, vid in years.items():
        if key.strip().lower() == year_range.strip().lower():
            return vid
    return None


# ---------------------------------------------------------------------------
# Bosnia-market popular cars
# Each entry: { brand, model, years (list), default_fuel }
# ---------------------------------------------------------------------------
BOSNIA_POPULAR: list[dict] = [
    # ── Volkswagen ──────────────────────────────────────────────────────────
    {"brand": "Volkswagen", "model": "Golf",    "years": list(range(1991, 2026)), "default_fuel": "diesel"},
    {"brand": "Volkswagen", "model": "Passat",  "years": list(range(1993, 2026)), "default_fuel": "diesel"},
    {"brand": "Volkswagen", "model": "Polo",    "years": list(range(1994, 2026)), "default_fuel": "petrol"},
    {"brand": "Volkswagen", "model": "Tiguan",  "years": list(range(2008, 2026)), "default_fuel": "diesel"},
    {"brand": "Volkswagen", "model": "Caddy",   "years": list(range(2004, 2026)), "default_fuel": "diesel"},
    # ── Opel ────────────────────────────────────────────────────────────────
    {"brand": "Opel", "model": "Astra",    "years": list(range(1991, 2024)), "default_fuel": "diesel"},
    {"brand": "Opel", "model": "Corsa",    "years": list(range(1993, 2024)), "default_fuel": "petrol"},
    {"brand": "Opel", "model": "Vectra",   "years": list(range(1988, 2009)), "default_fuel": "petrol"},
    {"brand": "Opel", "model": "Zafira",   "years": list(range(1999, 2020)), "default_fuel": "diesel"},
    {"brand": "Opel", "model": "Insignia", "years": list(range(2008, 2023)), "default_fuel": "diesel"},
    # ── BMW ─────────────────────────────────────────────────────────────────
    {"brand": "BMW", "model": "3 Series", "years": list(range(1990, 2026)), "default_fuel": "diesel"},
    {"brand": "BMW", "model": "5 Series", "years": list(range(1988, 2026)), "default_fuel": "diesel"},
    {"brand": "BMW", "model": "1 Series", "years": list(range(2004, 2026)), "default_fuel": "diesel"},
    {"brand": "BMW", "model": "X5",       "years": list(range(1999, 2026)), "default_fuel": "diesel"},
    {"brand": "BMW", "model": "X3",       "years": list(range(2003, 2026)), "default_fuel": "diesel"},
    # ── Mercedes-Benz ───────────────────────────────────────────────────────
    {"brand": "Mercedes-Benz", "model": "C-Class", "years": list(range(1993, 2026)), "default_fuel": "diesel"},
    {"brand": "Mercedes-Benz", "model": "E-Class", "years": list(range(1993, 2026)), "default_fuel": "diesel"},
    {"brand": "Mercedes-Benz", "model": "A-Class", "years": list(range(1997, 2026)), "default_fuel": "petrol"},
    {"brand": "Mercedes-Benz", "model": "Sprinter","years": list(range(1995, 2026)), "default_fuel": "diesel"},
    {"brand": "Mercedes-Benz", "model": "Vito",    "years": list(range(1996, 2026)), "default_fuel": "diesel"},
    # ── Audi ────────────────────────────────────────────────────────────────
    {"brand": "Audi", "model": "A4",  "years": list(range(1994, 2026)), "default_fuel": "diesel"},
    {"brand": "Audi", "model": "A6",  "years": list(range(1994, 2026)), "default_fuel": "diesel"},
    {"brand": "Audi", "model": "A3",  "years": list(range(1996, 2026)), "default_fuel": "diesel"},
    {"brand": "Audi", "model": "Q5",  "years": list(range(2008, 2026)), "default_fuel": "diesel"},
    {"brand": "Audi", "model": "A5",  "years": list(range(2007, 2026)), "default_fuel": "diesel"},
    # ── Škoda ───────────────────────────────────────────────────────────────
    {"brand": "Škoda", "model": "Octavia", "years": list(range(1996, 2026)), "default_fuel": "diesel"},
    {"brand": "Škoda", "model": "Fabia",   "years": list(range(1999, 2026)), "default_fuel": "petrol"},
    {"brand": "Škoda", "model": "Superb",  "years": list(range(2001, 2026)), "default_fuel": "diesel"},
    {"brand": "Škoda", "model": "Rapid",   "years": list(range(2012, 2022)), "default_fuel": "petrol"},
    # ── Renault ─────────────────────────────────────────────────────────────
    {"brand": "Renault", "model": "Clio",   "years": list(range(1990, 2026)), "default_fuel": "petrol"},
    {"brand": "Renault", "model": "Megane", "years": list(range(1995, 2026)), "default_fuel": "diesel"},
    {"brand": "Renault", "model": "Laguna", "years": list(range(1994, 2016)), "default_fuel": "diesel"},
    {"brand": "Renault", "model": "Kadjar", "years": list(range(2015, 2023)), "default_fuel": "diesel"},
    # ── Peugeot ─────────────────────────────────────────────────────────────
    {"brand": "Peugeot", "model": "206",  "years": list(range(1998, 2013)), "default_fuel": "petrol"},
    {"brand": "Peugeot", "model": "307",  "years": list(range(2001, 2009)), "default_fuel": "diesel"},
    {"brand": "Peugeot", "model": "308",  "years": list(range(2007, 2026)), "default_fuel": "diesel"},
    {"brand": "Peugeot", "model": "3008", "years": list(range(2009, 2026)), "default_fuel": "diesel"},
    # ── Toyota ──────────────────────────────────────────────────────────────
    {"brand": "Toyota", "model": "Corolla", "years": list(range(1992, 2026)), "default_fuel": "petrol"},
    {"brand": "Toyota", "model": "Yaris",   "years": list(range(1999, 2026)), "default_fuel": "petrol"},
    {"brand": "Toyota", "model": "RAV4",    "years": list(range(1994, 2026)), "default_fuel": "diesel"},
    {"brand": "Toyota", "model": "Avensis", "years": list(range(1997, 2019)), "default_fuel": "diesel"},
    # ── Ford ────────────────────────────────────────────────────────────────
    {"brand": "Ford", "model": "Focus",   "years": list(range(1998, 2026)), "default_fuel": "diesel"},
    {"brand": "Ford", "model": "Mondeo",  "years": list(range(1993, 2022)), "default_fuel": "diesel"},
    {"brand": "Ford", "model": "Fiesta",  "years": list(range(1989, 2023)), "default_fuel": "petrol"},
    {"brand": "Ford", "model": "Transit", "years": list(range(1994, 2026)), "default_fuel": "diesel"},
    # ── Fiat ────────────────────────────────────────────────────────────────
    {"brand": "Fiat", "model": "Punto",  "years": list(range(1993, 2018)), "default_fuel": "petrol"},
    {"brand": "Fiat", "model": "Bravo",  "years": list(range(1995, 2015)), "default_fuel": "diesel"},
    {"brand": "Fiat", "model": "Doblo",  "years": list(range(2000, 2026)), "default_fuel": "diesel"},
    # ── Seat ────────────────────────────────────────────────────────────────
    {"brand": "Seat", "model": "Leon",  "years": list(range(1999, 2026)), "default_fuel": "diesel"},
    {"brand": "Seat", "model": "Ibiza", "years": list(range(1993, 2026)), "default_fuel": "petrol"},
    # ── Hyundai ─────────────────────────────────────────────────────────────
    {"brand": "Hyundai", "model": "i30",    "years": list(range(2007, 2026)), "default_fuel": "diesel"},
    {"brand": "Hyundai", "model": "Tucson", "years": list(range(2004, 2026)), "default_fuel": "diesel"},
    {"brand": "Hyundai", "model": "i20",    "years": list(range(2008, 2026)), "default_fuel": "petrol"},
    # ── Kia ─────────────────────────────────────────────────────────────────
    {"brand": "Kia", "model": "Ceed",     "years": list(range(2006, 2026)), "default_fuel": "diesel"},
    {"brand": "Kia", "model": "Sportage", "years": list(range(1993, 2026)), "default_fuel": "diesel"},
    # ── Volvo ───────────────────────────────────────────────────────────────
    {"brand": "Volvo", "model": "XC90", "years": list(range(2002, 2026)), "default_fuel": "diesel"},
    {"brand": "Volvo", "model": "XC60", "years": list(range(2008, 2026)), "default_fuel": "diesel"},
    {"brand": "Volvo", "model": "V70",  "years": list(range(1996, 2016)), "default_fuel": "diesel"},
    {"brand": "Volvo", "model": "S60",  "years": list(range(2000, 2026)), "default_fuel": "diesel"},
    # ── Citroën ─────────────────────────────────────────────────────────────
    {"brand": "Citroën", "model": "C3",         "years": list(range(2002, 2026)), "default_fuel": "petrol"},
    {"brand": "Citroën", "model": "C4",         "years": list(range(2004, 2026)), "default_fuel": "diesel"},
    {"brand": "Citroën", "model": "Berlingo",   "years": list(range(1996, 2026)), "default_fuel": "diesel"},
    {"brand": "Citroën", "model": "C5 Aircross","years": list(range(2017, 2026)), "default_fuel": "diesel"},
    # ── Mazda ───────────────────────────────────────────────────────────────
    {"brand": "Mazda", "model": "Mazda3", "years": list(range(2003, 2026)), "default_fuel": "diesel"},
    {"brand": "Mazda", "model": "Mazda6", "years": list(range(2002, 2026)), "default_fuel": "diesel"},
    {"brand": "Mazda", "model": "CX-5",   "years": list(range(2011, 2026)), "default_fuel": "diesel"},
    # ── Nissan ──────────────────────────────────────────────────────────────
    {"brand": "Nissan ", "model": "Qashqai", "years": list(range(2006, 2026)), "default_fuel": "diesel"},
    {"brand": "Nissan ", "model": "Note",    "years": list(range(2005, 2022)), "default_fuel": "petrol"},
    {"brand": "Nissan ", "model": "Micra",   "years": list(range(1992, 2023)), "default_fuel": "petrol"},
    # ── Honda ───────────────────────────────────────────────────────────────
    {"brand": "Honda", "model": "Civic",  "years": list(range(1992, 2026)), "default_fuel": "petrol"},
    {"brand": "Honda", "model": "CR-V",   "years": list(range(1997, 2026)), "default_fuel": "diesel"},
    {"brand": "Honda", "model": "Jazz",   "years": list(range(2001, 2026)), "default_fuel": "petrol"},
    # ── Dacia ───────────────────────────────────────────────────────────────
    {"brand": "Dacia", "model": "Duster",  "years": list(range(2010, 2026)), "default_fuel": "diesel"},
    {"brand": "Dacia", "model": "Sandero", "years": list(range(2008, 2026)), "default_fuel": "petrol"},
    {"brand": "Dacia", "model": "Logan",   "years": list(range(2004, 2026)), "default_fuel": "diesel"},
    # ── Mitsubishi ──────────────────────────────────────────────────────────
    {"brand": "Mitsubishi", "model": "Outlander",    "years": list(range(2001, 2026)), "default_fuel": "diesel"},
    {"brand": "Mitsubishi", "model": "Eclipse Cross","years": list(range(2017, 2026)), "default_fuel": "petrol"},
    {"brand": "Mitsubishi", "model": "L200",         "years": list(range(1986, 2026)), "default_fuel": "diesel"},
    # ── Subaru ──────────────────────────────────────────────────────────────
    {"brand": "Subaru", "model": "Forester", "years": list(range(1997, 2026)), "default_fuel": "petrol"},
    {"brand": "Subaru", "model": "Outback",  "years": list(range(1994, 2026)), "default_fuel": "diesel"},
    # ── Lada ────────────────────────────────────────────────────────────────
    {"brand": "Lada", "model": "Niva",  "years": list(range(1977, 2022)), "default_fuel": "petrol"},
    {"brand": "Lada", "model": "2107",  "years": list(range(1982, 2012)), "default_fuel": "petrol"},
    {"brand": "Lada", "model": "Granta","years": list(range(2011, 2026)), "default_fuel": "petrol"},
    # ── Zastava ─────────────────────────────────────────────────────────────
    {"brand": "Zastava", "model": "Yugo",   "years": list(range(1980, 2009)), "default_fuel": "petrol"},
    {"brand": "Zastava", "model": "10",     "years": list(range(1971, 2009)), "default_fuel": "petrol"},
    {"brand": "Zastava", "model": "Florida","years": list(range(1988, 2009)), "default_fuel": "petrol"},
]


def get_popular_brands() -> list[str]:
    """Unique brand list preserving Bosnia-market popularity order."""
    seen, out = set(), []
    for car in BOSNIA_POPULAR:
        b = car["brand"]
        if b not in seen:
            seen.add(b)
            out.append(b)
    return out


def get_popular_models(brand: str) -> list[str]:
    """Return models for a brand from the Bosnia popular list."""
    return [c["model"] for c in BOSNIA_POPULAR if c["brand"].strip().lower() == brand.strip().lower()]


def get_popular_years(brand: str, model: str) -> list[int]:
    """Return year list for a brand+model combination."""
    for c in BOSNIA_POPULAR:
        if c["brand"].strip().lower() == brand.strip().lower() and \
           c["model"].strip().lower() == model.strip().lower():
            return sorted(c["years"], reverse=True)
    return list(range(2024, 1989, -1))


# ---------------------------------------------------------------------------
# Legacy compat (used by old car_data references in the codebase)
# ---------------------------------------------------------------------------
CAR_DATA: dict[str, list[str]] = {}
for _c in BOSNIA_POPULAR:
    _b = _c["brand"].strip()
    if _b not in CAR_DATA:
        CAR_DATA[_b] = []
    if _c["model"] not in CAR_DATA[_b]:
        CAR_DATA[_b].append(_c["model"])

POPULAR_BRANDS: list[str] = get_popular_brands()

FUEL_TYPES = [
    {"value": "diesel",   "label": "Diesel",   "icon": "🛢️"},
    {"value": "petrol",   "label": "Petrol",   "icon": "⛽"},
    {"value": "gasoline", "label": "Gasoline", "icon": "⛽"},
    {"value": "electric", "label": "Electric", "icon": "⚡"},
    {"value": "hybrid",   "label": "Hybrid",   "icon": "🔋"},
    {"value": "lpg",      "label": "LPG",       "icon": "🔵"},
]

COMMON_PARTS = [
    "Turbina / Turbocharger", "Alternator", "Starter motor",
    "Brake pads", "Brake discs", "Brake caliper",
    "Water pump", "Oil pump", "Fuel pump",
    "Timing belt kit", "Timing chain", "Tensioner",
    "Radiator", "Thermostat", "Cooling fan",
    "Air filter", "Oil filter", "Fuel filter",
    "Shock absorber", "Strut", "Control arm",
    "CV joint", "Driveshaft", "Wheel bearing",
    "Clutch kit", "Flywheel", "Gearbox",
    "Oxygen sensor", "MAF sensor", "Crankshaft sensor",
    "Injector", "EGR valve", "DPF filter",
    "Power steering pump", "Steering rack",
    "Headlight", "Taillight", "Fog light",
]
