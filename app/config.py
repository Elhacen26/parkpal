"""Application settings, read from environment variables (see .env.example)."""
import os
from dataclasses import dataclass, field


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    app_name: str = "ParkPal"
    version: str = "1.0.0"
    database_url: str = field(default_factory=lambda: os.getenv("DATABASE_URL", "sqlite:///./parkpal.db"))

    # Security
    secret_key: str = field(default_factory=lambda: os.getenv("SECRET_KEY", "dev-only-secret-change-me-in-production-0123456789"))
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = field(
        default_factory=lambda: int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
    )

    # Campus / business rules
    campus_timezone: str = field(default_factory=lambda: os.getenv("CAMPUS_TIMEZONE", "Europe/Istanbul"))
    min_reservation_minutes: int = field(default_factory=lambda: int(os.getenv("MIN_RESERVATION_MINUTES", "15")))
    max_reservation_hours: int = field(default_factory=lambda: int(os.getenv("MAX_RESERVATION_HOURS", "4")))
    max_advance_days: int = field(default_factory=lambda: int(os.getenv("MAX_ADVANCE_DAYS", "7")))
    max_active_reservations: int = field(default_factory=lambda: int(os.getenv("MAX_ACTIVE_RESERVATIONS", "2")))
    checkin_early_minutes: int = field(default_factory=lambda: int(os.getenv("CHECKIN_EARLY_MINUTES", "15")))
    checkin_grace_minutes: int = field(default_factory=lambda: int(os.getenv("CHECKIN_GRACE_MINUTES", "15")))

    # Misc
    seed_demo_data: bool = field(default_factory=lambda: _bool("SEED_DEMO_DATA", True))
    cors_origins: list[str] = field(
        default_factory=lambda: [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]
    )


settings = Settings()
