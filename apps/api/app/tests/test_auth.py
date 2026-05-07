from fastapi.testclient import TestClient

from app.main import app


def test_me_requires_auth() -> None:
    client = TestClient(app)
    res = client.get("/api/v1/me")
    assert res.status_code == 401
    body = res.json()
    assert body["title"] == "not_authenticated"


def test_me_rejects_malformed_bearer() -> None:
    client = TestClient(app)
    res = client.get("/api/v1/me", headers={"Authorization": "Bearer not-a-real-jwt"})
    assert res.status_code == 401
