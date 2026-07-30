import httpx
import pytest

from plugins.map_location.adapters.baidu import BaiduMapsClient, BaiduMapsError


def test_geocode_uses_structured_result() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/geocoding/v3/"
        assert request.url.params["address"] == "北京市海淀区上地十街10号"
        return httpx.Response(
            200,
            json={
                "status": 0,
                "result": {
                    "location": {"lat": 40.057, "lng": 116.307},
                    "precise": 1,
                    "confidence": 100,
                    "comprehension": 100,
                },
            },
        )

    client = BaiduMapsClient("secret-value", transport=httpx.MockTransport(handler))
    payload = client.geocode("北京市海淀区上地十街10号", "北京市")

    assert payload["status"] == 0
    assert payload["result"]["confidence"] == 100


def test_provider_error_is_bounded_and_does_not_expose_key() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": 210, "message": "raw body"})

    client = BaiduMapsClient("secret-value", transport=httpx.MockTransport(handler))

    with pytest.raises(BaiduMapsError) as raised:
        client.search_nearby(
            latitude=40.0,
            longitude=116.0,
            query="奶茶店",
            radius=1000,
        )

    assert raised.value.code == "MAP_PROVIDER_PERMISSION"
    assert "secret-value" not in str(raised.value)
    assert "raw body" not in str(raised.value)


def test_reverse_geocode_preserves_coordinate_order() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/reverse_geocoding/v3/"
        assert request.url.params["location"] == "40.057,116.307"
        assert request.url.params["coordtype"] == "bd09ll"
        return httpx.Response(
            200,
            json={
                "status": 0,
                "result": {
                    "formatted_address": "北京市海淀区上地十街10号",
                    "location": {"lat": 40.057, "lng": 116.307},
                },
            },
        )

    client = BaiduMapsClient("secret-value", transport=httpx.MockTransport(handler))
    payload = client.reverse_geocode(latitude=40.057, longitude=116.307)
    assert payload["result"]["formatted_address"].endswith("10号")


def test_live_endpoints_use_baidu_coordinate_contracts() -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/weather/v1/":
            assert request.url.params["location"] == "116.307,40.057"
        if request.url.path == "/routematrix/v2/walking":
            assert request.url.params["origins"] == "40.057,116.307"
            assert request.url.params["destinations"] == "40.058,116.308|40.059,116.309"
        return httpx.Response(200, json={"status": 0, "result": []})

    client = BaiduMapsClient("secret-value", transport=httpx.MockTransport(handler))
    client.traffic_around(latitude=40.057, longitude=116.307, radius=1000)
    client.weather(latitude=40.057, longitude=116.307)
    client.walking_matrix(
        latitude=40.057,
        longitude=116.307,
        destinations=[(40.058, 116.308), (40.059, 116.309)],
    )
    assert paths == [
        "/traffic/v1/around",
        "/weather/v1/",
        "/routematrix/v2/walking",
    ]


def test_malformed_status_is_bounded() -> None:
    client = BaiduMapsClient(
        "secret-value",
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"status": "not-a-number"})
        ),
    )
    with pytest.raises(BaiduMapsError) as raised:
        client.weather(latitude=40.0, longitude=116.0)
    assert raised.value.code == "MAP_PROVIDER_INVALID_RESPONSE"
