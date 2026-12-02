#!/usr/bin/env -S uv run
import argparse
import sys
from typing import TypedDict

import httpx
from bs4 import BeautifulSoup
from provider_data.utils.city_locations import geocode_city
from utils.base import convert_to_geojson
from utils.http_config import http_request_kwargs
from utils.output import write_geojson_output
from utils.post_data import write_and_post
from utils.skeleton import geojson_skeleton

GOOGLE_CLOUD_CDN_URL = "https://docs.cloud.google.com/cdn/docs/locations"


class ParsedLabel(TypedDict):
    city: str
    state: str
    country: str


def extract_location_labels(html: str) -> list[str]:
    """Read every metro in Google's product-specific list, including opt-in sites."""
    soup = BeautifulSoup(html, "html.parser")
    for footnote in soup.find_all("sup"):
        footnote.decompose()
    heading = soup.find("h2", id="points_of_presence")
    if heading is None:
        raise ValueError("Could not find Google Cloud CDN cache locations section")

    labels = []
    for sibling in heading.next_siblings:
        if sibling.name == "h2":
            break
        if not sibling.name:
            continue
        for item in sibling.find_all("li"):
            label = item.get_text(" ", strip=True).rstrip("*").strip()
            if not label:
                raise ValueError("Empty Google Cloud CDN cache location")
            if label in labels:
                raise ValueError(f"Duplicate Google Cloud CDN location: {label}")
            labels.append(label)
    if not labels:
        raise ValueError("No Google Cloud CDN cache locations found")
    return labels


def parse_label(label: str) -> ParsedLabel:
    """Split a Google Cloud CDN marker label into city, state, and country.

    Supports labels like 'City, Country' and 'City, State, Country'.
    """
    parts = [part.strip() for part in label.split(",")]
    if not all(parts) or len(parts) > 3:
        raise ValueError(f"Malformed Google Cloud CDN location: {label}")
    if len(parts) == 2:
        return {"city": parts[0], "state": "", "country": parts[1]}
    if len(parts) == 3:
        return {"city": parts[0], "state": parts[1], "country": parts[2]}
    return {"city": parts[0], "state": "", "country": parts[0]}


def get_googlecloud_data() -> list[dict]:
    """Fetch the current Cloud CDN metro list and resolve every city center."""

    resp = httpx.get(GOOGLE_CLOUD_CDN_URL, timeout=30, **http_request_kwargs())
    resp.raise_for_status()

    labels = extract_location_labels(resp.text)
    print(f"Found {len(labels)} Cloud CDN metros. Resolving GeoNames city centers.")

    locations = []
    for index, label in enumerate(labels, start=1):
        parsed = parse_label(label)
        print(f"  [{index}/{len(labels)}] {label}")
        locations.append(
            geocode_city(parsed["city"], parsed["country"], parsed["state"])
        )

    return locations


if __name__ == "__main__":
    provider_name = "googlecloud"
    friendly_name = "Google Cloud CDN"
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
        googlecloud_data = get_googlecloud_data()
        geojson = convert_to_geojson(googlecloud_data)
        geojson_data = geojson_skeleton(geojson)
        write_geojson_output(provider_name, geojson_data)

    write_and_post(
        provider_name,
        friendly_name,
        app_type,
        update_dev=args.dev,
        update_prod=args.prod,
    )
