"""Azure Front Door source rows must not disappear during parsing."""

import importlib
import sys
from pathlib import Path

import pytest


def load_azure(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parent.parent / "provider_data")
    )
    sys.modules.pop("azure_geojson", None)
    return importlib.import_module("azure_geojson")


def test_azure_includes_public_pops_and_excludes_government_table(monkeypatch):
    azure = load_azure(monkeypatch)
    html = """
    <h2 id="microsoft-pop-locations">Microsoft POP locations</h2>
    <div class="NOTE"><p>Note</p></div>
    <table>
      <thead><tr><th>Region</th><th>Cities</th></tr></thead>
      <tbody>
        <tr>
          <td>North America</td>
          <td>Etobicoke, Canada (2)<br>Atlanta, GA, USA (3)<br> Tempe, AZ, USA<br></td>
        </tr>
        <tr>
          <td>Asia</td>
          <td>Chai Wan, Hong Kong SAR<br>Hong Kong (2)<br>Osaka, Japan(2)<br>Singapore (6)</td>
        </tr>
      </tbody>
    </table>
    <h2 id="azure-government-edge-locations">Azure Government edge locations</h2>
    <table>
      <thead><tr><th>Region</th><th>Location</th></tr></thead>
      <tbody>
        <tr>
          <td>North America (US Gov)</td>
          <td>Arizona, AZ, USA<br>Texas, TX, USA<br>Virginia, VA, USA</td>
        </tr>
      </tbody>
    </table>
    """

    assert azure.extract_pop_rows(html) == [
        {
            "region": "North America",
            "city": "Etobicoke",
            "state": "",
            "country": "Canada",
        },
        {
            "region": "North America",
            "city": "Atlanta",
            "state": "GA",
            "country": "USA",
        },
        {
            "region": "North America",
            "city": "Tempe",
            "state": "AZ",
            "country": "USA",
        },
        {
            "region": "Asia",
            "city": "Chai Wan",
            "state": "",
            "country": "Hong Kong SAR",
        },
        {
            "region": "Asia",
            "city": "Hong Kong",
            "state": "",
            "country": "Hong Kong",
        },
        {
            "region": "Asia",
            "city": "Osaka",
            "state": "",
            "country": "Japan",
        },
        {
            "region": "Asia",
            "city": "Singapore",
            "state": "",
            "country": "Singapore",
        },
    ]


def test_azure_strips_html_footnotes_and_supports_wrapped_table(monkeypatch):
    azure = load_azure(monkeypatch)
    html = """
    <h2 id="microsoft-pop-locations">Microsoft POP locations</h2>
    <div class="table-wrapper">
      <table>
        <tbody>
          <tr>
            <td>Middle East</td>
            <td>Istanbul, Türkiye<sup>1</sup><br>Doha, Qatar (2)</td>
          </tr>
        </tbody>
      </table>
    </div>
    """

    assert azure.extract_pop_rows(html) == [
        {
            "region": "Middle East",
            "city": "Istanbul",
            "state": "",
            "country": "Türkiye",
        },
        {
            "region": "Middle East",
            "city": "Doha",
            "state": "",
            "country": "Qatar",
        },
    ]


@pytest.mark.parametrize(
    "html",
    [
        "<h2>Other section</h2><table><tbody><tr><td>Europe</td><td>Paris, France</td></tr></tbody></table>",
        '<h2 id="microsoft-pop-locations">Microsoft POP locations</h2>'
        '<h2 id="azure-government-edge-locations">Azure Government edge locations</h2>'
        "<table><tbody><tr><td>US Gov</td><td>Texas, TX, USA</td></tr></tbody></table>",
        '<h2 id="microsoft-pop-locations">Microsoft POP locations</h2>'
        "<table><tbody></tbody></table>",
    ],
)
def test_azure_rejects_missing_or_empty_pop_section(monkeypatch, html):
    azure = load_azure(monkeypatch)

    with pytest.raises(ValueError):
        azure.extract_pop_rows(html)


def test_azure_rejects_region_row_without_locations(monkeypatch):
    azure = load_azure(monkeypatch)
    html = """
    <h2 id="microsoft-pop-locations">Microsoft POP locations</h2>
    <table>
      <tbody>
        <tr><td>Europe</td><td>   <br>  </td></tr>
      </tbody>
    </table>
    """

    with pytest.raises(ValueError, match="Europe"):
        azure.extract_pop_rows(html)


