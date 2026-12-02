"""Demo data so the API is usable right after the first start."""
from datetime import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from .enums import SpotType, UserRole
from .models import ParkingLot, ParkingSpot, User, Vehicle
from .security import hash_password

DEMO_USERS = [
    # email, name, role, password, permit
    ("admin@parkpal.edu", "ParkPal Admin", UserRole.admin, "Admin12345", False),
    ("staff@parkpal.edu", "Dr. Demo Staff", UserRole.staff, "Staff12345", False),
    ("student@parkpal.edu", "Demo Student", UserRole.student, "Student12345", False),
]

DEMO_LOTS = [
    # name, location, open, close, [(prefix, count, type)]
    ("Main Gate Lot", "Next to the main campus entrance", None, None,
     [("A", 20, SpotType.standard), ("ACC", 2, SpotType.accessible), ("M", 6, SpotType.motorcycle)]),
    ("Engineering Faculty Lot", "Behind the Engineering building", time(7, 0), time(23, 0),
     [("E", 15, SpotType.standard), ("EV", 4, SpotType.ev), ("S", 5, SpotType.staff)]),
    ("Library Garage", "Underground, below the central library", time(8, 0), time(22, 0),
     [("L", 25, SpotType.standard), ("LEV", 2, SpotType.ev)]),
]


def seed_demo_data(db: Session) -> bool:
    if db.scalar(select(User.id).limit(1)) is not None:
        return False  # already seeded / real data exists
    for email, name, role, password, permit in DEMO_USERS:
        db.add(User(email=email, full_name=name, role=role,
                    hashed_password=hash_password(password), has_accessibility_permit=permit))
    db.flush()
    student = db.scalar(select(User).where(User.email == "student@parkpal.edu"))
    db.add(Vehicle(owner_id=student.id, plate_number="34PKP123", make="Toyota", model="Corolla", color="White"))

    for name, location, open_t, close_t, groups in DEMO_LOTS:
        lot = ParkingLot(name=name, location=location, open_time=open_t, close_time=close_t)
        db.add(lot)
        db.flush()
        for prefix, count, spot_type in groups:
            db.add_all(ParkingSpot(lot_id=lot.id, code=f"{prefix}-{n}", spot_type=spot_type)
                       for n in range(1, count + 1))
    db.commit()
    return True
