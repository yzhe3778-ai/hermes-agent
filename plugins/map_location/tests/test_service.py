from plugins.map_location.domain.service import _location_profile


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
