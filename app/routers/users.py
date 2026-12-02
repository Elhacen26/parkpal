from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from ..deps import CurrentUser, DbSession
from ..enums import ACTIVE_STATUSES
from ..models import Reservation, Vehicle
from ..schemas import UserOut, UserUpdate, VehicleCreate, VehicleOut
from ..security import hash_password

router = APIRouter(prefix="/users/me", tags=["My account"])


@router.get("", response_model=UserOut)
def get_profile(user: CurrentUser):
    return user


@router.patch("", response_model=UserOut)
def update_profile(data: UserUpdate, user: CurrentUser, db: DbSession):
    if data.full_name is not None:
        user.full_name = data.full_name.strip()
    if data.password is not None:
        user.hashed_password = hash_password(data.password)
    db.commit()
    db.refresh(user)
    return user


@router.get("/vehicles", response_model=list[VehicleOut])
def list_vehicles(user: CurrentUser, db: DbSession):
    return list(db.scalars(select(Vehicle).where(Vehicle.owner_id == user.id).order_by(Vehicle.id)))


@router.post("/vehicles", response_model=VehicleOut, status_code=status.HTTP_201_CREATED)
def add_vehicle(data: VehicleCreate, user: CurrentUser, db: DbSession):
    if db.scalar(select(Vehicle).where(Vehicle.plate_number == data.plate_number)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A vehicle with this plate number is already registered")
    vehicle = Vehicle(owner_id=user.id, **data.model_dump())
    db.add(vehicle)
    db.commit()
    db.refresh(vehicle)
    return vehicle


@router.delete("/vehicles/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vehicle(vehicle_id: int, user: CurrentUser, db: DbSession):
    vehicle = db.get(Vehicle, vehicle_id)
    if vehicle is None or vehicle.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found")
    has_active = db.scalar(
        select(Reservation.id).where(Reservation.vehicle_id == vehicle.id, Reservation.status.in_(ACTIVE_STATUSES))
    )
    if has_active:
        raise HTTPException(status.HTTP_409_CONFLICT, "This vehicle has active reservations; cancel them first")
    for res in db.scalars(select(Reservation).where(Reservation.vehicle_id == vehicle.id)):
        res.vehicle_id = None  # keep history, drop the link
    db.delete(vehicle)
    db.commit()
