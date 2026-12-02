import importlib
import sys
from pathlib import Path

import httpx
import pytest


PROVIDER_DIR = Path(__file__).resolve().parent.parent / "provider_data"


def import_provider_module(monkeypatch, module_name: str):
    monkeypatch.syspath_prepend(str(PROVIDER_DIR))
    sys.modules.pop(module_name, None)
    return importlib.import_module(module_name)


def test_cato_prefers_serviced_through_geo_location(monkeypatch):
    catonetworks = import_provider_module(monkeypatch, "catonetworks")

    csv_text = """Region,PoP\xa0Location,IP\xa0Range,Serviced Through (for Geo Location)\nGeo-Localized Ips,Albania,1-2,Milan\nAsia,\"Auckland, NZ\",1-2,\nGeo-Localized Ips,Bahamas,1-2,Miami\n"""

    assert catonetworks.extract_location_rows(csv_text) == [
        {"display_name": "Milan", "geocode_query": "Milan"},
        {"display_name": "Auckland, NZ", "geocode_query": "Auckland, NZ"},
        {"display_name": "Miami", "geocode_query": "Miami"},
    ]


def test_cato_fetches_current_csv_attachment(monkeypatch):
    catonetworks = import_provider_module(monkeypatch, "catonetworks")

    article_url = "https://knowledge.catonetworks.com/docs/en/production-pop-guide"
    csv_url = (
        "https://cdn.document360.io/example/Production_PoP_Guide.csv"
        "?se=future&sig=token"
    )
    csv_text = "Region,PoP\xa0Location\nAmericas,Chicago\n"

    class Response:
        def __init__(self, text):
            self.text = text

        def raise_for_status(self):
            return None

    responses = {
        article_url: Response(
            '<a href="https://cdn.document360.io/example/'
            'Production_PoP_Guide.csv?se=future&amp;sig=token">'
            "Production_PoP_Guide.csv</a>"
        ),
        csv_url: Response(csv_text),
    }
    monkeypatch.setattr(
        catonetworks.httpx,
        "get",
        lambda url, **_: responses[url],
    )

    assert catonetworks.fetch_location_csv() == csv_text


def test_cato_normalizes_known_city_and_country_aliases(monkeypatch):
    catonetworks = import_provider_module(monkeypatch, "catonetworks")

    assert (
        catonetworks.normalize_location_text("Vancourver, CAN") == "Vancouver, Canada"
    )
    assert catonetworks.normalize_location_text("Toronto, CAN") == "Toronto, Canada"
    assert (
        catonetworks.normalize_location_text("Mexico City, MEX")
        == "Mexico City, Mexico"
    )
    assert catonetworks.normalize_location_text("Quito, ECUA") == "Quito, Ecuador"
    assert catonetworks.normalize_location_text("Santiago, CHL") == "Santiago, Chile"


def test_checkpoint_normalization_keeps_pop_numbers_and_removes_footnotes(monkeypatch):
    checkpoint_geojson = import_provider_module(monkeypatch, "checkpoint_geojson")

    assert (
        checkpoint_geojson.normalize_location_text("Ashburn 1, VA, USA (1)")
        == "Ashburn 1, VA, USA"
    )
    assert (
        checkpoint_geojson.normalize_location_text("New York 3, NY, USA(1)")
        == "New York 3, NY, USA"
    )


def test_checkpoint_build_geocode_queries_strips_pop_numbers(monkeypatch):
    checkpoint_geojson = import_provider_module(monkeypatch, "checkpoint_geojson")

    assert checkpoint_geojson.build_geocode_queries("Ashburn 1, VA, USA") == [
        "Ashburn, VA, United States"
    ]
    assert checkpoint_geojson.build_geocode_queries("London 3, UK") == [
        "London, United Kingdom"
    ]


def test_checkpoint_ignores_superscript_footnotes(monkeypatch):
    checkpoint_geojson = import_provider_module(monkeypatch, "checkpoint_geojson")
    html = """
    <table><tr><td><ul>
      <li>Ashburn 1, VA, USA<sup>1</sup></li>
      <li>London 3, UK<sup>1</sup></li>
      <li>Taipei 1<sup>1</sup></li>
      <li>Ashburn 2, VA, USA</li>
      <li>Manila, Philippines²</li>
    </ul></td></tr></table>
    """

    locations = checkpoint_geojson.extract_checkpoint_locations(html)

    assert locations == [
        "Ashburn 1, VA, USA",
        "London 3, UK",
        "Taipei 1",
        "Ashburn 2, VA, USA",
        "Manila, Philippines",
    ]
    assert [checkpoint_geojson.build_geocode_queries(loc) for loc in locations] == [
        ["Ashburn, VA, United States"],
        ["London, United Kingdom"],
        ["Taipei"],
        ["Ashburn, VA, United States"],
        ["Manila, Philippines"],
    ]


