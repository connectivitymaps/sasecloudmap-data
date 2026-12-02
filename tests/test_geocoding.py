import time

import httpx
import pytest


def test_nominatim_headers_identify_application():
    from provider_data.utils.geocoding import nominatim_headers

    headers = nominatim_headers()

    assert "User-Agent" in headers
    assert "httpx" not in headers["User-Agent"].lower()
    assert "sasecloudmap" in headers["User-Agent"].lower()


def test_nominatim_get_recovers_from_proxy_allowlist_propagation(monkeypatch):
    from provider_data.utils import geocoding

    attempts = []
    sleeps = []

    def get(url, **kwargs):
        attempts.append(kwargs)
        if len(attempts) < 3:
            raise httpx.ProxyError("403 Forbidden")
        return httpx.Response(200, json=[{"lat": "-37.81", "lon": "144.96"}])

    monkeypatch.setattr(geocoding.httpx, "get", get)
    monkeypatch.setattr(time, "sleep", sleeps.append)

    response = geocoding.nominatim_get("https://nominatim.openstreetmap.org/search")

    assert response.json() == [{"lat": "-37.81", "lon": "144.96"}]
    assert sleeps == [5, 10]
    assert all("sasecloudmap" in call["headers"]["User-Agent"] for call in attempts)


def test_nominatim_get_stops_after_bounded_proxy_retries(monkeypatch):
    from provider_data.utils import geocoding

    sleeps = []

    def get(*args, **kwargs):
        raise httpx.ProxyError("403 Forbidden")

    monkeypatch.setattr(geocoding.httpx, "get", get)
    monkeypatch.setattr(time, "sleep", sleeps.append)

    with pytest.raises(httpx.ProxyError, match="403 Forbidden"):
        geocoding.nominatim_get("https://nominatim.openstreetmap.org/search")

    assert sleeps == [5, 10, 15]


def test_nominatim_get_does_not_retry_origin_denials(monkeypatch):
    from provider_data.utils import geocoding

    sleeps = []
    monkeypatch.setattr(
        geocoding.httpx, "get", lambda *args, **kwargs: httpx.Response(403)
    )
    monkeypatch.setattr(time, "sleep", sleeps.append)

    assert (
        geocoding.nominatim_get(
            "https://nominatim.openstreetmap.org/search"
        ).status_code
        == 403
    )
    assert sleeps == []


@pytest.mark.parametrize("status", [502, 503, 504])
def test_nominatim_get_retries_temporary_gateway_errors(monkeypatch, status):
    from provider_data.utils import geocoding

    responses = iter(
        [httpx.Response(status), httpx.Response(200, json=[{"lat": "1", "lon": "2"}])]
    )
    sleeps = []
    monkeypatch.setattr(geocoding.httpx, "get", lambda *a, **k: next(responses))
    monkeypatch.setattr(time, "sleep", sleeps.append)

    assert geocoding.nominatim_get(
        "https://nominatim.openstreetmap.org/search"
    ).json() == [{"lat": "1", "lon": "2"}]
    assert sleeps == [5]


def test_nominatim_get_returns_failure_after_bounded_gateway_retries(monkeypatch):
    from provider_data.utils import geocoding

    sleeps = []
    monkeypatch.setattr(geocoding.httpx, "get", lambda *a, **k: httpx.Response(503))
    monkeypatch.setattr(time, "sleep", sleeps.append)

    assert (
        geocoding.nominatim_get(
            "https://nominatim.openstreetmap.org/search"
        ).status_code
        == 503
    )
    assert sleeps == [5, 10, 15]
