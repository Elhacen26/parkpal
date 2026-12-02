import os

# Must be set before the app is imported: isolated in-memory DB, no demo seed.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-hs256"

from datetime import datetime, timedelta, timezone  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.enums import SpotType, UserRole  # noqa: E402
from app.main import app  # noqa: E402
from app.models import ParkingLot, ParkingSpot, User  # noqa: E402
from app.security import hash_password  # noqa: E402

API = "/api/v1"


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    return TestClient(app)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def in_minutes(m: int) -> datetime:
    return datetime.now(timezone.utc) + timedelta(minutes=m)


def make_user(db, email, role=UserRole.student, password="Password123", permit=False) -> User:
    user = User(email=email, full_name=email.split("@")[0], role=role,
                hashed_password=hash_password(password), has_accessibility_permit=permit)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def login(client, email, password="Password123") -> dict:
    r = client.post(f"{API}/auth/login", data={"username": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def admin_headers(client, db):
    make_user(db, "admin@test.edu", role=UserRole.admin)
    return login(client, "admin@test.edu")


@pytest.fixture
def student(client, db):
    """A logged-in student with one registered vehicle."""
    make_user(db, "student@test.edu")
    headers = login(client, "student@test.edu")
    r = client.post(f"{API}/users/me/vehicles", json={"plate_number": "34 ABC 123"}, headers=headers)
    assert r.status_code == 201, r.text
    return {"headers": headers, "vehicle_id": r.json()["id"]}


@pytest.fixture
def lot(db):
    """A 24/7 lot with spots: A-1, A-2 (standard), S-1 (staff), ACC-1 (accessible)."""
    lot = ParkingLot(name="Test Lot", location="Campus")
    db.add(lot)
    db.flush()
    spots = [
        ParkingSpot(lot_id=lot.id, code="A-1", spot_type=SpotType.standard),
        ParkingSpot(lot_id=lot.id, code="A-2", spot_type=SpotType.standard),
        ParkingSpot(lot_id=lot.id, code="S-1", spot_type=SpotType.staff),
        ParkingSpot(lot_id=lot.id, code="ACC-1", spot_type=SpotType.accessible),
    ]
    db.add_all(spots)
    db.commit()
    return {"id": lot.id, "spots": {s.code: s.id for s in spots}}