def test_azure_rejects_duplicate_source_locations(monkeypatch):
    azure = load_azure(monkeypatch)
    html = """
    <h2 id="microsoft-pop-locations">Microsoft POP locations</h2>
    <table>
      <tbody>
        <tr><td>Asia</td><td>Singapore (6)<br>Singapore (2)</td></tr>
      </tbody>
    </table>
    """

    with pytest.raises(ValueError, match="(?i)duplicate"):
        azure.extract_pop_rows(html)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Singapore (6)", "Singapore"),
        ("Osaka, Japan(2)", "Osaka, Japan"),
        ("  Atlanta, GA, USA (3)  ", "Atlanta, GA, USA"),
        ("Amsterdam, Netherlands", "Amsterdam, Netherlands"),
    ],
)
def test_azure_strip_pop_count(monkeypatch, raw, expected):
    azure = load_azure(monkeypatch)

    assert azure.strip_pop_count(raw) == expected


@pytest.mark.parametrize(
    "malformed",
    ["", ", Netherlands", "A, B, C, D"],
)
def test_azure_parse_location_rejects_malformed_labels(monkeypatch, malformed):
    azure = load_azure(monkeypatch)

    with pytest.raises(ValueError, match="Malformed"):
        azure.parse_location(malformed)


def test_azure_get_data_resolves_locations_to_geojson(monkeypatch):
    azure = load_azure(monkeypatch)

    class Response:
        def __init__(self, text):
            self.text = text

        def raise_for_status(self):
            pass

    responses = {
        azure.AZURE_FRONT_DOOR_URL: """
        <h2 id="microsoft-pop-locations">Microsoft POP locations</h2>
        <table>
          <tbody>
            <tr>
              <td>Europe</td>
              <td>Amsterdam, Netherlands<br>Saint Denis, France (2)</td>
            </tr>
            <tr>
              <td>Middle East</td>
              <td>Istanbul, Türkiye</td>
            </tr>
          </tbody>
        </table>
        """,
        "https://learn.microsoft.com/en-us/azure/frontdoor/edge-locations-by-abbreviation": """
        <h2 id="pop-locations">POP Locations</h2>
        <table><tbody>
          <tr><td>AMS / AM</td><td>Amsterdam, Netherlands</td><td>West Europe</td></tr>
          <tr><td>CWL</td><td>Newport, United Kingdom</td><td>UK West, Europe</td></tr>
          <tr><td>JGA</td><td>Jamnagar, India</td><td>West India, Asia</td></tr>
          <tr><td>PUS</td><td>Busan, Korea</td><td>Korea South, Asia</td></tr>
          <tr><td>OSA</td><td>Osaka, Japan</td><td>Japan West, Asia</td></tr>
          <tr><td>OSA2</td><td>Osaka-shi, Japan</td><td>Japan West, Asia</td></tr>
        </tbody></table>
        """,
    }
    monkeypatch.setattr(azure.httpx, "get", lambda url, **_: Response(responses[url]))

    locations = azure.get_azure_data()
    features = azure.convert_to_geojson(locations)

    assert [f["properties"] for f in features] == [
        {"city": "Amsterdam", "countryCode": "NL"},
        {"city": "Saint Denis", "countryCode": "FR"},
        {"city": "Istanbul", "countryCode": "TR"},
        {"city": "Newport", "countryCode": "GB"},
        {"city": "Jamnagar", "countryCode": "IN"},
        {"city": "Busan", "countryCode": "KR"},
        {"city": "Osaka", "countryCode": "JP"},
    ]


@pytest.mark.parametrize(
    "html",
    [
        "<h2>Other section</h2><table><tr><td>CWL</td><td>Newport, United Kingdom</td><td>UK West</td></tr></table>",
        '<h2 id="pop-locations">POP Locations</h2><table><tbody></tbody></table>',
        '<h2 id="pop-locations">POP Locations</h2><table><tr><td>CWL</td><td>Newport, United Kingdom</td></tr></table>',
        '<h2 id="pop-locations">POP Locations</h2><table><tr><td>CWL</td><td></td><td>UK West</td></tr></table>',
    ],
)
def test_azure_rejects_missing_empty_or_malformed_abbreviation_table(monkeypatch, html):
    azure = load_azure(monkeypatch)

    with pytest.raises(ValueError):
        azure.extract_abbreviation_rows(html)
