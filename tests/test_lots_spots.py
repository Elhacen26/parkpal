from .conftest import API, in_minutes, iso


def test_admin_creates_lot_and_bulk_spots(client, admin_headers):
    r = client.post(f"{API}/lots", json={
        "name": "North Lot", "location": "North gate", "open_time": "07:00", "close_time": "22:00",
    }, headers=admin_headers)
    assert r.status_code == 201, r.text
    lot_id = r.json()["id"]

    r = client.post(f"{API}/lots/{lot_id}/spots/bulk",
                    json={"prefix": "n", "count": 5, "spot_type": "ev"}, headers=admin_headers)
    assert r.status_code == 201, r.text
    assert [s["code"] for s in r.json()] == ["N-1", "N-2", "N-3", "N-4", "N-5"]

    # duplicates rejected
    r = client.post(f"{API}/lots/{lot_id}/spots", json={"code": "N-3"}, headers=admin_headers)
    assert r.status_code == 409

    lot = client.get(f"{API}/lots/{lot_id}").json()
    assert lot["total_spots"] == 5


def test_lot_hours_validation(client, admin_headers):
    r = client.post(f"{API}/lots", json={"name": "Bad", "location": "x", "open_time": "22:00",
                                         "close_time": "07:00"}, headers=admin_headers)
    assert r.status_code == 422
    r = client.post(f"{API}/lots", json={"name": "Half", "location": "x", "open_time": "07:00"},
                    headers=admin_headers)
    assert r.status_code == 422


def test_availability_excludes_booked_spot(client, student, lot):
    h = student["headers"]
    start, end = in_minutes(60), in_minutes(120)
    params = {"start_time": iso(start), "end_time": iso(end)}

    before = client.get(f"{API}/lots/{lot['id']}/availability", params=params, headers=h).json()
    assert before["available_count"] == 4

    r = client.post(f"{API}/reservations", json={
        "spot_id": lot["spots"]["A-1"], "vehicle_id": student["vehicle_id"],
        "start_time": iso(start), "end_time": iso(end),
    }, headers=h)
    assert r.status_code == 201, r.text

    after = client.get(f"{API}/lots/{lot['id']}/availability", params=params, headers=h).json()
    assert after["available_count"] == 3
    assert "A-1" not in [s["code"] for s in after["available_spots"]]

    only_std = client.get(f"{API}/lots/{lot['id']}/availability",
                          params={**params, "spot_type": "standard"}, headers=h).json()
    assert [s["code"] for s in only_std["available_spots"]] == ["A-2"]


def test_spot_schedule_hides_owner(client, student, lot):
    from zoneinfo import ZoneInfo
    h = student["headers"]
    start, end = in_minutes(30), in_minutes(90)
    client.post(f"{API}/reservations", json={
        "spot_id": lot["spots"]["A-2"], "vehicle_id": student["vehicle_id"],
        "start_time": iso(start), "end_time": iso(end),
    }, headers=h)
    day = start.astimezone(ZoneInfo("Europe/Istanbul")).date().isoformat()
    r = client.get(f"{API}/spots/{lot['spots']['A-2']}/schedule", params={"day": day}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body["booked_slots"]) == 1
    assert "user_id" not in body["booked_slots"][0]


def test_cannot_delete_lot_with_history(client, admin_headers, student, lot):
    client.post(f"{API}/reservations", json={
        "spot_id": lot["spots"]["A-1"], "vehicle_id": student["vehicle_id"],
        "start_time": iso(in_minutes(60)), "end_time": iso(in_minutes(120)),
    }, headers=student["headers"])
    assert client.delete(f"{API}/lots/{lot['id']}", headers=admin_headers).status_code == 409
    r = client.patch(f"{API}/lots/{lot['id']}", json={"is_active": False}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["is_active"] is False
