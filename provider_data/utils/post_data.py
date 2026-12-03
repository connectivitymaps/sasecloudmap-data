import json
import os
from urllib.parse import urlparse

import httpx
from dotenv import load_dotenv

from provider_data.utils.http_config import http_request_kwargs
from provider_data.utils.output import validate_geojson_output


REQUEST_TIMEOUT = 30.0


def write_and_post(
    provider_name,
    friendly_name,
    app_type,
    update_dev=False,
    update_prod=False,
):
    load_dotenv()
    headers = {
        "auth": os.environ["AUTH"],
        "content-type": "application/json",
        "bms": os.environ["BMS"],
    }
    payload = {}
    payload["friendlyName"] = friendly_name
    payload["appType"] = app_type

    if update_dev:
        with open(f"output/{provider_name}.json") as f:
            payload["data"] = json.load(f)
        validate_geojson_output(provider_name, payload["data"])
    elif update_prod:
        parsed_url = urlparse(os.environ["DEV_HOSTNAME"])
        base_url = f"{parsed_url.scheme}://{parsed_url.netloc}"
        staging_data = httpx.get(
            f"{base_url}/api/{provider_name}",
            headers=headers,
            timeout=REQUEST_TIMEOUT,
            **http_request_kwargs(),
        )
        staging_data.raise_for_status()
        payload["data"] = staging_data.json()

    for target, enabled in (("DEV", update_dev), ("PROD", update_prod)):
        if enabled:
            result = httpx.post(
                f"{os.environ[f'{target}_HOSTNAME']}{provider_name}",
                headers=headers,
                json=payload,
                timeout=REQUEST_TIMEOUT,
                **http_request_kwargs(),
            )
            result.raise_for_status()
            print(f"{target.lower()} update: {result.text}")
