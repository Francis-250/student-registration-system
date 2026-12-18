# Student Registration System

REST API for student registration and campus admission built with FastAPI, PostgreSQL, SQLAlchemy 2, Alembic, and Pydantic v2.

## Stack

- Python 3.14 (`uv` for dependency management)
- FastAPI + Uvicorn
- PostgreSQL + SQLAlchemy 2 (sync sessions, typed `Mapped` models)
- Alembic migrations
- Pydantic v2 / pydantic-settings
- Argon2 password hashing, JWT access and refresh tokens
- pytest + httpx

## Project layout

```text
app/
├── core/       # Configuration, security dependencies, rate limiting
├── db/         # SQLAlchemy base, engine, and session dependency
├── models/     # SQLAlchemy ORM models
├── routers/    # HTTP endpoint modules and API router
├── schemas/    # Pydantic request and response schemas
├── services/   # Application logic
├── utils/      # Shared helpers
└── main.py     # FastAPI application entry point
migrations/     # Alembic environment and versioned migrations
scripts/        # CLI helpers, seeding, and end-to-end tests
```

## Environment

Copy `.env.example` to `.env` and fill in real values. Never commit `.env`.

- `DATABASE_URL` is used by the app and Alembic.
- `TEST_DATABASE_URL` must point to a separate database or branch. Tests, e2e runs, and `alembic downgrade` checks delete data.
- Keep `sslmode=require` for Neon PostgreSQL URLs.
- `SECRET_KEY` must be a long random value in every non-local environment.
- `SUPER_ADMIN_EMAIL` and `SUPER_ADMIN_PASSWORD` bootstrap the first super admin.

## Local setup

1. Install dependencies:

   ```bash
   uv sync
   ```

2. Ensure PostgreSQL is running and the database named in `DATABASE_URL` exists.

3. Apply migrations:

   ```bash
   uv run alembic upgrade head
   ```

4. Run the API:

   ```bash
   uv run fastapi dev app/main.py
   ```

5. Open `http://127.0.0.1:8000/docs`.

## Code quality

```bash
uv run ruff format .
uv run ruff check .
```

## Database schema

Initial migration `0001_initial_schema` creates:

- `users`, `password_setup_tokens`, `refresh_tokens`
- `student_profiles`
- `campuses`, `programs`, `program_criteria`
- `documents`
- `applications`, `application_history`
- sequence `registration_number_seq` for `REG-YYYY-000001` numbers.

The partial unique index `uq_applications_active_student_year` enforces one active application per student per academic year.

Apply the schema with `uv run alembic upgrade head`. To verify a downgrade safely, point `ALEMBIC_DATABASE_URL` at `TEST_DATABASE_URL`: `ALEMBIC_DATABASE_URL="$TEST_DATABASE_URL" uv run alembic downgrade base`.

## API

Base prefix: `/api/v1`. Feature endpoints, authentication, and deployment instructions are added as the phases are completed.