def test_cisco_uses_facility_name_before_falling_back_to_location(monkeypatch):
    cisco_umbrella_geojson = import_provider_module(
        monkeypatch, "cisco_umbrella_geojson"
    )

    assert cisco_umbrella_geojson.build_geocode_queries(
        "Ashburn, US", "Equinix Ashburn"
    ) == ["Equinix Ashburn, Ashburn, US", "Ashburn, US"]


def test_oracle_extracts_region_rows(monkeypatch):
    oracle_geojson = import_provider_module(monkeypatch, "oracle_geojson")

    html = """
    <table>
      <thead>
        <tr>
          <th>Region Name</th>
          <th>Region Identifier</th>
          <th>Region Location</th>
          <th>Region Key</th>
          <th>Realm Key</th>
          <th>Availability Domains</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>Australia East (Sydney)</td>
          <td>ap-sydney-1</td>
          <td>Sydney, Australia</td>
          <td>SYD</td>
          <td>OC1</td>
          <td>1</td>
        </tr>
        <tr>
          <td>US East (Ashburn)</td>
          <td>us-ashburn-1</td>
          <td>Ashburn, VA</td>
          <td>IAD</td>
          <td>OC1</td>
          <td>3</td>
        </tr>
      </tbody>
    </table>
    """

    assert oracle_geojson.extract_region_rows(html) == [
        {
            "region_name": "Australia East (Sydney)",
            "region_location": "Sydney, Australia",
            "region_key": "SYD",
        },
        {
            "region_name": "US East (Ashburn)",
            "region_location": "Ashburn, VA",
            "region_key": "IAD",
        },
    ]


def test_oracle_geocode_region_location_uses_nominatim(monkeypatch):
    oracle_geojson = import_provider_module(monkeypatch, "oracle_geojson")

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [
                {
                    "lat": "-33.8688",
                    "lon": "151.2093",
                    "address": {"country_code": "au"},
                }
            ]

    monkeypatch.setattr(oracle_geojson, "nominatim_get", lambda *_, **__: Response())
    monkeypatch.setattr(oracle_geojson.time, "sleep", lambda _: None)

    assert oracle_geojson.geocode_region_location("Sydney, Australia", "Sydney") == {
        "name": "Sydney",
        "coordinates": ["-33.8688", "151.2093"],
        "countryCode": "AU",
    }


@pytest.mark.parametrize("status_code", [200, 403])
def test_oracle_rejects_incomplete_refresh(monkeypatch, status_code):
    oracle_geojson = import_provider_module(monkeypatch, "oracle_geojson")
    html = """
    <table><thead><tr><th>Region Name</th></tr></thead><tbody>
      <tr><td>Australia East (Sydney)</td><td>ap-sydney-1</td>
          <td>Sydney, Australia</td><td>SYD</td></tr>
      <tr><td>Australia Southeast (Melbourne)</td><td>ap-melbourne-1</td>
          <td>Melbourne, Australia</td><td>MEL</td></tr>
    </tbody></table>
    """

    def get(url, **kwargs):
        request = httpx.Request("GET", url)
        if url == oracle_geojson.ORACLE_REGIONS_URL:
            return httpx.Response(200, text=html, request=request)
        if "Sydney" in url:
            return httpx.Response(
                200, json=[{"lat": "-33.8688", "lon": "151.2093"}], request=request
            )
        return httpx.Response(status_code, json=[], request=request)

    monkeypatch.setattr(oracle_geojson.httpx, "get", get)
    monkeypatch.setattr(oracle_geojson.time, "sleep", lambda _: None)

    with pytest.raises(RuntimeError, match="Oracle refresh incomplete.*MEL"):
        oracle_geojson.get_oracle_data()


