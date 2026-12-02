"""Pydantic request / response schemas.

Datetime convention:
* Input datetimes with a timezone (e.g. ``2026-12-02T09:00:00+03:00`` or ``...Z``) are used as-is.
* Input datetimes *without* a timezone are interpreted as campus local time (CAMPUS_TIMEZONE).
* All output datetimes are returned in UTC (ISO 8601 with a ``Z`` suffix).
"""
import re
from datetime import datetime, time, timezone
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator, model_validator

from .config import settings
from .enums import ReservationStatus, SpotType, UserRole

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def to_aware_utc(dt: datetime) -> datetime:
    """Normalise an input datetime to timezone-aware UTC (naive = campus local time)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=ZoneInfo(settings.campus_timezone))
    return dt.astimezone(timezone.utc)


def _stored_utc(dt: datetime) -> datetime:
    """Stored datetimes are naive UTC; attach the UTC zone for output."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


InputDateTime = Annotated[datetime, AfterValidator(to_aware_utc)]
UTCDateTime = Annotated[datetime, AfterValidator(_stored_utc)]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- Auth / users
class UserCreate(BaseModel):
    email: str = Field(max_length=255, examples=["ali.ahmed@student.halic.edu.tr"])
    full_name: str = Field(min_length=2, max_length=120, examples=["Ali Ahmed"])
    student_id: str | None = Field(default=None, max_length=32, examples=["220301001"])
    password: str = Field(min_length=8, max_length=128, examples=["StrongPass123"])

    @field_validator("email")
    @classmethod
    def _valid_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not _EMAIL_RE.match(v):
            raise ValueError("Invalid email address")
        return v

    @field_validator("password")
    @classmethod
    def _strong_password(cls, v: str) -> str:
        if not (re.search(r"[A-Za-z]", v) and re.search(r"\d", v)):
            raise ValueError("Password must contain at least one letter and one digit")
        return v


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    password: str | None = Field(default=None, min_length=8, max_length=128)


class AdminUserUpdate(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None
    has_accessibility_permit: bool | None = None


class UserOut(ORMModel):
    id: int
    email: str
    full_name: str
    student_id: str | None
    role: UserRole
    has_accessibility_permit: bool
    is_active: bool
    created_at: UTCDateTime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Lifetime in seconds")


# ---------------------------------------------------------------- Vehicles
class VehicleCreate(BaseModel):
    plate_number: str = Field(min_length=2, max_length=20, examples=["34 ABC 123"])
    make: str | None = Field(default=None, max_length=50, examples=["Toyota"])
    model: str | None = Field(default=None, max_length=50, examples=["Corolla"])
    color: str | None = Field(default=None, max_length=30, examples=["White"])

    @field_validator("plate_number")
    @classmethod
    def _normalise_plate(cls, v: str) -> str:
        v = re.sub(r"[\s-]+", "", v).upper()
        if not re.fullmatch(r"[A-Z0-9]{2,15}", v):
            raise ValueError("Plate number may contain only letters and digits")
        return v


class VehicleOut(ORMModel):
    id: int
    plate_number: str
    make: str | None
    model: str | None
    color: str | None


# ---------------------------------------------------------------- Lots
class LotBase(BaseModel):
    name: str = Field(min_length=2, max_length=100, examples=["Engineering Faculty Lot"])
    location: str = Field(min_length=2, max_length=200, examples=["Behind Building B"])
    description: str | None = Field(default=None, max_length=1000)
    open_time: time | None = Field(default=None, examples=["07:00"])
    close_time: time | None = Field(default=None, examples=["23:00"])
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


def _check_hours(open_time: time | None, close_time: time | None) -> None:
    if (open_time is None) != (close_time is None):
        raise ValueError("Provide both open_time and close_time, or neither (open 24/7)")
    if open_time is not None and close_time is not None and open_time >= close_time:
        raise ValueError("open_time must be before close_time")


class LotCreate(LotBase):
    @model_validator(mode="after")
    def _hours(self):
        _check_hours(self.open_time, self.close_time)
        return self


class LotUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    location: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    open_time: time | None = None
    close_time: time | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    is_active: bool | None = None


class LotOut(LotBase, ORMModel):
    id: int
    is_active: bool
    total_spots: int


# ---------------------------------------------------------------- Spots
class SpotCreate(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9-]{1,20}$", examples=["A-12"])
    spot_type: SpotType = SpotType.standard

    @field_validator("code")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()


class SpotBulkCreate(BaseModel):
    prefix: str = Field(pattern=r"^[A-Za-z0-9]{1,5}$", examples=["A"])
    count: int = Field(ge=1, le=500, examples=[20])
    start_number: int = Field(default=1, ge=0)
    spot_type: SpotType = SpotType.standard


class SpotUpdate(BaseModel):
    code: str | None = Field(default=None, pattern=r"^[A-Za-z0-9-]{1,20}$")
    spot_type: SpotType | None = None
    is_active: bool | None = None


class SpotOut(ORMModel):
    id: int
    lot_id: int
    code: str
    spot_type: SpotType
    is_active: bool


class TimeSlot(BaseModel):
    start_time: UTCDateTime
    end_time: UTCDateTime


class SpotSchedule(BaseModel):
    spot: SpotOut
    booked_slots: list[TimeSlot]


class AvailabilityOut(BaseModel):
    lot_id: int
    lot_name: str
    start_time: UTCDateTime
    end_time: UTCDateTime
    total_spots: int
    available_count: int
    available_spots: list[SpotOut]


# ---------------------------------------------------------------- Reservations
class ReservationCreate(BaseModel):
    spot_id: int
    vehicle_id: int
    start_time: InputDateTime = Field(examples=["2026-12-02T09:00:00+03:00"])
    end_time: InputDateTime = Field(examples=["2026-12-02T11:00:00+03:00"])

    @model_validator(mode="after")
    def _order(self):
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class ReservationExtend(BaseModel):
    new_end_time: InputDateTime


class ReservationOut(ORMModel):
    id: int
    user_id: int
    spot_id: int
    spot_code: str
    lot_id: int
    lot_name: str
    vehicle_id: int | None
    plate_number: str | None
    start_time: UTCDateTime
    end_time: UTCDateTime
    status: ReservationStatus
    created_at: UTCDateTime
    checked_in_at: UTCDateTime | None
    checked_out_at: UTCDateTime | None
    cancelled_at: UTCDateTime | None


# ---------------------------------------------------------------- Admin stats
class LotOccupancy(BaseModel):
    lot_id: int
    lot_name: str
    total_spots: int
    occupied_now: int = Field(description="Cars currently checked in")
    reserved_now: int = Field(description="Booked for right now but not yet checked in")
    occupancy_rate: float


class StatsOut(BaseModel):
    total_users: int
    total_lots: int
    total_spots: int
    reservations_by_status: dict[str, int]
    lots: list[LotOccupancy]


class Message(BaseModel):
    detail: str
