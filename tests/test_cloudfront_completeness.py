"""CloudFront source rows must not disappear during parsing."""

import importlib
import sys
from pathlib import Path

import pytest


def load_cloudfront(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parent.parent / "provider_data")
    )
    sys.modules.pop("cloudfront_geojson", None)
    return importlib.import_module("cloudfront_geojson")


def test_cloudfront_includes_all_standard_cities_and_excludes_embedded(monkeypatch):
    cloudfront = load_cloudfront(monkeypatch)
    html = """
    <div id="points-of-presence-pops">
      <h2>Points of Presence (PoPs)</h2>
      <div data-rg-n="BodyText">
        <p><b>North America</b></p>
        <p><b>Canada:</b> Calgary (2), Montreal (3)</p>
        <p><b>Asia-Pacific</b></p>
        <p><b>Hong Kong</b></p>
        <p><b>Singapore</b></p>
        <p><b>Japan:</b> Osaka, Tokyo</p>
      </div>
    </div>
    <div id="embedded-points-of-presence-pops">
      <h2>Embedded Points of Presence (PoPs)</h2>
      <div data-rg-n="BodyText">
        <p><b>Canada:</b> Halifax, Victoria</p>
        <p><b>United States:</b> Anchorage, Truckee</p>
      </div>
    </div>
    <div id="security">
      <h2>Security</h2>
      <div data-rg-n="BodyText">
        <p><b>Unrelated:</b> This is not a CloudFront location</p>
      </div>
    </div>
    """

    rows = cloudfront.extract_pop_rows(html)

    assert [(row["country"], row["city"]) for row in rows] == [
        ("Canada", "Calgary"),
        ("Canada", "Montreal"),
        ("Hong Kong", "Hong Kong"),
        ("Singapore", "Singapore"),
        ("Japan", "Osaka"),
        ("Japan", "Tokyo"),
    ]
    assert next(row for row in rows if row["city"] == "Osaka")["region"] == (
        "Asia-Pacific"
    )


def test_cloudfront_strips_source_counts_and_html_footnotes(monkeypatch):
    cloudfront = load_cloudfront(monkeypatch)
    html = """
    <div id="points-of-presence-pops"><div data-rg-n="BodyText">
      <p><b>North America</b></p>
      <p><b>United States:</b> Atlanta (29), Boston (6)<sup>1</sup></p>
      <p><b>Asia-Pacific</b></p>
      <p><b>Singapore</b> (12)</p>
    </div></div>
    """

    assert [row["city"] for row in cloudfront.extract_pop_rows(html)] == [
        "Atlanta",
        "Boston",
        "Singapore",
    ]


def test_cloudfront_accepts_country_separator_outside_bold_label(monkeypatch):
    cloudfront = load_cloudfront(monkeypatch)
    html = """
    <div id="points-of-presence-pops"><div data-rg-n="BodyText">
      <p><b>Europe</b></p>
      <p><b>Romania </b>: Bucharest</p>
    </div></div>
    """

    assert cloudfront.extract_pop_rows(html) == [
        {"region": "Europe", "country": "Romania", "city": "Bucharest"}
    ]


@pytest.mark.parametrize("cities", ["", ", ,"])
def test_cloudfront_rejects_country_rows_without_locations(monkeypatch, cities):
    cloudfront = load_cloudfront(monkeypatch)
    html = f"""
    <div id="points-of-presence-pops"><div data-rg-n="BodyText">
      <p><b>North America</b></p>
      <p><b>Canada:</b> Toronto</p>
      <p><b>United States:</b> {cities}</p>
    </div></div>
    """

    with pytest.raises(ValueError, match="United States"):
        cloudfront.extract_pop_rows(html)