def test_fastly_extracts_location_code_and_coordinates(monkeypatch):
    fastly_geojson = import_provider_module(monkeypatch, "fastly_geojson")

    html = """
    <h2 id="complete-list-of-pops">Complete list of POPs</h2>
    <div class="tableWrapper">
      <table>
        <tr><th>Location</th><th>POP Identifier</th><th>Approx location</th></tr>
        <tr>
          <td>Adelaide</td>
          <td><strong>ADL</strong></td>
          <td>
            <a href="https://www.google.com/maps/search/?api=1&amp;query=-34.9285,138.6007">
              -34.9285, 138.6007
            </a>
          </td>
        </tr>
        <tr>
          <td>Agra</td>
          <td><strong>QAS</strong></td>
          <td>
            <a href="https://www.google.com/maps/search/?api=1&amp;query=25.578,91.876">
              25.578<!-- -->, <!-- -->91.876
            </a>
          </td>
        </tr>
      </table>
    </div>
    """

    assert fastly_geojson.extract_location_rows(html) == [
        {
            "location": "Adelaide",
            "pop_code": "ADL",
            "coordinates": (-34.9285, 138.6007),
        },
        {"location": "Agra", "pop_code": "QAS", "coordinates": (25.578, 91.876)},
    ]


def test_fastly_extracts_coordinates_from_cell_text(monkeypatch):
    fastly_geojson = import_provider_module(monkeypatch, "fastly_geojson")

    html = """
    <h2 id="complete-list-of-pops">Complete list of POPs</h2>
    <table>
      <tr><th>Location</th><th>POP Identifier</th><th>Approx location</th></tr>
      <tr>
        <td>Wellington</td>
        <td><strong>WLG</strong></td>
        <td>-41.327221, 174.805278</td>
      </tr>
    </table>
    """

    assert fastly_geojson.extract_location_rows(html) == [
        {
            "location": "Wellington",
            "pop_code": "WLG",
            "coordinates": (-41.327221, 174.805278),
        }
    ]


def test_fastly_country_code_from_coordinates_uses_nominatim(monkeypatch):
    fastly_geojson = import_provider_module(monkeypatch, "fastly_geojson")

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"address": {"country_code": "au"}}

    monkeypatch.setattr(fastly_geojson, "nominatim_get", lambda *_, **__: Response())
    monkeypatch.setattr(fastly_geojson.time, "sleep", lambda _: None)

    assert fastly_geojson.country_code_from_coordinates(-34.9285, 138.6007) == "AU"


def test_cloudflare_output_uses_city_country_and_site_code(monkeypatch):
    cloudflare_geojson = import_provider_module(monkeypatch, "cloudflare_geojson")

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [
                {
                    "iata": "ZRH",
                    "city": " Zurich ",
                    "cca2": "CH",
                    "lat": 47.4647,
                    "lon": 8.5492,
                },
                {
                    "iata": "AGR",
                    "city": "",
                    "cca2": "IN",
                    "lat": 27.1767,
                    "lon": 78.0081,
                },
            ]

    monkeypatch.setattr(cloudflare_geojson.httpx, "get", lambda *_, **__: Response())

    locations = cloudflare_geojson.get_cloudflare_data()
    features = cloudflare_geojson.convert_to_geojson(locations)

    assert features[0]["properties"] == {
        "city": "Zurich",
        "countryCode": "CH",
        "siteCode": "ZRH",
    }
    assert features[1]["properties"] == {
        "city": "AGR",
        "countryCode": "IN",
        "siteCode": "AGR",
    }


def test_netskope_output_uses_city_country_and_site_code(monkeypatch):
    netskope_geojson = import_provider_module(monkeypatch, "netskope_geojson")

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return [
                {
                    "name": "ZUR1",
                    "city": "Zurich",
                    "country_code": "CH",
                    "latitude": 47.4611,
                    "longitude": 8.553,
                    "is_dp": True,
                }
            ]

    monkeypatch.setattr(netskope_geojson.httpx, "get", lambda *_, **__: Response())

    locations = netskope_geojson.get_data()
    features = netskope_geojson.convert_to_geojson(locations)

    assert features[0]["properties"] == {
        "city": "Zurich",
        "countryCode": "CH",
        "siteCode": "ZUR1",
    }


def test_fortinet_keeps_multiple_facilities_for_same_airport_code(monkeypatch):
    fortinet_geojson = import_provider_module(monkeypatch, "fortinet_geojson")

    html = """
    <div id="mc-main-content">
      <table>
        <tr><td class="TableStyle-FortinetTable-BodyE-Column2-Body1">Dubai - United Arab Emirates (DXB-F1)</td></tr>
        <tr><td class="TableStyle-FortinetTable-BodyE-Column2-Body2"><p>Dubai - United Arab Emirates (DXB-F2)</p></td></tr>
      </table>
    </div>
    """

    assert fortinet_geojson.extract_location_rows(html) == [
        {"name": "Dubai - United Arab Emirates (DXB-F1)", "airport_code": "DXB"},
        {"name": "Dubai - United Arab Emirates (DXB-F2)", "airport_code": "DXB"},
    ]


