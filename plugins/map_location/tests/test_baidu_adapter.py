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
