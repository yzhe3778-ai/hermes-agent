from plugins.map_location.dashboard.baidu_proxy import (
    build_baidu_proxy_service_host,
    normalize_proxy_path,
    validate_proxy_path,
)


def test_proxy_path_accepts_only_relative_baidu_resource_paths() -> None:
    assert validate_proxy_path("api")
    assert validate_proxy_path("images/blank.gif")
    assert not validate_proxy_path("../api")
    assert not validate_proxy_path("images//blank.gif")
    assert not validate_proxy_path("https://evil.example/api")
    assert not validate_proxy_path(r"images\blank.gif")


def test_baidu_proxy_service_host_has_no_trailing_slash() -> None:
    service_host = build_baidu_proxy_service_host("http://127.0.0.1:43123/")

    assert service_host == (
        "http://127.0.0.1:43123/api/plugins/map-location/_BMapService"
    )
    assert f"{service_host}/getscript" == (
        "http://127.0.0.1:43123/api/plugins/map-location/_BMapService/getscript"
    )


def test_proxy_path_normalizes_only_baidu_extra_leading_slash() -> None:
    assert normalize_proxy_path("/images/logo_hd.png") == "images/logo_hd.png"
    assert normalize_proxy_path("images/logo_hd.png") == "images/logo_hd.png"
    assert normalize_proxy_path("//images/logo_hd.png") is None
    assert normalize_proxy_path("/images//logo_hd.png") is None
    assert normalize_proxy_path("/../api") is None
