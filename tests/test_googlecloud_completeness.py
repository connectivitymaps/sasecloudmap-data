"""Google Cloud CDN locations come from the current product-specific list."""

import importlib
import sys
from pathlib import Path

import pytest


def load_googlecloud(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parent.parent / "provider_data")
    )
    sys.modules.pop("googlecloud_geojson", None)
    return importlib.import_module("googlecloud_geojson")


def test_googlecloud_preserves_all_metros_and_opt_in_locations(monkeypatch):
    googlecloud = load_googlecloud(monkeypatch)
    html = """
    <ul><li>This navigation entry is not a cache location</li></ul>
    <h2 id="points_of_presence">Points of presence</h2>
    <p>Cloud CDN operates caches across the following metropolitan areas.</p>
    <p>
      <p><strong>North America</strong></p>
      <ul>
        <li>Ashburn, Virginia, US</li>
        <li>Montréal, Québec, Canada</li>
        <li>Dallas/Fort Worth, Texas, US</li>
      </ul>
      <p><strong>Middle East</strong></p>
      <ul>
        <li>Dammam, Saudi Arabia*<sup>1</sup></li>
        <li>Doha, Qatar*</li>
      </ul>
      <p><strong>Asia Pacific</strong></p>
      <ul>
        <li>Hong Kong SAR, China</li>
        <li>Jakarta, Indonesia*</li>
        <li>Singapore</li>
      </ul>
      <p>* Indicates an opt-in region.</p>
    </p>
    <h2 id="whats_next">What's next</h2>
    <ul><li>Set up an external Application Load Balancer</li></ul>
    """

    assert googlecloud.extract_location_labels(html) == [
        "Ashburn, Virginia, US",
        "Montréal, Québec, Canada",
        "Dallas/Fort Worth, Texas, US",
        "Dammam, Saudi Arabia",
        "Doha, Qatar",
        "Hong Kong SAR, China",
        "Jakarta, Indonesia",
        "Singapore",
    ]


@pytest.mark.parametrize(
    "html",
    [
        "<h2>Network edge locations</h2><ul><li>Singapore</li></ul>",
        '<h2 id="points_of_presence">Points of presence</h2>'
        "<p>The list is temporarily unavailable.</p>"
        '<h2 id="whats_next">What\'s next</h2><ul><li>Unrelated</li></ul>',
        '<h2 id="points_of_presence">Points of presence</h2><ul></ul>'
        '<h2 id="whats_next">What\'s next</h2>',
    ],
)
def test_googlecloud_rejects_missing_or_empty_location_section(monkeypatch, html):
    googlecloud = load_googlecloud(monkeypatch)

    with pytest.raises(ValueError):
        googlecloud.extract_location_labels(html)


def test_googlecloud_rejects_empty_location_rows(monkeypatch):
    googlecloud = load_googlecloud(monkeypatch)
    html = """
    <h2 id="points_of_presence">Points of presence</h2>
    <p><p><strong>Asia Pacific</strong></p><ul>
      <li>Singapore</li><li>   </li>
    </ul></p>
    <h2 id="whats_next">What's next</h2>
    """

    with pytest.raises(ValueError):
        googlecloud.extract_location_labels(html)


def test_googlecloud_rejects_duplicate_source_locations(monkeypatch):
    googlecloud = load_googlecloud(monkeypatch)
    html = """
    <h2 id="points_of_presence">Points of presence</h2>
    <p><p><strong>Middle East</strong></p><ul>
      <li>Doha, Qatar*</li><li> Doha, Qatar </li>
    </ul></p>
    <h2 id="whats_next">What's next</h2>
    """

    with pytest.raises(ValueError, match="(?i)duplicate"):
        googlecloud.extract_location_labels(html)
