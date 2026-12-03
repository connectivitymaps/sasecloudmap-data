"""Verify Akamai's CDN refresh against the infrastructure map response."""

import json
from pathlib import Path
import runpy
import sys

import httpx
import pytest

from provider_data.utils import post_data

SCRIPT = Path(__file__).resolve().parents[1] / "provider_data/akamai_geojson.py"
MAP_URL = "https://www.akamai.com/site/en.linode-network-map.json"


@pytest.mark.parametrize("flag", ["--refresh", "--dev", "--prod"])
def test_akamai_cli_refresh_and_environment_flags(monkeypatch, tmp_path, flag):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), flag])
    posts = []

    def get(url, **kwargs):
        assert flag == "--refresh"
        assert url == MAP_URL
        return httpx.Response(
            200,
            json={
                "core": [
                    {"name": "Amsterdam", "latitude": "52.368", "longitude": "4.904"}
                ],
                "distributed": [
                    {"name": "Auckland", "latitude": "-36.870", "longitude": "174.770"}
                ],
                "edge": [
                    {"name": "A Coruna", "latitude": "43.37", "longitude": "-8.380"}
                ],
            },
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(
        post_data,
        "write_and_post",
        lambda *args, **kwargs: posts.append((args, kwargs)),
    )

    runpy.run_path(str(SCRIPT), run_name="__main__")

    assert posts == [
        (
            ("akamai", "Akamai", ["cdn"]),
            {"update_dev": flag == "--dev", "update_prod": flag == "--prod"},
        )
    ]
    output = tmp_path / "output/akamai.json"
    if flag == "--refresh":
        assert json.loads(output.read_text()) == {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-8.38, 43.37]},
                    "properties": {"city": "A Coruna"},
                }
            ],
        }
    else:
        assert not output.exists()


@pytest.mark.parametrize(
    ("status", "data", "error"),
    [
        (503, {}, httpx.HTTPStatusError),
        (200, {"core": []}, ValueError),
        (200, {"edge": []}, ValueError),
        (
            200,
            {"edge": [{"name": "A Coruna", "latitude": "91", "longitude": "-8.380"}]},
            ValueError,
        ),
    ],
)
def test_akamai_failed_refresh_preserves_previous_output(
    monkeypatch, tmp_path, status, data, error
):
    monkeypatch.chdir(tmp_path)
    output = tmp_path / "output/akamai.json"
    output.parent.mkdir()
    previous = '{"type":"FeatureCollection","features":[{"existing":true}]}'
    output.write_text(previous)
    monkeypatch.setattr(sys, "argv", [str(SCRIPT), "--refresh"])
    monkeypatch.setattr(
        httpx,
        "get",
        lambda url, **_: httpx.Response(
            status, json=data, request=httpx.Request("GET", url)
        ),
    )

    with pytest.raises(error):
        runpy.run_path(str(SCRIPT), run_name="__main__")

    assert output.read_text() == previous
