"""Локальные тесты шлюза с имитацией HTTP-ответов catalog; не заменяют verify.py."""
from unittest.mock import patch
import importlib.util
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

spec = importlib.util.spec_from_file_location("gateway_main", Path(__file__).resolve().parents[1] / "gateway/main.py")
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)
client = TestClient(gateway.app)


@pytest.fixture
def upstream():
    original = httpx.AsyncClient
    def install(handler):
        transport = httpx.MockTransport(handler)
        return patch.object(gateway.httpx, "AsyncClient", side_effect=lambda **kw: original(transport=transport, **kw))
    return install


def test_health():
    assert client.get("/healthz").json() == {"status": "ok"}


def test_filter_forwarded(upstream):
    def handler(req):
        assert req.url.path == "/items"
        assert req.url.params["min_quantity"] == "5"
        return httpx.Response(200, json=[{"id": 1, "name": "Проектор", "quantity": 5}])
    with upstream(handler):
        assert client.get("/api/items?min_quantity=5").json()[0]["quantity"] == 5


@pytest.mark.parametrize("method,path,body", [("POST", "/api/items", {"name": "Проектор", "quantity": -1}),
    ("PATCH", "/api/items/1", {"quantity": -1}), ("GET", "/api/items?min_quantity=-1", None)])
def test_invalid(method, path, body):
    assert client.request(method, path, json=body).status_code == 422


def test_create(upstream):
    with upstream(lambda req: httpx.Response(201, json={"id": 1, "name": "Проектор", "quantity": 3})):
        assert client.post("/api/items", json={"name": "Проектор", "quantity": 3}).status_code == 201


def test_patch_missing(upstream):
    with upstream(lambda req: httpx.Response(404, json={"detail": "Не найдено"})):
        assert client.patch("/api/items/42", json={"quantity": 2}).status_code == 404


def test_patch_ok(upstream):
    def handler(req):
        assert req.method == "PATCH" and req.url.path == "/items/1"
        return httpx.Response(200, json={"id": 1, "quantity": 7})
    with upstream(handler):
        assert client.patch("/api/items/1", json={"quantity": 7}).json()["quantity"] == 7


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ReadTimeout])
def test_unavailable(upstream, error):
    def handler(req):
        raise error("internal secret", request=req)
    with upstream(handler):
        res = client.get("/api/items")
        assert res.status_code == 503 and "internal secret" not in res.text
        assert client.get("/api/status").status_code == 503


def test_invalid_upstream(upstream):
    with upstream(lambda req: httpx.Response(200, text="not json")):
        assert client.get("/api/items").status_code == 502


def test_status(upstream):
    with upstream(lambda req: httpx.Response(200, json={"status": "ok"})):
        assert client.get("/api/status").json() == {"status": "ok", "gateway": "ok", "catalog": "ok"}
