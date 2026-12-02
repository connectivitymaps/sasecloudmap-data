"""Map Akamai's maintained geofeed without counting IP prefixes as locations."""

import json
from hashlib import sha256
from pathlib import Path
import runpy
import sys

import httpx
import pytest

from provider_data.utils.base import convert_to_geojson


@pytest.fixture(autouse=True)
def isolated_geocoding_cache(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)


def test_akamai_csv_deduplicates_places_and_preserves_state_and_quoted_city(capsys):
    from provider_data.akamai_geojson import extract_locations

    source = """# Publication date: Mon Nov 30 2026
192.0.2.0/25,US,US-VA,Ashburn,
192.0.2.128/25,US,US-VA, Ashburn ,
2001:db8::/48,US,US-GA,Ashburn,
198.51.100.0/25,US,US-DC,"Washington, D.C.",
198.51.100.128/25,DE,,,\n"""

    assert extract_locations(source) == [
        ("US", "US-VA", "Ashburn"),
        ("US", "US-GA", "Ashburn"),
        ("US", "US-DC", "Washington, D.C."),
    ]
    assert "1 prefixes without a city" in capsys.readouterr().out


@pytest.mark.parametrize(
    "source",
    [
        "# temporarily empty\n",
        "192.0.2.0/24,US,,,\n",
        "<html>Access Denied</html>",
        "192.0.2.0/24,US,US-VA,Ashburn\n",
        "not-a-prefix,US,US-VA,Ashburn,\n",
        "192.0.2.0/24,USA,US-VA,Ashburn,\n",
        "192.0.2.0/24,U1,U1-VA,Ashburn,\n",
        "192.0.2.0/24,US,CA-BC,Ashburn,\n",
        "192.0.2.0/24,US,US-,Ashburn,\n",
    ],
)
def test_akamai_rejects_empty_or_malformed_feeds(source):
    from provider_data.akamai_geojson import extract_locations

    with pytest.raises(ValueError):
        extract_locations(source)


def test_akamai_resolves_same_city_in_different_states():
    from provider_data.akamai_geojson import geocode_location

    features = convert_to_geojson(
        [
            geocode_location("US", "US-VA", "Ashburn"),
            geocode_location("US", "US-GA", "Ashburn"),
        ]
    )

    assert features[0]["properties"] == {"city": "Ashburn", "countryCode": "US"}
    assert features[0]["geometry"]["coordinates"] == pytest.approx(
        [-77.49, 39.04], abs=0.1
    )
    assert features[1]["geometry"]["coordinates"] == pytest.approx(
        [-83.65, 31.71], abs=0.1
    )


def test_akamai_resolves_country_and_city_despite_legacy_non_us_subdivision(
    monkeypatch,
):
    from provider_data import akamai_geojson

    monkeypatch.setattr(
        akamai_geojson,
        "nominatim_get",
        lambda url, **k: httpx.Response(
            200,
            json=[
                {
                    "lat": "51.5074",
                    "lon": "-0.1278",
                    "address": {"country_code": "gb", "ISO3166-2-lvl3": "GB-ENG"},
                }
            ],
            request=httpx.Request("GET", url),
        ),
    )
    monkeypatch.setattr(akamai_geojson.time, "sleep", lambda _: None)
    location = akamai_geojson.geocode_location("GB", "GB-EN", "London")

    assert location["countryCode"] == "GB"
    assert location["coordinates"] == pytest.approx([51.51, -0.13], abs=0.1)


@pytest.mark.parametrize(
    ("country", "subdivision", "city", "coordinates"),
    [
        ("CA", "CA-BC", "Fraser", [59.715, -135.049]),
        ("ID", "ID-JK", "Ancol", [-6.125215, 106.8362474]),
    ],
)
def test_akamai_does_not_use_offline_city_in_wrong_subdivision(
    monkeypatch, country, subdivision, city, coordinates
):
    from provider_data import akamai_geojson

    monkeypatch.setattr(
        akamai_geojson,
        "nominatim_get",
        lambda url, **k: httpx.Response(
            200,
            json=[
                {
                    "lat": str(coordinates[0]),
                    "lon": str(coordinates[1]),
                    "address": {
                        "country_code": country.lower(),
                        "ISO3166-2-lvl4": subdivision,
                    },
                }
            ],
            request=httpx.Request("GET", url),
        ),
    )
    monkeypatch.setattr(akamai_geojson.time, "sleep", lambda _: None)

    assert (
        akamai_geojson.geocode_location(country, subdivision, city)["coordinates"]
        == coordinates
    )


