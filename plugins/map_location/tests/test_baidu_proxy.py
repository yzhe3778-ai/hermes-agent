from plugins.map_location.dashboard.baidu_proxy import validate_proxy_path


def test_proxy_path_accepts_only_relative_baidu_resource_paths() -> None:
    assert validate_proxy_path("api")
    assert validate_proxy_path("images/blank.gif")
    assert not validate_proxy_path("../api")
    assert not validate_proxy_path("images//blank.gif")
    assert not validate_proxy_path("https://evil.example/api")
    assert not validate_proxy_path(r"images\blank.gif")
