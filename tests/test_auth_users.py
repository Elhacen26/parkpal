from .conftest import API, login


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_register_login_me(client):
    r = client.post(f"{API}/auth/register", json={
        "email": "Ali@Student.edu", "full_name": "Ali Ahmed", "student_id": "2203", "password": "Secret123",
    })
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["email"] == "ali@student.edu"  # normalised
    assert body["role"] == "student"
    assert "hashed_password" not in body

    headers = login(client, "ali@student.edu", "Secret123")
    me = client.get(f"{API}/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["full_name"] == "Ali Ahmed"


def test_register_duplicate_and_weak_password(client):
    payload = {"email": "x@test.edu", "full_name": "X User", "password": "Secret123"}
    assert client.post(f"{API}/auth/register", json=payload).status_code == 201
    assert client.post(f"{API}/auth/register", json=payload).status_code == 409
    weak = {"email": "y@test.edu", "full_name": "Y User", "password": "onlyletters"}
    assert client.post(f"{API}/auth/register", json=weak).status_code == 422


def test_login_wrong_password(client):
    client.post(f"{API}/auth/register", json={"email": "z@test.edu", "full_name": "Z", "password": "Secret123"})
    r = client.post(f"{API}/auth/login", data={"username": "z@test.edu", "password": "Wrong1234"})
    assert r.status_code == 401


def test_protected_route_requires_token(client):
    assert client.get(f"{API}/auth/me").status_code == 401
    bad = {"Authorization": "Bearer not-a-real-token"}
    assert client.get(f"{API}/auth/me", headers=bad).status_code == 401


def test_vehicle_crud(client, student):
    h = student["headers"]
    vehicles = client.get(f"{API}/users/me/vehicles", headers=h).json()
    assert vehicles[0]["plate_number"] == "34ABC123"
    # duplicate plate (different formatting) is rejected
    assert client.post(f"{API}/users/me/vehicles", json={"plate_number": "34-abc-123"}, headers=h).status_code == 409
    vid = client.post(f"{API}/users/me/vehicles", json={"plate_number": "06XYZ9"}, headers=h).json()["id"]
    assert client.delete(f"{API}/users/me/vehicles/{vid}", headers=h).status_code == 204
    assert len(client.get(f"{API}/users/me/vehicles", headers=h).json()) == 1


def test_non_admin_cannot_use_admin_routes(client, student):
    assert client.get(f"{API}/admin/stats", headers=student["headers"]).status_code == 403
    r = client.post(f"{API}/lots", json={"name": "Hack Lot", "location": "x"}, headers=student["headers"])
    assert r.status_code == 403
