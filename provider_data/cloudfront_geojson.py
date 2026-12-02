#!/usr/bin/env -S uv run
import argparse
import re
import sys
from typing import TypedDict

import httpx
from bs4 import BeautifulSoup
from bs4.element import NavigableString
from utils.base import convert_to_geojson
from provider_data.utils.city_locations import geocode_city
from utils.http_config import http_request_kwargs
from utils.output import write_geojson_output
from utils.post_data import write_and_post
from utils.skeleton import geojson_skeleton

AWS_CLOUDFRONT_URL = (
    "https://aws.amazon.com/cloudfront/features/#points-of-presence-pops"
)


class PopRow(TypedDict):
    region: str
    country: str
    city: str


def split_cities(cities_text: str) -> list[str]:
    """Split a comma-separated city list and strip counts from each entry."""
    parts = []
    for entry in cities_text.split(","):
        entry = re.sub(r"\s*(?:\(\d+\)|\d+\))\s*$", "", entry)
        entry = entry.strip()
        if entry:
            parts.append(entry)
    return parts


def parse_city_name(entry: str) -> str | None:
    """Return a cleaned city name, or None if empty."""
    entry = entry.strip().rstrip(",")
    if not entry:
        return None
    return entry


def split_malformed_country_block(
    country: str, cities_text: str
) -> list[tuple[str, str]]:
    """Handle malformed/concatenated country blocks like 'LisbonRomania: Bucharest (3)'.

    Returns a list of (country, cities_text) tuples.
    """
    pattern = re.compile(r"([A-Z][a-z\s]{1,30}):\s*")
    matches = list(pattern.finditer(cities_text))
    if not matches:
        return [(country, cities_text)]

    results = []
    if matches[0].start() > 0:
        results.append((country, cities_text[: matches[0].start()]))

    for index, match in enumerate(matches):
        new_country = match.group(1).strip()
        start = match.end()
        end = (
            matches[index + 1].start() if index + 1 < len(matches) else len(cities_text)
        )
        results.append((new_country, cities_text[start:end]))

    return results


def text_after_bold(paragraph) -> str:
    """Return all text in the paragraph after the first <b> tag."""
    bold = paragraph.find("b")
    if bold is None:
        return ""

    parts = []
    sibling = bold.next_sibling
    while sibling:
        if isinstance(sibling, NavigableString):
            parts.append(str(sibling))
        else:
            parts.append(sibling.get_text(" "))
        sibling = sibling.next_sibling
    return "".join(parts).strip()


def extract_pop_rows(html: str) -> list[PopRow]:
    """Parse AWS CloudFront PoP cities from the page HTML."""
    soup = BeautifulSoup(html, "html.parser")
    for footnote in soup.find_all("sup"):
        footnote.decompose()
    section = soup.find("div", id="points-of-presence-pops")
    if section is None:
        raise ValueError("Could not find AWS Points of Presence section")

    body_div = section.find("div", {"data-rg-n": "BodyText"})
    if body_div is None:
        raise ValueError("Could not find AWS PoP body text container")

    rows = []
    current_region = ""
    regions = {
        "North America",
        "South America",
        "Europe",
        "Middle East",
        "Africa",
        "Asia-Pacific",
    }

    for paragraph in body_div.find_all("p", recursive=False):
        text = paragraph.get_text(" ", strip=True)
        if not text or text == "\u00a0":
            continue

        if text.startswith("Embedded Points of Presence"):
            break

        bold = paragraph.find("b")
        if bold is None:
            raise ValueError(f"Unrecognized CloudFront PoP paragraph: {text}")

        bold_text = bold.get_text(strip=True)
        after_bold = text_after_bold(paragraph).lstrip(":").strip()

        region_name = bold_text.rstrip(":").strip()
        if region_name in regions and not after_bold:
            current_region = region_name
            continue

        country = bold_text.rstrip(":").strip()

        if country in {"Hong Kong", "Singapore"} and (
            not after_bold or re.fullmatch(r"\(\d+\)", after_bold)
        ):
            city = parse_city_name(country)
            if city:
                rows.append(
                    {
                        "region": current_region,
                        "country": country,
                        "city": city,
                    }
                )
            continue

        blocks = split_malformed_country_block(country, after_bold)
        for block_country, block_cities in blocks:
            cities = split_cities(block_cities)
            if not cities:
                raise ValueError(f"No CloudFront PoP cities found for {block_country}")
            for entry in cities:
                city = parse_city_name(entry)
                if city:
                    rows.append(
                        {
                            "region": current_region,
                            "country": block_country,
                            "city": city,
                        }
                    )
    if not rows:
        raise ValueError("No CloudFront PoP cities found")
    return rows


def get_cloudfront_data() -> list[dict]:
    """Fetch AWS CloudFront PoP data and return location records."""

    resp = httpx.get(AWS_CLOUDFRONT_URL, **http_request_kwargs())
    resp.raise_for_status()

    rows = extract_pop_rows(resp.text)
    print(f"Found {len(rows)} standard PoP cities. Resolving GeoNames city centers.")

    locations = []
    for index, row in enumerate(rows, start=1):
        print(f"  [{index}/{len(rows)}] {row['city']}, {row['country']}")
        location = geocode_city(row["city"], row["country"])
        locations.append(location)

    print(f"Done. Geocoded {len(locations)}/{len(rows)} PoPs.")
    return locations


if __name__ == "__main__":
    provider_name = "cloudfront"
    friendly_name = "AWS CloudFront"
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
        cloudfront_data = get_cloudfront_data()
        geojson = convert_to_geojson(cloudfront_data)
        geojson_data = geojson_skeleton(geojson)
        write_geojson_output(provider_name, geojson_data)

    write_and_post(
        provider_name,
        friendly_name,
        app_type,
        update_dev=args.dev,
        update_prod=args.prod,
    )
