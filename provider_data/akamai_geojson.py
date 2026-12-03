#!/usr/bin/env -S uv run
import argparse
import sys

import httpx

from provider_data.utils.base import convert_to_geojson
from provider_data.utils.http_config import http_request_kwargs
from provider_data.utils.output import write_geojson_output
from provider_data.utils.post_data import write_and_post
from provider_data.utils.skeleton import geojson_skeleton

AKAMAI_MAP_URL = "https://www.akamai.com/site/en.linode-network-map.json"
# Akamai denies requests with the default HTTPX user agent.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/27.2 Safari/605.1.15"
)


def get_akamai_data() -> list[dict]:
    response = httpx.get(
        AKAMAI_MAP_URL,
        headers={"User-Agent": USER_AGENT},
        timeout=30,
        **http_request_kwargs(),
    )
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or not isinstance(data.get("edge"), list):
        raise ValueError("Akamai infrastructure map is missing its edge locations list")

    locations = []
    for index, row in enumerate(data["edge"], start=1):
        try:
            name = row["name"].strip()
            latitude, longitude = row["latitude"], row["longitude"]
            if isinstance(latitude, bool) or isinstance(longitude, bool):
                raise ValueError("Boolean coordinates")
            latitude, longitude = float(latitude), float(longitude)
        except (
            AttributeError,
            KeyError,
            TypeError,
            ValueError,
            OverflowError,
        ) as error:
            raise ValueError(f"Invalid Akamai edge location {index}") from error
        if not (name and -90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError(f"Invalid Akamai edge location {index}")
        locations.append({"name": name, "coordinates": [latitude, longitude]})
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
        print(f"Wrote {len(locations)} Akamai Edge PoP locations.")

    write_and_post(
        provider_name,
        friendly_name,
        app_type,
        update_dev=args.dev,
        update_prod=args.prod,
    )
