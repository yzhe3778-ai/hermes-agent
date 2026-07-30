from plugins.map_location.domain.service import MapLocationService, _location_profile


def test_location_profile_detects_office_district() -> None:
    profile = _location_profile({
        "commercial": 4,
        "office": 91,
        "residential": 14,
        "school": 6,
        "transit": 33,
    })

    assert profile["id"] == "office"
    assert profile["label"] == "办公商务型"
    assert "公共交通" not in profile["basis"]


def test_location_profile_marks_balanced_signals_as_mixed() -> None:
    profile = _location_profile({
        "commercial": 12,
        "office": 10,
        "residential": 4,
        "school": 2,
        "transit": 16,
    })

    assert profile["id"] == "mixed"
    assert "商业消费型" in profile["basis"]
    assert "办公商务型" in profile["basis"]


def test_coordinate_scan_uses_user_confirmation_without_fake_geocode_quality(
    monkeypatch,
) -> None:
    class FakeClient:
        def reverse_geocode(self, **_kwargs):
            return {
                "status": 0,
                "result": {
                    "formatted_address": "北京市海淀区上地十街10号",
                    "addressComponent": {"city": "北京市"},
                },
            }

        def search_nearby(self, **_kwargs):
            return {
                "status": 0,
                "total": 1,
                "results": [
                    {
                        "uid": "poi-1",
                        "name": "测试地点",
                        "address": "上地十街",
                        "location": {"lat": 40.058, "lng": 116.308},
                        "detail_info": {"distance": "120"},
                    }
                ],
            }

        def traffic_around(self, **_kwargs):
            return {
                "status": 0,
                "description": "道路畅通",
                "evaluation": {"status": 1, "status_desc": "畅通"},
                "road_traffic": [],
            }

        def weather(self, **_kwargs):
            return {
                "status": 0,
                "result": {
                    "now": {"temp": "28", "rh": "55", "text": "晴"},
                    "forecasts": [],
                    "location": {"city": "北京"},
                },
            }

        def walking_matrix(self, *, destinations, **_kwargs):
            return {
                "status": 0,
                "result": [
                    {
                        "distance": {"value": 180 + index},
                        "duration": {"value": 150 + index},
                    }
                    for index, _ in enumerate(destinations)
                ],
            }

    service = MapLocationService()
    monkeypatch.setattr(service, "_client", lambda: FakeClient())
    scan = service.create_scan(
        address=None,
        city=None,
        business_type="tea_drink",
        budget=None,
        latitude=40.057,
        longitude=116.307,
    )

    assert scan["location"]["source"] == "map_click"
    assert scan["location"]["userConfirmed"] is True
    assert scan["location"]["confidence"] == 0
    assert scan["scorecard"]["hardGates"][0]["passed"] is True
    assert scan["categories"][0]["pois"][0]["latitude"] == 40.058
    assert scan["categories"][0]["pois"][0]["distanceMeters"] == 120
    assert scan["traffic"]["description"] == "畅通"
    assert scan["weather"]["current"]["temperatureCelsius"] == 28
    assert scan["reachability"]["subway"]["distanceMeters"] is not None
