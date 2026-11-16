from tests.conftest import register_and_login


def test_register_login_me(client):
    h = register_and_login(client, "a@example.com")
    r = client.get("/api/auth/me", headers=h)
    assert r.status_code == 200 and r.json()["role"] == "user"


def test_duplicate_email_rejected(client):
    client.post("/api/auth/register", json={"email": "a@example.com", "password": "a-long-password-1"})
    r = client.post("/api/auth/register", json={"email": "A@example.com", "password": "a-long-password-1"})
    assert r.status_code == 409


def test_weak_password_rejected(client):
    r = client.post("/api/auth/register", json={"email": "a@example.com", "password": "short"})
    assert r.status_code == 422


def test_wrong_password_and_missing_token(client):
    client.post("/api/auth/register", json={"email": "a@example.com", "password": "a-long-password-1"})
    bad = client.post("/api/auth/login", data={"username": "a@example.com", "password": "nope-nope-nope"})
    assert bad.status_code == 401
    assert client.get("/api/knowledge-bases").status_code == 401