@pytest.mark.parametrize(
    "container",
    ['id="mc-main-content"', 'class="prose src-mc"', 'class="prose src-md"'],
)
def test_fortinet_extracts_rows_when_location_and_code_are_separate_columns(
    monkeypatch,
    container,
):
    fortinet_geojson = import_provider_module(monkeypatch, "fortinet_geojson")

    html = f"""
    <div {container}>
      <table>
        <thead>
          <tr>
            <th>Cloud Location</th>
            <th>Code</th>
            <th>Analytics location Availability</th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <td>Fortinet</td>
            <td>Ashburn, Virginia (United States)</td>
            <td><p>IAD-F5</p></td>
            <td>Yes</td>
          </tr>
          <tr>
            <td>Fortinet</td>
            <td>Dubai (United Arab Emirates) To comply with UAE regulations</td>
            <td><p>DXB-F2</p></td>
            <td>Yes</td>
          </tr>
        </tbody>
      </table>
    </div>
    """

    assert fortinet_geojson.extract_location_rows(html) == [
        {
            "name": "Ashburn, Virginia (United States) (IAD-F5)",
            "airport_code": "IAD",
        },
        {"name": "Dubai (United Arab Emirates) (DXB-F2)", "airport_code": "DXB"},
    ]


def test_fortinet_normalization_trims_footnotes_and_notes(monkeypatch):
    fortinet_geojson = import_provider_module(monkeypatch, "fortinet_geojson")

    assert (
        fortinet_geojson.normalize_location_text("Ottawa - Canada (YOW-F1) 3")
        == "Ottawa - Canada (YOW-F1)"
    )
    assert (
        fortinet_geojson.normalize_location_text(
            "Dubai - United Arab Emirates (DXB-F2) To comply with UAE regulations"
        )
        == "Dubai - United Arab Emirates (DXB-F2)"
    )


def test_iboss_normalization_removes_pop_suffix_and_number(monkeypatch):
    iboss_geojson = import_provider_module(monkeypatch, "iboss_geojson")

    assert iboss_geojson.normalize_pop_location("Dallas, TX POP 2") == "Dallas, TX"
    assert iboss_geojson.normalize_pop_location("Tianjin, CN POP 1") == "Tianjin, CN"


def test_paloalto_finds_locations_table_without_brittle_generated_id(monkeypatch):
    paloalto_geojson = import_provider_module(monkeypatch, "paloalto_geojson")

    html = """
    <html>
      <body>
        <table id="different-generated-id">
          <thead>
            <tr>
              <th>Compute Location</th>
              <th>Prisma Access Location</th>
              <th>City and Country</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Asia Northeast</td>
              <td>Japan Central</td>
              <td>Tokyo, Japan\nOsaka, Japan</td>
            </tr>
          </tbody>
        </table>
      </body>
    </html>
    """

    assert paloalto_geojson.extract_paloalto_locations(html) == [
        "Tokyo, Japan",
        "Osaka, Japan",
    ]


def test_paloalto_skips_country_only_location_labels(monkeypatch):
    paloalto_geojson = import_provider_module(monkeypatch, "paloalto_geojson")

    html = """
    <html>
      <body>
        <table>
          <thead>
            <tr>
              <th>Compute Location</th>
              <th>Prisma Access Location</th>
              <th>City and Country</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Europe</td>
              <td>Netherlands</td>
              <td>Amsterdam, Netherlands\n, Netherlands</td>
            </tr>
          </tbody>
        </table>
      </body>
    </html>
    """

    assert paloalto_geojson.extract_paloalto_locations(html) == [
        "Amsterdam, Netherlands",
    ]


def test_cloudfront_extract_pop_rows_parses_regions_countries_and_cities(monkeypatch):
    cloudfront_geojson = import_provider_module(monkeypatch, "cloudfront_geojson")

    html = """
    <div id="points-of-presence-pops">
      <div data-rg-n="BodyText">
        <p><b>North America</b></p>
        <p><b>Canada:</b> Calgary (2), Montreal 3)</p>
        <p><b>United States: </b>Atlanta (29), Boston (6)</p>
        <p>&nbsp;</p>
        <p><b>South America</b></p>
        <p><b>Brazil:</b> Fortaleza (6), Guarulhos (16)</p>
        <p><b>Embedded Points of Presence (PoPs)</b></p>
        <p><b>Some Country:</b> Should not appear</p>
      </div>
    </div>
    """

    assert cloudfront_geojson.extract_pop_rows(html) == [
        {"region": "North America", "country": "Canada", "city": "Calgary"},
        {"region": "North America", "country": "Canada", "city": "Montreal"},
        {"region": "North America", "country": "United States", "city": "Atlanta"},
        {"region": "North America", "country": "United States", "city": "Boston"},
        {"region": "South America", "country": "Brazil", "city": "Fortaleza"},
        {"region": "South America", "country": "Brazil", "city": "Guarulhos"},
    ]


