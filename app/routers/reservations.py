from fastapi import APIRouter, Query, status
from sqlalchemy import select

from ..deps import CurrentUser, DbSession
from ..enums import ReservationStatus
from ..models import Reservation
from ..schemas import ReservationCreate, ReservationExtend, ReservationOut
from ..services import reservations as svc

router = APIRouter(prefix="/reservations", tags=["Reservations"])


def _out(res: Reservation) -> ReservationOut:
    return ReservationOut.model_validate(res)


@router.post("", response_model=ReservationOut, status_code=status.HTTP_201_CREATED,
             summary="Reserve a parking spot")
def create(data: ReservationCreate, user: CurrentUser, db: DbSession):
    """Rules: max 4 h, at most 7 days ahead, max 2 active reservations per user,
    no double-booking of a spot, and no overlapping reservations for the same user."""
    res = svc.create_reservation(db, user, data.spot_id, data.vehicle_id, data.start_time, data.end_time)
    return _out(res)


@router.get("", response_model=list[ReservationOut], summary="My reservations")
def list_mine(
    user: CurrentUser,
    db: DbSession,
    status_filter: ReservationStatus | None = Query(default=None, alias="status"),
    upcoming_only: bool = False,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
):
    svc.expire_no_shows(db)
    q = select(Reservation).where(Reservation.user_id == user.id)
    if status_filter:
        q = q.where(Reservation.status == status_filter)
    if upcoming_only:
        q = q.where(Reservation.end_time > svc.utcnow())
    q = q.order_by(Reservation.start_time.desc()).offset(skip).limit(limit)
    return [_out(r) for r in db.scalars(q)]


@router.get("/{reservation_id}", response_model=ReservationOut)
def get_one(reservation_id: int, user: CurrentUser, db: DbSession):
    svc.expire_no_shows(db)
    return _out(svc.get_reservation_for(db, reservation_id, user))


@router.post("/{reservation_id}/cancel", response_model=ReservationOut)
def cancel(reservation_id: int, user: CurrentUser, db: DbSession):
    res = svc.get_reservation_for(db, reservation_id, user)
    return _out(svc.cancel_reservation(db, res))


@router.post("/{reservation_id}/check-in", response_model=ReservationOut,
             summary="Check in on arrival (opens 15 min before start, closes 15 min after)")
def check_in(reservation_id: int, user: CurrentUser, db: DbSession):
    res = svc.get_reservation_for(db, reservation_id, user)
    return _out(svc.check_in(db, res))


@router.post("/{reservation_id}/check-out", response_model=ReservationOut, summary="Check out when leaving")
def check_out(reservation_id: int, user: CurrentUser, db: DbSession):
    res = svc.get_reservation_for(db, reservation_id, user)
    return _out(svc.check_out(db, res))


@router.post("/{reservation_id}/extend", response_model=ReservationOut, summary="Extend the end time")
def extend(reservation_id: int, data: ReservationExtend, user: CurrentUser, db: DbSession):
    res = svc.get_reservation_for(db, reservation_id, user)
    return _out(svc.extend_reservation(db, res, data.new_end_time))
