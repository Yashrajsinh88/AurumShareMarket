from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[4]


@pytest.mark.parametrize("name", ["nginx.conf", "nginx.production.conf"])
def test_nginx_never_forwards_caller_supplied_client_ip(name: str) -> None:
    config = (ROOT / "infra" / "nginx" / name).read_text(encoding="utf-8")
    assert "real_ip_header X-Forwarded-For;" in config
    assert "real_ip_recursive on;" in config
    assert "include /etc/nginx/trusted-proxies/*.conf;" in config
    assert "$proxy_add_x_forwarded_for" not in config
    assert config.count("proxy_set_header X-Forwarded-For $remote_addr;") >= 3


@pytest.mark.parametrize("name", ["docker-compose.yml", "docker-compose.production.yml"])
def test_trusted_proxy_config_is_mounted_read_only(name: str) -> None:
    compose = (ROOT / name).read_text(encoding="utf-8")
    assert "./infra/nginx/trusted-proxies:/etc/nginx/trusted-proxies:ro" in compose
