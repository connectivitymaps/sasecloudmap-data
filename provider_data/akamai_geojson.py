#!/usr/bin/env -S uv run
import argparse
import csv
from hashlib import sha256
from ipaddress import ip_network
import json
from pathlib import Path
import sys
import time

import httpx

from provider_data.utils.base import convert_to_geojson
from provider_data.utils.city_locations import geocode_city
from provider_data.utils.geocoding import nominatim_get
from provider_data.utils.http_config import http_request_kwargs
from provider_data.utils.output import write_geojson_output
from provider_data.utils.post_data import write_and_post
from provider_data.utils.skeleton import geojson_skeleton

AKAMAI_GEOFEED_URL = "https://ipgeo.akamai.com/akamai-geofeed.csv"
# The feed retains these legacy subdivision codes; Nominatim uses newer codes.
SUBDIVISION_ALIASES = {
    "GB-EN": "GB-ENG",
    "GB-SC": "GB-SCT",
    "IN-CT": "IN-CG",
    "IN-OR": "IN-OD",
    "IN-TG": "IN-TS",
    "MX-DIF": "MX-CMX",
    "UA-KV": "UA-30",
}


def extract_locations(source: str) -> list[tuple[str, str, str]]:
    """Deduplicate RFC 8805 rows by country, subdivision, and published city."""
    lines = (
        line
        for line in source.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
    locations = {}
    missing_city = 0
    for row in csv.reader(lines, strict=True):
        if len(row) != 5:
            raise ValueError(f"Invalid Akamai geofeed row: {row}")
        prefix, country, subdivision, city, _ = [value.strip() for value in row]
        ip_network(prefix)
        if (
            len(country) != 2
            or not country.isascii()
            or not country.isalpha()
            or not country.isupper()
        ):
            raise ValueError(f"Invalid Akamai country: {country}")
        if subdivision and (
            not subdivision.startswith(f"{country}-")
            or not subdivision.removeprefix(f"{country}-").isalnum()
        ):
            raise ValueError(f"Invalid Akamai subdivision: {subdivision}")
        if not city:
            missing_city += 1
            continue
        locations[(country, subdivision, city)] = None
    print(f"Akamai: {missing_city} prefixes without a city are not mapped.")
    if not locations:
        raise ValueError("No named locations in Akamai geofeed")
    return list(locations)


def geocode_location(country: str, subdivision: str, city: str) -> dict:
    """Use GeoNames where it can constrain the state, then check Nominatim results."""
    state = subdivision.removeprefix(f"{country}-")
    if country == "US" or not subdivision:
        try:
            return geocode_city(city, country, state)
        except ValueError:
            pass

    cache_key = sha256(json.dumps([country, subdivision, city]).encode()).hexdigest()
    if subdivision and country != "US":
        # Older cached non-US results did not validate the subdivision.
        cache_key = f"subdivision-{cache_key}"
    cache_path = Path(".cache/akamai-geocoding") / f"{cache_key}.json"
    if cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    query_city = (
        "100 Mile House"
        if (country, city) == ("CA", "One Hundred Mile House")
        else city
    )
    queries = [query_city]
    if state:
        queries.insert(0, f"{query_city}, {state}")
    for query in queries:
        try:
            response = nominatim_get(
                "https://nominatim.openstreetmap.org/search",
                params={
                    "q": query,
                    "countrycodes": country.lower(),
                    "format": "jsonv2",
                    "addressdetails": 1,
                    "limit": 5,
                },
                timeout=30,
                **http_request_kwargs(),
            )
            response.raise_for_status()
            for result in response.json():
                address = result.get("address") or {}
                if address.get("country_code", "").upper() != country:
                    continue
                codes = {
                    value
                    for key, value in address.items()
                    if key.startswith("ISO3166-2")
                }
                expected_codes = {
                    subdivision,
                    SUBDIVISION_ALIASES.get(subdivision, subdivision),
                }
                if subdivision and not codes.intersection(expected_codes):
                    continue
                latitude, longitude = float(result["lat"]), float(result["lon"])
                if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
                    raise ValueError(
                        f"Invalid coordinates for {city}, {subdivision}, {country}"
                    )
                location = {
                    "name": city,
                    "coordinates": [latitude, longitude],
                    "countryCode": country,
                }
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                temp_path = cache_path.with_suffix(".tmp")
                temp_path.write_text(json.dumps(location), encoding="utf-8")
                temp_path.replace(cache_path)
                return location
        finally:
            time.sleep(1)
    raise ValueError(f"Cannot locate {city}, {subdivision}, {country}")


def get_akamai_data() -> list[dict]:
    response = httpx.get(AKAMAI_GEOFEED_URL, timeout=30, **http_request_kwargs())
    response.raise_for_status()
    for line in response.text.splitlines():
        if line.startswith("# Publication date:"):
            print(line.removeprefix("# "))
    rows = extract_locations(response.text)
    locations = []
    for index, (country, subdivision, city) in enumerate(rows, start=1):
        print(f"[{index}/{len(rows)}] {city}, {subdivision or country}", flush=True)
        locations.append(geocode_location(country, subdivision, city))
    return locations


if __name__ == "__main__":
    provider_name = "akamai"
    friendly_name = "Akamai"
    app_type = ["cdn"]

    parser = argparse.ArgumentParser(
        description="Update dev, prod or both environments."
    )
    parser.add_argument("--refresh", action="store_true", help="refresh from source")
    parser.add_argument("--dev", action="store_true", help="Update dev environment")
    parser.add_argument("--prod", action="store_true", help="Update prod environment")
    if len(sys.argv) == 1:
        parser.print_help(sys.stderr)
        sys.exit(1)
    args = parser.parse_args()

    if args.refresh:
        locations = get_akamai_data()
        write_geojson_output(
            provider_name, geojson_skeleton(convert_to_geojson(locations))
        )
        print(f"Wrote {len(locations)} Akamai geofeed locations.")

    write_and_post(
        provider_name,
        friendly_name,
        app_type,
        update_dev=args.dev,
        update_prod=args.prod,
    )
