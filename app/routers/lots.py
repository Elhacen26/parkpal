from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..deps import AdminUser, CurrentUser, DbSession
from ..enums import SpotType
from ..models import ParkingLot, ParkingSpot, Reservation
from ..schemas import (AvailabilityOut, LotCreate, LotOut, LotUpdate, SpotBulkCreate, SpotCreate, SpotOut,
                       _check_hours, to_aware_utc)
from ..services import reservations as svc

router = APIRouter(prefix="/lots", tags=["Parking lots"])


def _get_lot(db, lot_id: int) -> ParkingLot:
    lot = db.get(ParkingLot, lot_id)
    if lot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Parking lot not found")
    return lot


def _lot_out(lot: ParkingLot) -> LotOut:
    return LotOut.model_validate(lot)


@router.get("", response_model=list[LotOut], summary="List parking lots")
def list_lots(db: DbSession, include_inactive: bool = False, search: str | None = None):
    q = select(ParkingLot).order_by(ParkingLot.name)
    if not include_inactive:
        q = q.where(ParkingLot.is_active.is_(True))
    if search:
        like = f"%{search.strip()}%"
        q = q.where(ParkingLot.name.ilike(like) | ParkingLot.location.ilike(like))
    return [_lot_out(lot) for lot in db.scalars(q)]


@router.get("/{lot_id}", response_model=LotOut)
def get_lot(lot_id: int, db: DbSession):
    return _lot_out(_get_lot(db, lot_id))


@router.post("", response_model=LotOut, status_code=status.HTTP_201_CREATED, summary="Create a lot (admin)")
def create_lot(data: LotCreate, db: DbSession, _: AdminUser):
    if db.scalar(select(ParkingLot).where(ParkingLot.name == data.name)):
        raise HTTPException(status.HTTP_409_CONFLICT, "A lot with this name already exists")
    lot = ParkingLot(**data.model_dump())
    db.add(lot)
    db.commit()
    db.refresh(lot)
    return _lot_out(lot)


@router.patch("/{lot_id}", response_model=LotOut, summary="Update a lot (admin)")
def update_lot(lot_id: int, data: LotUpdate, db: DbSession, _: AdminUser):
    lot = _get_lot(db, lot_id)
    changes = data.model_dump(exclude_unset=True)
    open_t = changes.get("open_time", lot.open_time)
    close_t = changes.get("close_time", lot.close_time)
    try:
        _check_hours(open_t, close_t)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    for key, value in changes.items():
        setattr(lot, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A lot with this name already exists")
    db.refresh(lot)
    return _lot_out(lot)


@router.delete("/{lot_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a lot (admin)")
def delete_lot(lot_id: int, db: DbSession, _: AdminUser):
    """Only lots with no reservation history can be deleted; otherwise deactivate them with PATCH."""
    lot = _get_lot(db, lot_id)
    used = db.scalar(
        select(func.count(Reservation.id)).select_from(Reservation).join(ParkingSpot)
        .where(ParkingSpot.lot_id == lot.id)
    )
    if used:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Lot has reservation history; set is_active=false instead of deleting")
    db.delete(lot)
    db.commit()


# ------------------------------------------------------------------ spots inside a lot
@router.get("/{lot_id}/spots", response_model=list[SpotOut], summary="List spots in a lot")
def list_spots(lot_id: int, db: DbSession, spot_type: SpotType | None = None):
    _get_lot(db, lot_id)
    q = select(ParkingSpot).where(ParkingSpot.lot_id == lot_id).order_by(ParkingSpot.code)
    if spot_type:
        q = q.where(ParkingSpot.spot_type == spot_type)
    return list(db.scalars(q))


@router.post("/{lot_id}/spots", response_model=SpotOut, status_code=status.HTTP_201_CREATED,
             summary="Add one spot (admin)")
def create_spot(lot_id: int, data: SpotCreate, db: DbSession, _: AdminUser):
    _get_lot(db, lot_id)
    spot = ParkingSpot(lot_id=lot_id, code=data.code, spot_type=data.spot_type)
    db.add(spot)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, f"Spot {data.code} already exists in this lot")
    db.refresh(spot)
    return spot


@router.post("/{lot_id}/spots/bulk", response_model=list[SpotOut], status_code=status.HTTP_201_CREATED,
             summary="Add many spots at once, e.g. A-1 … A-20 (admin)")
def create_spots_bulk(lot_id: int, data: SpotBulkCreate, db: DbSession, _: AdminUser):
    _get_lot(db, lot_id)
    prefix = data.prefix.upper()
    codes = [f"{prefix}-{n}" for n in range(data.start_number, data.start_number + data.count)]
    existing = set(db.scalars(
        select(ParkingSpot.code).where(ParkingSpot.lot_id == lot_id, ParkingSpot.code.in_(codes))
    ))
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Spots already exist: {', '.join(sorted(existing))}")
    spots = [ParkingSpot(lot_id=lot_id, code=c, spot_type=data.spot_type) for c in codes]
    db.add_all(spots)
    db.commit()
    for s in spots:
        db.refresh(s)
    return spots


@router.get("/{lot_id}/availability", response_model=AvailabilityOut,
            summary="Find free spots in a lot for a time window")
def availability(
    lot_id: int,
    db: DbSession,
    _: CurrentUser,
    start_time: Annotated[datetime, Query(description="e.g. 2026-12-02T09:00:00+03:00")],
    end_time: Annotated[datetime, Query(description="e.g. 2026-12-02T11:00:00+03:00")],
    spot_type: SpotType | None = None,
):
    lot = _get_lot(db, lot_id)
    start, end = to_aware_utc(start_time), to_aware_utc(end_time)
    if end <= start:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "end_time must be after start_time")
    free = svc.available_spots(db, lot, start, end, spot_type)
    return AvailabilityOut(
        lot_id=lot.id, lot_name=lot.name, start_time=start, end_time=end,
        total_spots=lot.total_spots, available_count=len(free),
        available_spots=[SpotOut.model_validate(s) for s in free],
    )
