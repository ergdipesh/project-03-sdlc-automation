import json
import time

import jwt

from sdlc import auth


def test_public_and_protected_routes(anonymous):
    assert anonymous.get("/health").status_code == 200
    for path, methods in anonymous.get("/openapi.json").json()["paths"].items():
        if path in {"/health", "/auth/login"}:
            continue
        for method, operation in methods.items():
            assert operation.get("security"), path
            assert anonymous.request(method, path).status_code == 401, path


def test_demo_store_and_invalid_login(anonymous, tmp_path):
    for name, password in [("teacher", "wrong"), ("unknown", "lesson-secret")]:
        result = anonymous.post("/auth/login", json={"username": name, "password": password})
        assert result.status_code == 401
        assert result.json()["detail"] == "Invalid username or password"
    raw = (tmp_path / "users.json").read_text()
    assert "lesson-secret" not in raw
    assert json.loads(raw)["teacher"]["pbkdf2_sha256"]


def test_session_logout(client):
    assert client.get("/auth/me").json()["username"] == "teacher"
    assert client.post("/auth/logout").is_success
    assert client.get("/auth/me").status_code == 401
    assert client.get("/projects").status_code == 401
    assert client.post("/auth/login", json={"username": "teacher", "password": "lesson-secret"}).is_success


def test_expired_and_invalid_tokens(anonymous):
    now = int(time.time())
    claims = {"sub": "teacher", "iat": now - 90, "exp": now - 1, "jti": "expired"}
    expired = jwt.encode(claims, auth._key, algorithm="HS256")
    invalid = jwt.encode(dict(claims, exp=now + 60), b"x" * 32, algorithm="HS256")
    for token in [expired, invalid, "malformed"]:
        result = anonymous.get("/projects", headers={"Authorization": "Bearer " + token})
        assert result.status_code == 401
        assert result.headers["www-authenticate"] == "Bearer"