def test_akamai_ignores_old_non_us_cache_without_subdivision_validation(monkeypatch):
    from provider_data import akamai_geojson

    old_key = sha256(json.dumps(["ID", "ID-JK", "Ancol"]).encode()).hexdigest()
    old_cache = Path(".cache/akamai-geocoding") / f"{old_key}.json"
    old_cache.parent.mkdir(parents=True)
    old_cache.write_text(
        json.dumps(
            {"name": "Ancol", "countryCode": "ID", "coordinates": [-7.4599, 107.9856]}
        )
    )
    monkeypatch.setattr(
        akamai_geojson,
        "nominatim_get",
        lambda url, **k: httpx.Response(
            200,
            json=[
                {
                    "lat": "-6.125215",
                    "lon": "106.8362474",
                    "address": {"country_code": "id", "ISO3166-2-lvl4": "ID-JK"},
                }
            ],
            request=httpx.Request("GET", url),
        ),
    )
    monkeypatch.setattr(akamai_geojson.time, "sleep", lambda _: None)

    assert akamai_geojson.geocode_location("ID", "ID-JK", "Ancol")["coordinates"] == [
        -6.125215,
        106.8362474,
    ]


def test_akamai_rejects_non_us_result_in_wrong_subdivision(monkeypatch):
    from provider_data import akamai_geojson

    monkeypatch.setattr(
        akamai_geojson,
        "nominatim_get",
        lambda url, **k: httpx.Response(
            200,
            json=[
                {
                    "lat": "-7.4599",
                    "lon": "107.9856",
                    "address": {"country_code": "id", "ISO3166-2-lvl4": "ID-JB"},
                }
            ],
            request=httpx.Request("GET", url),
        ),
    )
    monkeypatch.setattr(akamai_geojson.time, "sleep", lambda _: None)

    with pytest.raises(ValueError, match="Cannot locate"):
        akamai_geojson.geocode_location("ID", "ID-JK", "Ancol")


@pytest.mark.parametrize(
    ("country", "subdivision", "city", "coordinates"),
    [
        ("BR", "BR-DF", "Brasilia", [-15.79, -47.88]),
        ("IN", "IN-MP", "Bihar", [21.67418, 76.38168]),
        ("CA", "CA-BC", "One Hundred Mile House", [51.64279, -121.29569]),
        ("IN", "IN-OR", "Bhubaneshwar", [20.2603, 85.83945]),
    ],
)
def test_akamai_geocodes_feed_name_and_code_variants(
    monkeypatch, country, subdivision, city, coordinates
):
    from provider_data import akamai_geojson

    def get(url, **kwargs):
        query = kwargs["params"]["q"]
        target = (
            "100 Mile House, BC"
            if country == "CA"
            else f"{city}, {subdivision.split('-')[1]}"
        )
        code = "IN-OD" if subdivision == "IN-OR" else subdivision
        results = (
            []
            if query != target
            else [
                {
                    "lat": str(coordinates[0]),
                    "lon": str(coordinates[1]),
                    "address": {
                        "country_code": country.lower(),
                        "ISO3166-2-lvl4": code,
                    },
                }
            ]
        )
        return httpx.Response(200, json=results, request=httpx.Request("GET", url))

    monkeypatch.setattr(akamai_geojson, "nominatim_get", get)
    monkeypatch.setattr(akamai_geojson.time, "sleep", lambda _: None)

    location = akamai_geojson.geocode_location(country, subdivision, city)
    assert location == {
        "name": city,
        "coordinates": coordinates,
        "countryCode": country,
    }


def nominatim_response(country="us", subdivision="US-CA"):
    return {
        "lat": "38.5284",
        "lon": "-123.1035",
        "address": {"country_code": country, "ISO3166-2-lvl4": subdivision},
    }


