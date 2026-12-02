from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..config import settings
from ..deps import AdminUser, CurrentUser, DbSession
from ..models import ParkingSpot, Reservation
from ..schemas import SpotOut, SpotSchedule, SpotUpdate, TimeSlot
from ..services import reservations as svc

router = APIRouter(prefix="/spots", tags=["Parking spots"])


def _get_spot(db, spot_id: int) -> ParkingSpot:
    spot = db.get(ParkingSpot, spot_id)
    if spot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Parking spot not found")
    return spot


@router.get("/{spot_id}", response_model=SpotOut)
def get_spot(spot_id: int, db: DbSession):
    return _get_spot(db, spot_id)


@router.get("/{spot_id}/schedule", response_model=SpotSchedule,
            summary="Booked time slots for a spot on a given (campus-local) day")
def spot_schedule(spot_id: int, db: DbSession, _: CurrentUser, day: date | None = None):
    """Shows only *when* the spot is taken — never who booked it."""
    spot = _get_spot(db, spot_id)
    svc.expire_no_shows(db)
    tz = ZoneInfo(settings.campus_timezone)
    day = day or datetime.now(tz).date()
    day_start = datetime.combine(day, time.min, tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)
    day_end = day_start + timedelta(days=1)
    rows = db.scalars(
        select(Reservation)
        .where(Reservation.spot_id == spot.id, svc.overlaps(day_start, day_end))
        .order_by(Reservation.start_time)
    )
    return SpotSchedule(
        spot=SpotOut.model_validate(spot),
        booked_slots=[TimeSlot(start_time=r.start_time, end_time=r.end_time) for r in rows],
    )


@router.patch("/{spot_id}", response_model=SpotOut, summary="Update a spot (admin)")
def update_spot(spot_id: int, data: SpotUpdate, db: DbSession, _: AdminUser):
    spot = _get_spot(db, spot_id)
    changes = data.model_dump(exclude_unset=True)
    if "code" in changes and changes["code"]:
        changes["code"] = changes["code"].upper()
    for key, value in changes.items():
        setattr(spot, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Another spot in this lot already uses that code")
    db.refresh(spot)
    return spot


@router.delete("/{spot_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a spot (admin)")
def delete_spot(spot_id: int, db: DbSession, _: AdminUser):
    spot = _get_spot(db, spot_id)
    if db.scalar(select(func.count(Reservation.id)).where(Reservation.spot_id == spot.id)):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            "Spot has reservation history; set is_active=false instead of deleting")
    db.delete(spot)
    db.commit()