def test_cloudfront_extract_pop_rows_handles_singapore_and_malformed_blocks(
    monkeypatch,
):
    cloudfront_geojson = import_provider_module(monkeypatch, "cloudfront_geojson")

    html = """
    <div id="points-of-presence-pops">
      <div data-rg-n="BodyText">
        <p><b>North America</b></p>
        <p><b>Singapore</b> (12)</p>
        <p><b>Portugal:</b> LisbonRomania: Bucharest (3)</p>
      </div>
    </div>
    """

    assert cloudfront_geojson.extract_pop_rows(html) == [
        {"region": "North America", "country": "Singapore", "city": "Singapore"},
        {"region": "North America", "country": "Portugal", "city": "Lisbon"},
        {"region": "North America", "country": "Romania", "city": "Bucharest"},
    ]


def test_cloudfront_split_cities_splits_and_strips_counts(monkeypatch):
    cloudfront_geojson = import_provider_module(monkeypatch, "cloudfront_geojson")

    assert cloudfront_geojson.split_cities(
        "Calgary (2), Montreal (3), Santiago de Queretaro (10)"
    ) == [
        "Calgary",
        "Montreal",
        "Santiago de Queretaro",
    ]


def test_cloudfront_split_cities_handles_malformed_counts(monkeypatch):
    cloudfront_geojson = import_provider_module(monkeypatch, "cloudfront_geojson")

    assert cloudfront_geojson.split_cities(
        "Minneapolis (5), Nashville 2), Newark, New York (26)"
    ) == [
        "Minneapolis",
        "Nashville",
        "Newark",
        "New York",
    ]


def test_cloudfront_parse_city_name_trims_whitespace_and_commas(monkeypatch):
    cloudfront_geojson = import_provider_module(monkeypatch, "cloudfront_geojson")

    assert cloudfront_geojson.parse_city_name("Lisbon,") == "Lisbon"
    assert cloudfront_geojson.parse_city_name("  Singapore  ") == "Singapore"
    assert cloudfront_geojson.parse_city_name("  ") is None


def test_cloudfront_geocode_city_uses_real_city_coordinates(monkeypatch):
    cloudfront_geojson = import_provider_module(monkeypatch, "cloudfront_geojson")
    location = cloudfront_geojson.geocode_city("Berlin", "Germany")
    assert location["name"] == "Berlin"
    assert location["countryCode"] == "DE"
    assert 52 < location["coordinates"][0] < 53
    assert 13 < location["coordinates"][1] < 14


def test_googlecloud_parse_label_splits_city_state_and_country(monkeypatch):
    googlecloud_geojson = import_provider_module(monkeypatch, "googlecloud_geojson")

    assert googlecloud_geojson.parse_label("Amsterdam, Netherlands") == {
        "city": "Amsterdam",
        "state": "",
        "country": "Netherlands",
    }
    assert googlecloud_geojson.parse_label("Ashburn, VA, USA") == {
        "city": "Ashburn",
        "state": "VA",
        "country": "USA",
    }
    assert googlecloud_geojson.parse_label("Singapore") == {
        "city": "Singapore",
        "state": "",
        "country": "Singapore",
    }


def test_googlecloud_get_data_resolves_current_metro_list(monkeypatch):
    googlecloud_geojson = import_provider_module(monkeypatch, "googlecloud_geojson")

    class Response:
        text = """<h2 id="points_of_presence">Points of presence</h2><ul>
            <li>Amsterdam, Netherlands</li><li>New York, NY, USA</li></ul>
            <h2 id="whats_next">What's next</h2>"""

        def raise_for_status(self):
            pass

    monkeypatch.setattr(googlecloud_geojson.httpx, "get", lambda *_, **__: Response())
    data = googlecloud_geojson.get_googlecloud_data()

    assert [(row["name"], row["countryCode"]) for row in data] == [
        ("Amsterdam", "NL"),
        ("New York", "US"),
    ]
    assert 52 < data[0]["coordinates"][0] < 53
    assert 4 < data[0]["coordinates"][1] < 5
    assert 40 < data[1]["coordinates"][0] < 41
    assert -74.3 < data[1]["coordinates"][1] < -73.7