def test_akamai_geocodes_small_places_with_country_and_state_guards(monkeypatch):
    from provider_data import akamai_geojson

    calls = []
    delays = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        return httpx.Response(
            200,
            json=[
                nominatim_response(country="ca", subdivision="CA-BC"),
                nominatim_response(subdivision="US-VA"),
                nominatim_response(),
            ],
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(akamai_geojson, "nominatim_get", get)
    monkeypatch.setattr(akamai_geojson.time, "sleep", delays.append)

    assert akamai_geojson.geocode_location("US", "US-CA", "Cazadero") == {
        "name": "Cazadero",
        "coordinates": [38.5284, -123.1035],
        "countryCode": "US",
    }
    assert calls[0][1]["params"]["countrycodes"] == "us"
    assert akamai_geojson.geocode_location("US", "US-CA", "Cazadero")[
        "coordinates"
    ] == [38.5284, -123.1035]
    assert len(calls) == 1
    assert delays == [1]


def test_akamai_resolves_non_us_districts_without_treating_iso_suffix_as_a_place(
    monkeypatch,
):
    from provider_data import akamai_geojson

    def get(url, **kwargs):
        # Isando is indexed as a station, not an inhabited settlement.
        results = (
            []
            if kwargs["params"].get("featureType") or kwargs["params"]["q"] != "Isando"
            else [nominatim_response(country="za", subdivision="ZA-GP")]
        )
        return httpx.Response(200, json=results, request=httpx.Request("GET", url))

    monkeypatch.setattr(akamai_geojson, "nominatim_get", get)
    monkeypatch.setattr(akamai_geojson.time, "sleep", lambda _: None)

    assert akamai_geojson.geocode_location("ZA", "ZA-GP", "Isando")["name"] == "Isando"


@pytest.mark.parametrize("results", [[], [nominatim_response(subdivision="US-VA")]])
def test_akamai_fails_on_unresolved_or_wrong_state_instead_of_skipping(
    monkeypatch, results
):
    from provider_data import akamai_geojson

    monkeypatch.setattr(
        akamai_geojson,
        "nominatim_get",
        lambda url, **_: httpx.Response(
            200, json=results, request=httpx.Request("GET", url)
        ),
    )
    monkeypatch.setattr(akamai_geojson.time, "sleep", lambda _: None)

    with pytest.raises(ValueError, match="Cannot locate"):
        akamai_geojson.geocode_location("US", "US-CA", "Cazadero")


@pytest.mark.parametrize("flag", ["--refresh", "--dev", "--prod"])
def test_akamai_cli_refresh_and_environment_flags(monkeypatch, tmp_path, flag):
    from provider_data.utils import post_data

    script = Path(__file__).resolve().parents[1] / "provider_data/akamai_geojson.py"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", [str(script), flag])
    requests = []
    posts = []

    def get(url, **kwargs):
        requests.append(url)
        return httpx.Response(
            200,
            text="192.0.2.0/24,US,US-VA,Ashburn,\n",
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(
        post_data,
        "write_and_post",
        lambda *args, **kwargs: posts.append((args, kwargs)),
    )

    runpy.run_path(str(script), run_name="__main__")

    assert posts == [
        (
            ("akamai", "Akamai", ["cdn"]),
            {"update_dev": flag == "--dev", "update_prod": flag == "--prod"},
        )
    ]
    output = tmp_path / "output/akamai.json"
    if flag == "--refresh":
        assert requests == ["https://ipgeo.akamai.com/akamai-geofeed.csv"]
        data = json.loads(output.read_text())
        assert data["type"] == "FeatureCollection"
        assert data["features"][0]["properties"] == {
            "city": "Ashburn",
            "countryCode": "US",
        }
    else:
        assert requests == []
        assert not output.exists()


def test_akamai_failed_refresh_preserves_previous_output(monkeypatch, tmp_path):
    script = Path(__file__).resolve().parents[1] / "provider_data/akamai_geojson.py"
    output = tmp_path / "output/akamai.json"
    output.parent.mkdir()
    previous = '{"type":"FeatureCollection","features":[{"existing":true}]}'
    output.write_text(previous)
    monkeypatch.setattr(sys, "argv", [str(script), "--refresh"])
    monkeypatch.setattr(
        httpx,
        "get",
        lambda url, **_: httpx.Response(503, request=httpx.Request("GET", url)),
    )

    with pytest.raises(httpx.HTTPStatusError):
        runpy.run_path(str(script), run_name="__main__")

    assert output.read_text() == previous
