"""SQLAlchemy ORM models.

All datetimes are stored as *naive UTC* so SQLite and PostgreSQL behave the same.
"""
from datetime import datetime, time, timezone

from sqlalchemy import DateTime, Enum, Float, ForeignKey, Index, String, Text, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base
from .enums import ReservationStatus, SpotType, UserRole


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(120))
    student_id: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), default=UserRole.student)
    has_accessibility_permit: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    vehicles: Mapped[list["Vehicle"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    reservations: Mapped[list["Reservation"]] = relationship(back_populates="user")


class Vehicle(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    plate_number: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    make: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model: Mapped[str | None] = mapped_column(String(50), nullable=True)
    color: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    owner: Mapped[User] = relationship(back_populates="vehicles")


class ParkingLot(Base):
    __tablename__ = "parking_lots"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    location: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    open_time: Mapped[time | None] = mapped_column(Time, nullable=True)   # campus local time
    close_time: Mapped[time | None] = mapped_column(Time, nullable=True)  # campus local time
    latitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Float, nullable=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    spots: Mapped[list["ParkingSpot"]] = relationship(back_populates="lot", cascade="all, delete-orphan")

    @property
    def total_spots(self) -> int:
        return sum(1 for s in self.spots if s.is_active)


class ParkingSpot(Base):
    __tablename__ = "parking_spots"
    __table_args__ = (UniqueConstraint("lot_id", "code", name="uq_spot_lot_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    lot_id: Mapped[int] = mapped_column(ForeignKey("parking_lots.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(20))
    spot_type: Mapped[SpotType] = mapped_column(Enum(SpotType), default=SpotType.standard)
    is_active: Mapped[bool] = mapped_column(default=True)

    lot: Mapped[ParkingLot] = relationship(back_populates="spots")
    reservations: Mapped[list["Reservation"]] = relationship(back_populates="spot")


class Reservation(Base):
    __tablename__ = "reservations"
    __table_args__ = (Index("ix_res_spot_window", "spot_id", "start_time", "end_time"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    spot_id: Mapped[int] = mapped_column(ForeignKey("parking_spots.id"), index=True)
    vehicle_id: Mapped[int | None] = mapped_column(ForeignKey("vehicles.id", ondelete="SET NULL"), nullable=True)
    start_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    end_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    status: Mapped[ReservationStatus] = mapped_column(
        Enum(ReservationStatus), default=ReservationStatus.reserved, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    checked_out_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped[User] = relationship(back_populates="reservations")
    spot: Mapped[ParkingSpot] = relationship(back_populates="reservations")
    vehicle: Mapped[Vehicle | None] = relationship()

    # Convenience fields used by the response schema
    @property
    def spot_code(self) -> str:
        return self.spot.code

    @property
    def lot_id(self) -> int:
        return self.spot.lot_id

    @property
    def lot_name(self) -> str:
        return self.spot.lot.name

    @property
    def plate_number(self) -> str | None:
        return self.vehicle.plate_number if self.vehicle else None
