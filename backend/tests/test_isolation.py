from tests.conftest import register_and_login


def test_users_cannot_see_or_delete_each_others_kbs(client):
    alice = register_and_login(client, "alice@example.com")
    bob = register_and_login(client, "bob@example.com")
    kb = client.post("/api/knowledge-bases", json={"name": "private"}, headers=alice).json()

    assert client.get("/api/knowledge-bases", headers=bob).json() == []
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=bob).status_code == 404
    assert client.delete(f"/api/knowledge-bases/{kb['id']}", headers=bob).status_code == 404
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=alice).status_code == 200