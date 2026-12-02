"""Enumerations shared by the ORM models and the API schemas."""
import enum


class UserRole(str, enum.Enum):
    student = "student"
    staff = "staff"
    admin = "admin"


class SpotType(str, enum.Enum):
    standard = "standard"
    ev = "ev"                  # electric-vehicle charging spot
    accessible = "accessible"  # requires an accessibility permit
    motorcycle = "motorcycle"
    staff = "staff"            # reserved for staff / admins


class ReservationStatus(str, enum.Enum):
    reserved = "reserved"      # booked, not yet arrived
    checked_in = "checked_in"  # car is in the spot
    completed = "completed"    # checked out
    cancelled = "cancelled"    # cancelled by the user or an admin
    no_show = "no_show"        # not checked in within the grace period


# Reservations in these states block the spot for their time window.
ACTIVE_STATUSES = (ReservationStatus.reserved, ReservationStatus.checked_in)
