import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import StudioHostMiddleware


@pytest.mark.parametrize(
    "bind, destination, header, expected",
    [
        ("127.0.0.1", "127.0.0.1", "localhost:8000", True),
        ("127.0.0.1", "127.0.0.1", "192.168.1.10", False),
        ("studio.local", "192.168.1.10", "STUDIO.local:8080", True),
        ("0.0.0.0", "192.168.1.10", "192.168.1.10:8000", True),
        ("0.0.0.0", "192.168.1.10", "192.168.1.11:8000", False),
        ("0.0.0.0", "192.168.1.10", "unrelated.invalid", False),
        ("::", "fd00::10", "[fd00::10]:8000", True),
        ("::", "fd00::10", "[fd00::11]:8000", False),
    ],
)
def test_bind_host_checks(bind, destination, header, expected):
    app = StudioHostMiddleware(FastAPI(), bind)
    scope = {"server": (destination, 8000), "headers": [(b"host", header.encode())]}
    assert app.accepts(scope) is expected


def test_invalid_http_host():
    app = StudioHostMiddleware(FastAPI(), "0.0.0.0")
    with TestClient(app) as client:
        assert client.get("/", headers={"host": "unrelated.invalid"}).status_code == 400


def test_websocket_requires_allowed_host():
    app = StudioHostMiddleware(FastAPI(), "0.0.0.0")
    with TestClient(app) as client, pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/", headers={"host": "unrelated.invalid"}):
            pytest.fail("Unexpected connection")
    assert exc.value.code == 1008
