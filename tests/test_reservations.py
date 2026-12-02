from datetime import timedelta

from app.enums import ReservationStatus, UserRole
from app.models import Reservation, utcnow

from .conftest import API, in_minutes, iso, login, make_user


def book(client, student, spot_id, start_min=60, end_min=120):
    return client.post(f"{API}/reservations", json={
        "spot_id": spot_id, "vehicle_id": student["vehicle_id"],
        "start_time": iso(in_minutes(start_min)), "end_time": iso(in_minutes(end_min)),
    }, headers=student["headers"])


def test_create_and_list(client, student, lot):
    r = book(client, student, lot["spots"]["A-1"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "reserved"
    assert body["spot_code"] == "A-1"
    assert body["lot_name"] == "Test Lot"
    assert body["plate_number"] == "34ABC123"
    assert body["start_time"].endswith("Z")

    mine = client.get(f"{API}/reservations", headers=student["headers"]).json()
    assert len(mine) == 1


def test_double_booking_rejected(client, db, student, lot):
    assert book(client, student, lot["spots"]["A-1"], 60, 120).status_code == 201
    make_user(db, "other@test.edu")
    oh = login(client, "other@test.edu")
    vid = client.post(f"{API}/users/me/vehicles", json={"plate_number": "06TR77"}, headers=oh).json()["id"]
    r = client.post(f"{API}/reservations", json={
        "spot_id": lot["spots"]["A-1"], "vehicle_id": vid,
        "start_time": iso(in_minutes(90)), "end_time": iso(in_minutes(150)),
    }, headers=oh)
    assert r.status_code == 409
    assert "already booked" in r.json()["detail"]
    # back-to-back is fine
    r = client.post(f"{API}/reservations", json={
        "spot_id": lot["spots"]["A-1"], "vehicle_id": vid,
        "start_time": iso(in_minutes(120)), "end_time": iso(in_minutes(180)),
    }, headers=oh)
    assert r.status_code == 201, r.text


def test_user_cannot_overlap_own_reservations(client, student, lot):
    assert book(client, student, lot["spots"]["A-1"], 60, 120).status_code == 201
    r = book(client, student, lot["spots"]["A-2"], 90, 150)
    assert r.status_code == 409


def test_max_active_reservations(client, student, lot):
    assert book(client, student, lot["spots"]["A-1"], 60, 90).status_code == 201
    assert book(client, student, lot["spots"]["A-1"], 120, 150).status_code == 201
    r = book(client, student, lot["spots"]["A-1"], 180, 210)
    assert r.status_code == 409
    assert "at most" in r.json()["detail"]


def test_time_rules(client, student, lot):
    spot = lot["spots"]["A-1"]
    assert book(client, student, spot, -60, -30).status_code == 400          # in the past
    assert book(client, student, spot, 60, 65).status_code == 400            # < 15 minutes
    assert book(client, student, spot, 60, 60 + 5 * 60).status_code == 400  # > 4 hours
    assert book(client, student, spot, 8 * 24 * 60, 8 * 24 * 60 + 60).status_code == 400  # > 7 days
    assert book(client, student, spot, 120, 60).status_code == 422          # end before start


def test_spot_type_eligibility(client, db, student, lot):
    assert book(client, student, lot["spots"]["S-1"]).status_code == 403
    assert book(client, student, lot["spots"]["ACC-1"]).status_code == 403

    make_user(db, "prof@test.edu", role=UserRole.staff)
    ph = login(client, "prof@test.edu")
    vid = client.post(f"{API}/users/me/vehicles", json={"plate_number": "34PROF1"}, headers=ph).json()["id"]
    r = client.post(f"{API}/reservations", json={
        "spot_id": lot["spots"]["S-1"], "vehicle_id": vid,
        "start_time": iso(in_minutes(60)), "end_time": iso(in_minutes(120)),
    }, headers=ph)
    assert r.status_code == 201, r.text


def test_cannot_use_someone_elses_vehicle_or_reservation(client, db, student, lot):
    rid = book(client, student, lot["spots"]["A-1"]).json()["id"]
    make_user(db, "intruder@test.edu")
    ih = login(client, "intruder@test.edu")
    r = client.post(f"{API}/reservations", json={
        "spot_id": lot["spots"]["A-2"], "vehicle_id": student["vehicle_id"],
        "start_time": iso(in_minutes(60)), "end_time": iso(in_minutes(120)),
    }, headers=ih)
    assert r.status_code == 404
    assert client.get(f"{API}/reservations/{rid}", headers=ih).status_code == 404
    assert client.post(f"{API}/reservations/{rid}/cancel", headers=ih).status_code == 404


def test_cancel_frees_the_spot(client, student, lot):
    rid = book(client, student, lot["spots"]["A-1"]).json()["id"]
    r = client.post(f"{API}/reservations/{rid}/cancel", headers=student["headers"])
    assert r.status_code == 200 and r.json()["status"] == "cancelled"
    assert client.post(f"{API}/reservations/{rid}/cancel", headers=student["headers"]).status_code == 409
    assert book(client, student, lot["spots"]["A-1"]).status_code == 201


def test_check_in_and_check_out(client, student, lot):
    h = student["headers"]
    early = book(client, student, lot["spots"]["A-2"], 120, 150).json()["id"]
    assert client.post(f"{API}/reservations/{early}/check-in", headers=h).status_code == 400  # too early

    rid = book(client, student, lot["spots"]["A-1"], 5, 60).json()["id"]
    r = client.post(f"{API}/reservations/{rid}/check-in", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "checked_in"
    assert client.post(f"{API}/reservations/{rid}/cancel", headers=h).status_code == 409
    r = client.post(f"{API}/reservations/{rid}/check-out", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "completed"


def test_extend(client, student, lot):
    h = student["headers"]
    rid = book(client, student, lot["spots"]["A-1"], 60, 120).json()["id"]
    r = client.post(f"{API}/reservations/{rid}/extend", json={"new_end_time": iso(in_minutes(180))}, headers=h)
    assert r.status_code == 200, r.text
    r = client.post(f"{API}/reservations/{rid}/extend",
                    json={"new_end_time": iso(in_minutes(60 + 5 * 60))}, headers=h)
    assert r.status_code == 400  # would exceed 4 hours


def test_no_show_is_marked_automatically(client, db, student, lot):
    from app.models import User
    user = db.query(User).filter_by(email="student@test.edu").one()
    past = Reservation(user_id=user.id, spot_id=lot["spots"]["A-1"], vehicle_id=student["vehicle_id"],
                       start_time=utcnow() - timedelta(minutes=40), end_time=utcnow() + timedelta(minutes=20))
    db.add(past)
    db.commit()
    r = client.get(f"{API}/reservations/{past.id}", headers=student["headers"])
    assert r.json()["status"] == ReservationStatus.no_show.value
    # the spot is free again for the rest of that window
    assert book(client, student, lot["spots"]["A-1"], 1, 20).status_code == 201


def test_admin_views_and_stats(client, admin_headers, student, lot):
    rid = book(client, student, lot["spots"]["A-1"], 2, 60).json()["id"]
    client.post(f"{API}/reservations/{rid}/check-in", headers=student["headers"])

    all_res = client.get(f"{API}/admin/reservations", headers=admin_headers).json()
    assert len(all_res) == 1
    stats = client.get(f"{API}/admin/stats", headers=admin_headers).json()
    assert stats["reservations_by_status"]["checked_in"] == 1
    test_lot = next(l for l in stats["lots"] if l["lot_id"] == lot["id"])
    assert test_lot["occupied_now"] == 1 and test_lot["total_spots"] == 4

    # admin can cancel / manage users
    users = client.get(f"{API}/admin/users", params={"role": "student"}, headers=admin_headers).json()
    uid = users[0]["id"]
    r = client.patch(f"{API}/admin/users/{uid}", json={"has_accessibility_permit": True}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["has_accessibility_permit"] is True
