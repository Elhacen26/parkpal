# ParkPal — Smart Campus Parking Spot Reservation API

ParkPal is a REST API built with **FastAPI** that lets students and staff find a free parking
spot on campus, reserve it in advance, check in on arrival and check out when they leave.
Administrators manage lots and spots, users and see live occupancy statistics.

---

## Features

| Area | What it does |
|---|---|
| **Authentication** | Registration, JWT login (OAuth2 password flow), PBKDF2-SHA256 password hashing |
| **Roles** | `student`, `staff`, `admin` with role-based access control |
| **Vehicles** | Users register their cars (plate numbers normalised, unique) |
| **Parking lots** | Name, location, GPS, opening hours, active/inactive |
| **Spots** | Types: `standard`, `ev`, `accessible`, `motorcycle`, `staff`; bulk creation (A-1 … A-20) |
| **Availability search** | Free spots in a lot for any time window, filterable by spot type |
| **Reservations** | Book, list, cancel, extend, check in, check out |
| **Conflict detection** | No double-booking of a spot, no overlapping bookings for the same user |
| **No-show handling** | Bookings not checked in within 15 min of the start are marked `no_show` and the spot is freed |
| **Spot schedule** | Booked time slots for a spot on a given day (without revealing who booked) |
| **Admin dashboard** | All reservations with filters, user management, live occupancy per lot |
| **Docs** | Interactive Swagger UI at `/docs`, ReDoc at `/redoc` |

## Business rules (configurable in `.env`)

| Rule | Default |
|---|---|
| Minimum / maximum reservation length | 15 minutes / 4 hours |
| How far ahead you can book | 7 days |
| Active reservations per user (`reserved` + `checked_in`) | 2 |
| Check-in window opens | 15 min before start |
| Grace period before `no_show` | 15 min after start |
| Lot opening hours | Booking must fit inside them (lots without hours are 24/7) |
| `staff` spots | Staff and admins only |
| `accessible` spots | Users with an accessibility permit (set by an admin) |

### Reservation lifecycle

```
reserved ──check-in──▶ checked_in ──check-out──▶ completed
   │  └──(grace period passes)──▶ no_show
   └──cancel──▶ cancelled
```

---

## Tech stack

- **FastAPI**: web framework, validation and OpenAPI docs
- **SQLAlchemy 2.0**: ORM (SQLite by default; set `DATABASE_URL` for PostgreSQL)
- **Pydantic v2**: request and response schemas
- **PyJWT**: access tokens
- **pytest + TestClient**: automated tests

## Project structure

```
parkpal/
├── app/
│   ├── main.py              # FastAPI app, routers, CORS, startup (tables + demo data)
│   ├── config.py            # Settings from environment variables
│   ├── database.py          # Engine, session, get_db dependency
│   ├── enums.py             # UserRole, SpotType, ReservationStatus
│   ├── models.py            # ORM models: User, Vehicle, ParkingLot, ParkingSpot, Reservation
│   ├── schemas.py           # Pydantic request/response models
│   ├── security.py          # Password hashing, JWT
│   ├── deps.py              # CurrentUser / AdminUser dependencies
│   ├── seed.py              # Demo users, lots and spots
│   ├── services/
│   │   └── reservations.py  # Business logic (rules, conflicts, lifecycle)
│   └── routers/             # auth, users, lots, spots, reservations, admin
├── tests/                   # 24 API tests (pytest)
├── requirements.txt
├── Dockerfile
└── .env.example
```

## Data model

```
User 1───* Vehicle
User 1───* Reservation *───1 ParkingSpot *───1 ParkingLot
                │
                └───0..1 Vehicle
```

---

## Getting started

```bash
# 1. Create a virtual environment
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. (optional) configure
cp .env.example .env               # then edit values; or just use the defaults

# 4. Run
uvicorn app.main:app --reload
```

Open **http://127.0.0.1:8000/docs**.

On first start the database is created and seeded with demo data:

| Account | Password | Role |
|---|---|---|
| admin@parkpal.edu | Admin12345 | admin |
| staff@parkpal.edu | Staff12345 | staff |
| student@parkpal.edu | Student12345 | student (has car `34PKP123`) |

Lots: *Main Gate Lot* (24/7), *Engineering Faculty Lot* (07:00–23:00) and *Library Garage* (08:00–22:00), with 84 spots in total.

### Run the tests

