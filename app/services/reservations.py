"""Reservation business logic: validation, conflict detection and the status lifecycle.

Lifecycle:  reserved ──check-in──▶ checked_in ──check-out──▶ completed
               │  └─(grace period passes)──▶ no_show
               └──cancel──▶ cancelled
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import and_, func, select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..enums import ACTIVE_STATUSES, ReservationStatus, SpotType, UserRole
from ..models import ParkingLot, ParkingSpot, Reservation, User, Vehicle, utcnow


def _bad_request(msg: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)


def _conflict(msg: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=msg)


def naive_utc(dt: datetime) -> datetime:
    """Convert an aware datetime to the naive-UTC form stored in the DB."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def overlaps(start: datetime, end: datetime):
    """SQL filter: active reservations whose window intersects [start, end)."""
    return and_(
        Reservation.status.in_(ACTIVE_STATUSES),
        Reservation.start_time < end,
        Reservation.end_time > start,
    )


# ------------------------------------------------------------------ housekeeping
def expire_no_shows(db: Session) -> int:
    """Mark reservations that were never checked in (past the grace period) as no-shows."""
    cutoff = utcnow() - timedelta(minutes=settings.checkin_grace_minutes)
    result = db.execute(
        update(Reservation)
        .where(Reservation.status == ReservationStatus.reserved, Reservation.start_time < cutoff)
        .values(status=ReservationStatus.no_show)
        .execution_options(synchronize_session="fetch")
    )
    if result.rowcount:
        db.commit()
    return result.rowcount or 0


# ------------------------------------------------------------------ validation
def validate_window(start: datetime, end: datetime, *, check_start_in_past: bool = True) -> None:
    now = utcnow()
    if end <= start:
        raise _bad_request("end_time must be after start_time")
    if check_start_in_past and start < now - timedelta(minutes=1):
        raise _bad_request("Reservations cannot start in the past")
    if start > now + timedelta(days=settings.max_advance_days):
        raise _bad_request(f"Reservations can be made at most {settings.max_advance_days} days in advance")
    duration = end - start
    if duration < timedelta(minutes=settings.min_reservation_minutes):
        raise _bad_request(f"Minimum reservation length is {settings.min_reservation_minutes} minutes")
    if duration > timedelta(hours=settings.max_reservation_hours):
        raise _bad_request(f"Maximum reservation length is {settings.max_reservation_hours} hours")


def validate_lot_hours(lot: ParkingLot, start: datetime, end: datetime) -> None:
    if lot.open_time is None or lot.close_time is None:
        return  # open 24/7
    tz = ZoneInfo(settings.campus_timezone)
    s = start.replace(tzinfo=timezone.utc).astimezone(tz)
    e = end.replace(tzinfo=timezone.utc).astimezone(tz)
    if s.date() != e.date() or s.time() < lot.open_time or e.time() > lot.close_time:
        raise _bad_request(
            f"{lot.name} is open {lot.open_time:%H:%M}-{lot.close_time:%H:%M} "
            f"({settings.campus_timezone}); the reservation must fit within one day's opening hours"
        )


def check_eligibility(user: User, spot: ParkingSpot) -> None:
    if user.role == UserRole.admin:
        return
    if spot.spot_type == SpotType.staff and user.role != UserRole.staff:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This spot is reserved for staff members")
    if spot.spot_type == SpotType.accessible and not user.has_accessibility_permit:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This spot requires an accessibility permit")


def spot_is_free(db: Session, spot_id: int, start: datetime, end: datetime, exclude_id: int | None = None) -> bool:
    q = select(func.count(Reservation.id)).where(Reservation.spot_id == spot_id, overlaps(start, end))
    if exclude_id is not None:
        q = q.where(Reservation.id != exclude_id)
    return db.scalar(q) == 0


def user_has_overlap(db: Session, user_id: int, start: datetime, end: datetime, exclude_id: int | None = None) -> bool:
    q = select(func.count(Reservation.id)).where(Reservation.user_id == user_id, overlaps(start, end))
    if exclude_id is not None:
        q = q.where(Reservation.id != exclude_id)
    return db.scalar(q) > 0


# ------------------------------------------------------------------ operations
def get_reservation_for(db: Session, reservation_id: int, user: User) -> Reservation:
    """Owner or admin only; others get 404 so IDs are not leaked."""
    res = db.get(Reservation, reservation_id)
    if res is None or (res.user_id != user.id and user.role != UserRole.admin):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reservation not found")
    return res


