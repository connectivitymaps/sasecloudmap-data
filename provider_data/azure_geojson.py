#!/usr/bin/env -S uv run
import argparse
import re
import sys
from typing import TypedDict

import httpx
from bs4 import BeautifulSoup

from provider_data.utils.base import convert_to_geojson
from provider_data.utils.city_locations import geocode_city
from provider_data.utils.http_config import http_request_kwargs
from provider_data.utils.output import write_geojson_output
from provider_data.utils.post_data import write_and_post
from provider_data.utils.skeleton import geojson_skeleton

AZURE_FRONT_DOOR_URL = (
    "https://learn.microsoft.com/en-us/azure/frontdoor/edge-locations-by-region"
)
AZURE_ABBREVIATIONS_URL = (
    "https://learn.microsoft.com/en-us/azure/frontdoor/edge-locations-by-abbreviation"
)


class PopRow(TypedDict):
    region: str
    city: str
    state: str
    country: str


def strip_pop_count(entry: str) -> str:
    """Remove trailing POP count annotations such as '(2)' or 'Japan(2)'."""
    return re.sub(r"\s*\(\d+\)\s*$", "", entry).strip()


def parse_location(label: str) -> tuple[str, str, str]:
    """Split an Azure Front Door location label into (city, state, country).

    Supports 'City', 'City, Country', and 'City, State, Country'.
    """
    parts = [part.strip() for part in label.split(",")]
    if not all(parts) or len(parts) > 3:
        raise ValueError(f"Malformed Azure Front Door location: {label}")
    if len(parts) == 1:
        return parts[0], "", parts[0]
    if len(parts) == 2:
        return parts[0], "", parts[1]
    return parts[0], parts[1], parts[2]


def _find_pop_table(soup: BeautifulSoup, section_id: str):
    heading = soup.find("h2", id=section_id)
    if heading is None:
        raise ValueError(f"Could not find Azure Front Door section: {section_id}")

    for sibling in heading.next_siblings:
        if sibling.name == "h2":
            break
        if sibling.name == "table":
            return sibling
        if sibling.name:
            nested_table = sibling.find("table")
            if nested_table is not None:
                return nested_table
    raise ValueError(f"Could not find Azure Front Door table: {section_id}")


def extract_pop_rows(html: str) -> list[PopRow]:
    """Parse public Azure Front Door POP cities from the documentation HTML.

    Excludes the separate Azure Government edge locations table.
    """
    soup = BeautifulSoup(html, "html.parser")
    for footnote in soup.find_all("sup"):
        footnote.decompose()

    table = _find_pop_table(soup, "microsoft-pop-locations")
    tbody = table.find("tbody") or table

    rows: list[PopRow] = []
    seen_labels: set[str] = set()
    for tr in tbody.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 2:
            continue

        region = cells[0].get_text(" ", strip=True)
        raw_lines = cells[1].get_text(separator="\n", strip=True).split("\n")
        region_rows = 0
        for line in raw_lines:
            cleaned = strip_pop_count(line)
            if not cleaned:
                continue
            if cleaned in seen_labels:
                raise ValueError(f"Duplicate Azure Front Door location: {cleaned}")
            seen_labels.add(cleaned)

            city, state, country = parse_location(cleaned)
            rows.append(
                {
                    "region": region,
                    "city": city,
                    "state": state,
                    "country": country,
                }
            )
            region_rows += 1

        if region_rows == 0:
            raise ValueError(f"No Azure Front Door POP cities found for {region}")

    if not rows:
        raise ValueError("No Azure Front Door POP cities found")
    return rows


def extract_abbreviation_rows(html: str) -> list[PopRow]:
    """Include newer public POP cities missing from Microsoft's metro table."""
    table = _find_pop_table(BeautifulSoup(html, "html.parser"), "pop-locations")
    rows = []
    for tr in table.find_all("tr"):
        cells = tr.find_all("td")
        if not cells:
            continue
        if len(cells) != 3:
            raise ValueError("Malformed Azure Front Door abbreviation row")
        city, state, country = parse_location(cells[1].get_text(" ", strip=True))
        rows.append(
            {
                "region": cells[2].get_text(" ", strip=True),
                "city": city,
                "state": state,
                "country": country,
            }
        )
    if not rows:
        raise ValueError("No Azure Front Door abbreviation locations found")
    return rows


def get_azure_data() -> list[dict]:
    """Resolve both official city lists, retaining one marker per city point."""
    rows = []
    for url, extract in (
        (AZURE_FRONT_DOOR_URL, extract_pop_rows),
        (AZURE_ABBREVIATIONS_URL, extract_abbreviation_rows),
    ):
        resp = httpx.get(url, timeout=30, **http_request_kwargs())
        resp.raise_for_status()
        source_rows = extract(resp.text)
        print(f"Found {len(source_rows)} source rows at {url}")
        rows.extend(source_rows)

    locations = []
    seen_points = set()
    for index, row in enumerate(rows, start=1):
        parts = [row["city"]]
        if row["state"]:
            parts.append(row["state"])
        if row["country"] != row["city"]:
            parts.append(row["country"])
        print(f"  [{index}/{len(rows)}] {', '.join(parts)}")
        location = geocode_city(row["city"], row["country"], row["state"])
        point = tuple(location["coordinates"])
        if point not in seen_points:
            seen_points.add(point)
            locations.append(location)

    print(f"Done. Resolved {len(rows)} source rows to {len(locations)} city markers.")
    return locations


if __name__ == "__main__":
    provider_name = "azure"
    friendly_name = "Azure Front Door"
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
        azure_data = get_azure_data()
        geojson = convert_to_geojson(azure_data)
        geojson_data = geojson_skeleton(geojson)
        write_geojson_output(provider_name, geojson_data)

    if args.dev or args.prod:
        write_and_post(
            provider_name,
            friendly_name,
            app_type,
            update_dev=args.dev,
            update_prod=args.prod,
        )