```bash
pytest -v
```

### Docker

```bash
docker build -t parkpal .
docker run -p 8000:8000 parkpal
```

---

## API reference (prefix `/api/v1`)

| Method | Endpoint | Auth | Description |
|---|---|---|---|
| POST | `/auth/register` | – | Create an account |
| POST | `/auth/login` | – | Get a JWT (form fields `username`=email, `password`) |
| GET | `/auth/me` | user | Current user |
| GET / PATCH | `/users/me` | user | View / update profile |
| GET / POST | `/users/me/vehicles` | user | List / add vehicles |
| DELETE | `/users/me/vehicles/{id}` | user | Remove a vehicle |
| GET | `/lots` | – | List lots (`search`, `include_inactive`) |
| GET | `/lots/{id}` | – | Lot details |
| POST / PATCH / DELETE | `/lots`, `/lots/{id}` | admin | Manage lots |
| GET | `/lots/{id}/spots` | – | Spots in a lot (`spot_type`) |
| POST | `/lots/{id}/spots` | admin | Add a spot |
| POST | `/lots/{id}/spots/bulk` | admin | Add many spots |
| GET | `/lots/{id}/availability` | user | Free spots for `start_time`–`end_time` |
| GET | `/spots/{id}` | – | Spot details |
| GET | `/spots/{id}/schedule` | user | Booked slots on a `day` |
| PATCH / DELETE | `/spots/{id}` | admin | Manage a spot |
| POST | `/reservations` | user | Create a reservation |
| GET | `/reservations` | user | My reservations (`status`, `upcoming_only`, paging) |
| GET | `/reservations/{id}` | owner/admin | One reservation |
| POST | `/reservations/{id}/cancel` | owner/admin | Cancel |
| POST | `/reservations/{id}/check-in` | owner/admin | Check in |
| POST | `/reservations/{id}/check-out` | owner/admin | Check out |
| POST | `/reservations/{id}/extend` | owner/admin | Extend end time |
| GET | `/admin/users` | admin | List / search users |
| PATCH | `/admin/users/{id}` | admin | Change role, permit, active flag |
| GET | `/admin/reservations` | admin | All reservations with filters |
| GET | `/admin/stats` | admin | Counts and live occupancy |
| GET | `/health` | – | Liveness check |

**Times:** send ISO 8601 (`2026-12-02T09:00:00+03:00`). A time without an offset is read as
campus local time (`Europe/Istanbul`). Responses are always in UTC (`...Z`).

**Errors:** `400` broken business rule · `401` not logged in · `403` not allowed ·
`404` not found · `409` conflict (double booking, limits, duplicates) · `422` invalid input.

## Example walkthrough (curl)

```bash
BASE=http://127.0.0.1:8000/api/v1

# Log in as the demo student
TOKEN=$(curl -s -X POST $BASE/auth/login \
  -d "username=student@parkpal.edu&password=Student12345" | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
AUTH="Authorization: Bearer $TOKEN"

# Free standard spots in lot 1 tomorrow 09:00–11:00
curl -s -H "$AUTH" "$BASE/lots/1/availability?start_time=2026-12-02T09:00:00%2B03:00&end_time=2026-12-02T11:00:00%2B03:00&spot_type=standard"

# Book spot 1 with vehicle 1
curl -s -X POST -H "$AUTH" -H "Content-Type: application/json" $BASE/reservations \
  -d '{"spot_id":1,"vehicle_id":1,"start_time":"2026-12-02T09:00:00+03:00","end_time":"2026-12-02T11:00:00+03:00"}'

# Booking the same spot again for an overlapping time returns 409 Conflict
```

## Design notes

- **Layered design**: routers handle HTTP, `services/reservations.py` holds the rules, and models and schemas are kept separate. The business logic is easy to test and reuse.
- **Overlap check**: two windows `[s1,e1)` and `[s2,e2)` conflict when `s1 < e2 and e1 > s2`. Back-to-back bookings (10:00–11:00 and 11:00–12:00) are allowed.
- **No-shows** are marked lazily whenever reservations are read or written, so no background scheduler is needed.
- **Privacy**: other users only get a 404 for your reservations, and spot schedules show times only.
- **Possible extensions**: QR-code check-in at the gate, email and push reminders, a payment or penalty system for repeated no-shows, a web or mobile front end, and Alembic migrations with PostgreSQL row locking for heavy concurrency.