def create_reservation(db: Session, user: User, spot_id: int, vehicle_id: int,
                       start: datetime, end: datetime) -> Reservation:
    start, end = naive_utc(start), naive_utc(end)
    expire_no_shows(db)

    spot = db.get(ParkingSpot, spot_id)
    if spot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Parking spot not found")
    if not spot.is_active or not spot.lot.is_active:
        raise _conflict("This parking spot is currently unavailable")

    vehicle = db.get(Vehicle, vehicle_id)
    if vehicle is None or vehicle.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vehicle not found in your account")

    validate_window(start, end)
    validate_lot_hours(spot.lot, start, end)
    check_eligibility(user, spot)

    active_count = db.scalar(
        select(func.count(Reservation.id)).where(
            Reservation.user_id == user.id, Reservation.status.in_(ACTIVE_STATUSES)
        )
    )
    if user.role != UserRole.admin and active_count >= settings.max_active_reservations:
        raise _conflict(f"You can hold at most {settings.max_active_reservations} active reservations")
    if user_has_overlap(db, user.id, start, end):
        raise _conflict("You already have a reservation that overlaps this time window")
    if not spot_is_free(db, spot.id, start, end):
        raise _conflict("This spot is already booked for the requested time")

    res = Reservation(user_id=user.id, spot_id=spot.id, vehicle_id=vehicle.id, start_time=start, end_time=end)
    db.add(res)
    db.commit()
    db.refresh(res)
    return res


def cancel_reservation(db: Session, res: Reservation) -> Reservation:
    expire_no_shows(db)
    db.refresh(res)
    if res.status != ReservationStatus.reserved:
        raise _conflict(f"Only upcoming reservations can be cancelled (current status: {res.status.value})")
    res.status = ReservationStatus.cancelled
    res.cancelled_at = utcnow()
    db.commit()
    db.refresh(res)
    return res


def check_in(db: Session, res: Reservation) -> Reservation:
    expire_no_shows(db)
    db.refresh(res)
    if res.status != ReservationStatus.reserved:
        raise _conflict(f"Cannot check in a reservation with status '{res.status.value}'")
    now = utcnow()
    opens = res.start_time - timedelta(minutes=settings.checkin_early_minutes)
    if now < opens:
        raise _bad_request(
            f"Check-in opens {settings.checkin_early_minutes} minutes before the reservation starts"
        )
    res.status = ReservationStatus.checked_in
    res.checked_in_at = now
    db.commit()
    db.refresh(res)
    return res


def check_out(db: Session, res: Reservation) -> Reservation:
    if res.status != ReservationStatus.checked_in:
        raise _conflict(f"Cannot check out a reservation with status '{res.status.value}'")
    res.status = ReservationStatus.completed
    res.checked_out_at = utcnow()
    db.commit()
    db.refresh(res)
    return res


def extend_reservation(db: Session, res: Reservation, new_end: datetime) -> Reservation:
    new_end = naive_utc(new_end)
    expire_no_shows(db)
    db.refresh(res)
    if res.status not in ACTIVE_STATUSES:
        raise _conflict(f"Cannot extend a reservation with status '{res.status.value}'")
    if new_end <= res.end_time:
        raise _bad_request("new_end_time must be later than the current end_time")
    validate_window(res.start_time, new_end, check_start_in_past=False)
    validate_lot_hours(res.spot.lot, res.start_time, new_end)
    if not spot_is_free(db, res.spot_id, res.start_time, new_end, exclude_id=res.id):
        raise _conflict("The spot is booked by someone else in the extended period")
    if user_has_overlap(db, res.user_id, res.start_time, new_end, exclude_id=res.id):
        raise _conflict("The extension overlaps another of your reservations")
    res.end_time = new_end
    db.commit()
    db.refresh(res)
    return res


def available_spots(db: Session, lot: ParkingLot, start: datetime, end: datetime,
                    spot_type: SpotType | None = None) -> list[ParkingSpot]:
    start, end = naive_utc(start), naive_utc(end)
    expire_no_shows(db)
    busy = select(Reservation.spot_id).where(overlaps(start, end))
    q = select(ParkingSpot).where(
        ParkingSpot.lot_id == lot.id, ParkingSpot.is_active.is_(True), ParkingSpot.id.not_in(busy)
    )
    if spot_type is not None:
        q = q.where(ParkingSpot.spot_type == spot_type)
    return list(db.scalars(q.order_by(ParkingSpot.code)))
