"""The sample-lending endpoints and order status appear in the public API."""
from fastapi.testclient import TestClient

from main import app


def test_sample_lending_routes_are_mounted():
    paths = app.openapi()["paths"]
    lending = paths["/stops/{stop_id}/sample-authorization"]
    assert {"get", "post", "delete"} <= set(lending)
    assert "/estimates/{estimate_id}" in paths
    assert "/stops/{stop_id}/estimates" in paths


def test_lending_endpoints_require_a_token():
    client = TestClient(app)
    for method in ("get", "post", "delete"):
        response = getattr(client, method)("/stops/1/sample-authorization")
        assert response.status_code == 401
        assert response.json() == {"detail": "Bearer token required"}
