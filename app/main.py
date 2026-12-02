"""ParkPal — Smart Campus Parking Spot Reservation API.

Run:  uvicorn app.main:app --reload     then open http://127.0.0.1:8000/docs
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse

from . import models  # noqa: F401  (registers tables on Base.metadata)
from .config import settings
from .database import Base, SessionLocal, engine
from .routers import admin, auth, lots, reservations, spots, users
from .seed import seed_demo_data

DESCRIPTION = """
**ParkPal** lets students and staff find and reserve campus parking spots in advance.

### How to try it
1. `POST /api/v1/auth/register` to create an account, or use a demo account
   (`student@parkpal.edu` / `Student12345`, `admin@parkpal.edu` / `Admin12345`).
2. Click **Authorize** and log in with your email as the *username*.
3. Add your car: `POST /api/v1/users/me/vehicles`.
4. Find a free spot: `GET /api/v1/lots/{lot_id}/availability`.
5. Book it: `POST /api/v1/reservations`, then check in / check out on arrival and departure.

Times without a timezone are read as campus local time (Europe/Istanbul); responses are in UTC.
"""

TAGS = [
    {"name": "Auth", "description": "Registration and JWT login"},
    {"name": "My account", "description": "Profile and registered vehicles"},
    {"name": "Parking lots", "description": "Lots, their spots and live availability"},
    {"name": "Parking spots", "description": "Single-spot details and daily schedule"},
    {"name": "Reservations", "description": "Book, cancel, extend, check in and check out"},
    {"name": "Admin", "description": "User management, all reservations, statistics"},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    if settings.seed_demo_data:
        with SessionLocal() as db:
            seed_demo_data(db)
    yield


app = FastAPI(
    title="ParkPal API",
    summary="Smart Campus Parking Spot Reservation API",
    description=DESCRIPTION,
    version=settings.version,
    openapi_tags=TAGS,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

API_PREFIX = "/api/v1"
for r in (auth.router, users.router, lots.router, spots.router, reservations.router, admin.router):
    app.include_router(r, prefix=API_PREFIX)


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse(url="/docs")


@app.get("/health", tags=["Health"], summary="Liveness check")
def health():
    return {"status": "ok", "service": settings.app_name, "version": settings.version}
