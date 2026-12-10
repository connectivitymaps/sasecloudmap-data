"""CDN markers represent published cities, not displaced diagram coordinates."""

import pytest


@pytest.mark.parametrize(
    ("city", "country", "subdivision", "latitude", "longitude"),
    [
        ("Sydney", "Australia", "", -33.87, 151.21),
        ("Singapore", "Singapore", "", 1.29, 103.85),
        ("Ashburn", "US", "Virginia", 39.04, -77.49),
        ("Ashburn", "US", "Georgia", 31.71, -83.65),
        ("Hong Kong SAR", "China", "", 22.28, 114.17),
        ("Changhua County", "Taiwan", "", 24.07, 120.56),
        ("St. Ghislain", "Belgium", "", 50.45, 3.82),
        ("Bahrain", "Bahrain", "", 26.23, 50.59),
        ("Querétaro", "Mexico", "", 20.59, -100.39),
        ("Queretaro", "Mexico", "", 20.59, -100.39),
        ("Mc Rae", "US", "GA", 32.07, -82.90),
        ("Coeur d Alene", "US", "ID", 47.68, -116.78),
        ("Central District", "HK", "", 22.283, 114.158),
        ("Chai Wan", "Hong Kong SAR", "", 22.26, 114.24),
        ("Istanbul", "Türkiye", "", 41.01, 28.95),
        ("Needham Heights", "USA", "MA", 42.28, -71.23),
        ("Saint Denis", "France", "", 48.94, 2.35),
        ("Taipei City", "Taiwan", "", 25.05, 121.53),
        ("Isando", "South Africa", "", -26.14, 28.21),
        ("Busan", "Korea", "", 35.10, 129.03),
    ],
)
def test_city_locations_resolve_named_cities_in_the_right_country_and_state(
    city, country, subdivision, latitude, longitude
):
    from provider_data.utils.city_locations import geocode_city

    location = geocode_city(city, country, subdivision)

    assert location["name"] == city
    assert location["coordinates"][0] == pytest.approx(latitude, abs=0.1)
    assert location["coordinates"][1] == pytest.approx(longitude, abs=0.1)
    assert len(location["countryCode"]) == 2


def test_city_locations_keep_dallas_fort_worth_as_one_metro_marker():
    from provider_data.utils.city_locations import geocode_city

    location = geocode_city("Dallas/Fort Worth", "US", "Texas")

    assert location["name"] == "Dallas/Fort Worth"
    assert location["countryCode"] == "US"
    assert 32.5 < location["coordinates"][0] < 33
    assert -97.5 < location["coordinates"][1] < -96.5


def test_isando_uses_its_own_geonames_point_instead_of_johannesburg():
    from provider_data.utils.city_locations import geocode_city

    location = geocode_city("Isando", "South Africa")

    assert location["coordinates"] == pytest.approx([-26.13955, 28.20934], abs=0.001)


@pytest.mark.parametrize(
    ("city", "country", "subdivision"),
    [
        ("Definitely not a real city", "Germany", ""),
        ("Berlin", "US", "Virginia"),
        ("Hong Kong", "Germany", ""),
        ("---", "HK", ""),
    ],
)
def test_city_locations_fail_instead_of_skipping_or_using_another_state(
    city, country, subdivision
):
    from provider_data.utils.city_locations import geocode_city

    with pytest.raises(ValueError, match="Cannot locate"):
        geocode_city(city, country, subdivision)
