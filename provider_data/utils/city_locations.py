"""Resolve published CDN city labels to GeoNames city/metro centers, offline."""

from functools import cache

from geonamescache import GeonamesCache


@cache
def _gazetteer() -> GeonamesCache:
    return GeonamesCache(min_city_population=500)


@cache
def _country_cities() -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = {}
    for city in _gazetteer().get_cities().values():
        result.setdefault(city["countrycode"], []).append(city)
    return result


def _city_point(city: str, country_code: str, subdivision: str) -> tuple[float, float]:
    if (country_code, city) == ("ZA", "Isando"):
        # GeoNames 994526 is a suburb omitted from geonamescache's city dataset.
        return -26.13955, 28.20934
    gazetteer = _gazetteer()
    candidates = _country_cities().get(country_code, [])
    if country_code == "US" and subdivision:
        state = gazetteer.get_us_states_by_names().get(subdivision)
        state_code = state["code"] if state else subdivision.upper()
        candidates = [
            candidate
            for candidate in candidates
            if candidate["admin1code"] == state_code
        ]
    query = city.casefold()
    matches = [
        candidate
        for candidate in candidates
        if query == candidate["name"].casefold()
        or any(query == alias.casefold() for alias in candidate["alternatenames"])
    ]
    if not matches and any(char.isalnum() for char in city):
        # Published labels may differ only by spaces or punctuation (Mc Rae/McRae).
        def compact_name(value: str) -> str:
            return "".join(char for char in value.casefold() if char.isalnum())

        compact_query = compact_name(city)
        matches = [
            candidate
            for candidate in candidates
            if compact_query == compact_name(candidate["name"])
            or any(
                compact_query == compact_name(alias)
                for alias in candidate["alternatenames"]
            )
        ]
    # Prefer the named city over another place which merely lists it as an alias.
    exact = [c for c in matches if c["name"].casefold() == city.casefold()]
    candidates = exact or matches
    if not candidates:
        raise ValueError(f"Cannot locate {city}, {subdivision}, {country_code}")
    city_record = max(candidates, key=lambda candidate: candidate["population"])
    return city_record["latitude"], city_record["longitude"]


def geocode_city(city: str, country: str, subdivision: str = "") -> dict:
    """Keep the provider label; resolve its city in the specified country/US state.

    Coordinates are representative city centers, not provider facility addresses.
    Dallas/Fort Worth uses the midpoint of its two named city centers.
    """
    gazetteer = _gazetteer()
    countries = gazetteer.get_countries()
    aliases = {
        "US": "US",
        "USA": "US",
        "England": "GB",
        "Kingdom of Saudi Arabia": "SA",
        "Czech Republic": "CZ",
        "Netherlands": "NL",
        "Türkiye": "TR",
        "Hong Kong SAR": "HK",
        "Korea": "KR",
    }
    country_code = aliases.get(country)
    if not country_code:
        if country.upper() in countries:
            country_code = country.upper()
        else:
            record = gazetteer.get_countries_by_names().get(country)
            country_code = record["iso"] if record else None
    if not country_code:
        raise ValueError(f"Cannot locate {city}: unknown country {country}")

    # Resolve specific published labels without matching a different named locality.
    city_aliases = {
        ("HK", "Central District"): "Central",
        ("HK", "Chai Wan"): "Chai Wan Estate",
        ("CN", "Hong Kong SAR"): "Hong Kong",
        ("TW", "Changhua County"): "Changhua",
        ("TW", "Taipei City"): "Taipei",
        ("BE", "St. Ghislain"): "Saint-Ghislain",
        ("FR", "Saint Denis"): "Saint-Denis",
        ("MX", "Querétaro"): "Santiago de Querétaro",
        ("US", "Needham Heights"): "Needham",
    }
    query = city_aliases.get((country_code, city), city)
    if query == "Hong Kong" and country_code == "CN":
        country_code = "HK"
    if city == country == "Bahrain":
        query = countries["BH"]["capital"]

    points = [
        _city_point(part.strip(), country_code, subdivision)
        for part in query.split("/")
    ]
    return {
        "name": city,
        "coordinates": [sum(p[i] for p in points) / len(points) for i in (0, 1)],
        "countryCode": country_code,
    }
