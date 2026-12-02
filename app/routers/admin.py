from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import distinct, func, select

from ..deps import AdminUser, DbSession
from ..enums import ReservationStatus, UserRole
from ..models import ParkingLot, ParkingSpot, Reservation, User, utcnow
from ..schemas import AdminUserUpdate, LotOccupancy, ReservationOut, StatsOut, UserOut, to_aware_utc
from ..services import reservations as svc

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/users", response_model=list[UserOut])
def list_users(
    db: DbSession, _: AdminUser,
    role: UserRole | None = None,
    search: str | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
):
    q = select(User).order_by(User.id)
    if role:
        q = q.where(User.role == role)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(User.email.ilike(like) | User.full_name.ilike(like) | User.student_id.ilike(like))
    return list(db.scalars(q.offset(skip).limit(limit)))


@router.patch("/users/{user_id}", response_model=UserOut, summary="Change role / permit / active flag")
def update_user(user_id: int, data: AdminUserUpdate, db: DbSession, admin: AdminUser):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if user.id == admin.id and (data.is_active is False or (data.role and data.role != UserRole.admin)):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot demote or deactivate yourself")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(user, key, value)
    db.commit()
    db.refresh(user)
    return user


@router.get("/reservations", response_model=list[ReservationOut], summary="All reservations with filters")
def list_reservations(
    db: DbSession, _: AdminUser,
    status_filter: ReservationStatus | None = Query(default=None, alias="status"),
    lot_id: int | None = None,
    user_id: int | None = None,
    start_after: datetime | None = None,
    start_before: datetime | None = None,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
):
    svc.expire_no_shows(db)
    q = select(Reservation).join(ParkingSpot)
    if status_filter:
        q = q.where(Reservation.status == status_filter)
    if lot_id:
        q = q.where(ParkingSpot.lot_id == lot_id)
    if user_id:
        q = q.where(Reservation.user_id == user_id)
    if start_after:
        q = q.where(Reservation.start_time >= svc.naive_utc(to_aware_utc(start_after)))
    if start_before:
        q = q.where(Reservation.start_time <= svc.naive_utc(to_aware_utc(start_before)))
    q = q.order_by(Reservation.start_time.desc()).offset(skip).limit(limit)
    return [ReservationOut.model_validate(r) for r in db.scalars(q)]


@router.get("/stats", response_model=StatsOut, summary="Dashboard numbers and live occupancy")
def stats(db: DbSession, _: AdminUser):
    svc.expire_no_shows(db)
    now = utcnow()
    by_status = {s.value: 0 for s in ReservationStatus}
    for st, count in db.execute(select(Reservation.status, func.count()).group_by(Reservation.status)):
        by_status[st.value] = count

    lots_out = []
    for lot in db.scalars(select(ParkingLot).order_by(ParkingLot.name)):
        total = lot.total_spots
        base = (
            select(func.count(distinct(Reservation.spot_id)))
            .select_from(Reservation)
            .join(ParkingSpot)
            .where(ParkingSpot.lot_id == lot.id)
        )
        occupied = db.scalar(base.where(Reservation.status == ReservationStatus.checked_in)) or 0
        reserved = db.scalar(base.where(
            Reservation.status == ReservationStatus.reserved,
            Reservation.start_time <= now,
            Reservation.end_time > now,
        )) or 0
        lots_out.append(LotOccupancy(
            lot_id=lot.id, lot_name=lot.name, total_spots=total,
            occupied_now=occupied, reserved_now=reserved,
            occupancy_rate=round(occupied / total, 3) if total else 0.0,
        ))

    return StatsOut(
        total_users=db.scalar(select(func.count(User.id))) or 0,
        total_lots=db.scalar(select(func.count(ParkingLot.id))) or 0,
        total_spots=db.scalar(select(func.count(ParkingSpot.id))) or 0,
        reservations_by_status=by_status,
        lots=lots_out,
    )
