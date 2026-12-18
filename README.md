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

## Bootstrap super admin

`scripts/create_super_admin.py` creates or updates the first `super_admin` using `SUPER_ADMIN_EMAIL`, `SUPER_ADMIN_PASSWORD`, `SUPER_ADMIN_PHONE`, and `SUPER_ADMIN_FULL_NAME`:

```bash
uv run python scripts/create_super_admin.py
```

Passwords must be at least 8 characters and contain a letter and a number.

## Authentication flow

- `POST /api/v1/auth/register`: public student registration; returns `registration_number` and a one-time `setup_token` (valid for 24 hours). Academic profile fields may be supplied with registration or completed later.
- `POST /api/v1/auth/set-password`: consumes the setup token and sets an Argon2 password.
- `POST /api/v1/auth/login`: login with registration number or email; returns JWT access and refresh tokens.
- `POST /api/v1/auth/refresh`: rotates the refresh token.
- `POST /api/v1/auth/logout`: revokes the supplied refresh token.
- `GET /api/v1/auth/me`: current user summary.
- `POST /api/v1/auth/change-password`: verifies the current password, changes it, and revokes all refresh tokens.

Registration, password setup, and failed logins are rate limited. Errors use one format: `{"error": {"code": "…", "message": "…", "details": …}}`.

## Campuses, programs, and criteria

- `GET /api/v1/campuses`, `GET /api/v1/campuses/{campus_id}`: public list (active campuses) and detail.
- `POST /api/v1/campuses`, `PATCH /api/v1/campuses/{campus_id}`, `POST /api/v1/campuses/{campus_id}/deactivate`: admin/super_admin.
- `GET /api/v1/programs?campus_id=...`, `GET /api/v1/programs/{program_id}`: public list (active programs at active campuses, including criteria) and detail.
- `POST /api/v1/programs`, `PATCH /api/v1/programs/{program_id}`, `POST /api/v1/programs/{program_id}/deactivate`: admin/super_admin.
- `PUT /api/v1/programs/{program_id}/criteria`: admin/super_admin upserts the program's eligibility criteria.

Program codes, campus codes and combinations are normalized to uppercase. Application windows must include timezone offsets and close after they open. Deactivating a campus hides its programs from public listings.

## Profile and documents (student only)

- `GET /api/v1/profile`, `POST /api/v1/profile`, `PATCH /api/v1/profile`: view, create, and update the current student's profile. Combination values are normalized to uppercase.
- `POST /api/v1/documents`: multipart upload with `type` (`national_id`, `transcript`, `certificate`, `photo`) and `file`. Accepts PDF, JPG, or PNG up to 2 MB; the real file signature is verified and the detected content type is stored. Re-uploading a type requires deleting the existing file first.
- `GET /api/v1/documents`: list the current student's document metadata (never file bytes).
- `GET /api/v1/documents/{document_id}/download`: owner or admin/super_admin only.
- `DELETE /api/v1/documents/{document_id}`: owner only.

While a student has an application in `submitted` or `under_review`, profile edits, document uploads, and document deletion return `409` (`profile_locked` / `documents_locked`). Once a decision is recorded (or the application is withdrawn), they unlock again. Files larger than 2 MB return `413`.

## Applications and eligibility

- `POST /api/v1/applications`: student creates a `draft` application for a program and academic year (`YYYY` or `YYYY/YYYY`). Only one active (`draft`, `submitted`, `under_review`, `approved`) application per student per academic year is allowed (`409 active_application_exists`).
- `GET /api/v1/applications`, `GET /api/v1/applications/{application_id}`: student lists and views their own applications with status history.
- `POST /api/v1/applications/{application_id}/submit`: moves `draft -> submitted` only inside the program's application window, with a complete profile and every required document uploaded (`422 profile_incomplete`, `422 missing_required_documents`, `409 application_window_closed`, `409 program_inactive`). Stores an eligibility snapshot (`eligible` plus per-criterion checks) evaluated at submission time.
- `POST /api/v1/applications/{application_id}/withdraw`: student moves `draft`, `submitted`, or `under_review` to `withdrawn` before a decision. Withdrawing unlocks profile/document edits and the academic year slot.
- Every status change is recorded in `application_history` with actor and note.

## Admin review and admission letters

Admin/super_admin endpoints (students receive `403`):

- `GET /api/v1/admin/applications`: paginated review queue (`page`, `page_size` up to 100) with filters `status`, `program_id`, `campus_id`, `academic_year`, `eligible`, and `search` (student name/email/registration number).
- `GET /api/v1/admin/applications/{application_id}`: full application detail with student summary, profile, document metadata, eligibility snapshot, and status history.
- `POST /api/v1/admin/applications/{application_id}/start-review`: `submitted -> under_review`.
- `POST /api/v1/admin/applications/{application_id}/approve`: `under_review -> approved`. Locks the program row (`SELECT ... FOR UPDATE`), rejects with `409 program_capacity_full` when approved applications for the same program and academic year reach `capacity`, and requires `override_reason` (`422 override_reason_required`) when the eligibility snapshot is not eligible (stored as `decision_reason`).
- `POST /api/v1/admin/applications/{application_id}/reject`: `under_review -> rejected` with a required `reason` (stored as `decision_reason`).
- `POST /api/v1/admin/students/{student_id}/setup-token`: issues a new single-use password setup token for an active student, invalidating previous unused tokens.
- `GET /api/v1/admin/statistics`: totals, application counts by status, and per-program/academic-year capacity usage.

Every review action is appended to `application_history` with the acting admin.

`GET /api/v1/applications/{application_id}/admission-letter`: student owner or admin/super_admin downloads the admission letter as a PDF. Available only once the application is `approved` (`409 application_not_approved` otherwise). Institution name and address come from `ADMISSION_LETTER_INSTITUTION_NAME` and `ADMISSION_LETTER_INSTITUTION_ADDRESS`.

Administrative account management (super_admin only):

- `POST /api/v1/admin/admins`: create an admin (`full_name`, `email`, `phone`, `password`).
- `GET /api/v1/admin/admins`: list admins.
- `POST /api/v1/admin/admins/{admin_id}/deactivate`: deactivate an admin and revoke their refresh tokens.

## Seed data

`scripts/seed.py` populates an idempotent development/test dataset and refuses to run when `ENVIRONMENT` is `production`/`prod`:

- 1 `super_admin`
- 2 admins (`SEED_ADMIN_EMAIL` and optional `SEED_ADMIN2_EMAIL`; defaults derive the second admin from the first)
- 3 campuses, 6 programs with criteria
- 20 students with profiles, required documents, and one application each covering every status (`draft`, `submitted`, `under_review`, `approved`, `rejected`, `withdrawn`)

```bash
uv run python scripts/seed.py
```

All seeded accounts (super_admin, admins, and students) use the fixed development-only password defined by `SEED_PASSWORD` in `scripts/seed.py`. Re-running reports zero added records and resets the seeded accounts' passwords to that value. The first student uses `SEED_STUDENT_EMAIL` and subsequent students derive numbered addresses.

## End-to-end tests

`scripts/e2e_test.py` runs the full API flow over HTTP and automatically asserts that every operation in `/openapi.json` has both a success and a failure case, plus concurrent last-seat approval, admission letters, rate limits, and error-envelope checks.

Safety guards: the script refuses to run when `ENVIRONMENT` is production, refuses non-local database hosts (such as Neon), and refuses databases whose name does not contain `test`, unless explicitly overridden with `E2E_ALLOW_REMOTE=1` / `E2E_ALLOW_NON_TEST_DB=1`. It truncates and recreates test data on the target test database only.

```bash
DB="$(uv run python -c "from dotenv import dotenv_values; print(dotenv_values('.env')['TEST_DATABASE_URL'])")"
DATABASE_URL="$DB" uv run python scripts/e2e_test.py
```

Running with `DATABASE_URL` pointed at the local test database leaves the development database untouched. For the manual Swagger walkthrough covering every endpoint, see `TESTING.md`.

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

## Deploying to Render with Neon

`render.yaml` defines a free-plan Render web service that installs locked dependencies with `uv sync --frozen`, runs `alembic upgrade head` before starting Uvicorn, and uses `/api/v1/health` as its health check. The production database is Neon PostgreSQL, not Render Postgres.

1. Create a Neon project and copy a PostgreSQL connection string for the production database. Include `sslmode=require` (the app also adds it for `*.neon.tech` hostnames). Never commit the URL.
2. In Render, create a new Blueprint from this repository, or create a Web Service manually with the same settings:
   - Runtime: Python (Render automatically installs `uv` because `uv.lock` is present)
   - Plan: Free; Branch: `main`
   - Build command: `uv sync --frozen`
   - Start command: `uv run --frozen alembic upgrade head && uv run --frozen uvicorn app.main:app --host 0.0.0.0 --port $PORT`
   - Health check path: `/api/v1/health`
3. Set these environment variables in Render:
   - `ENVIRONMENT=production`
   - `PYTHON_VERSION=3.14.4`
   - `DATABASE_URL=<Neon connection string with sslmode=require>`
   - `SECRET_KEY=<long random value>` (the Blueprint generates one)
   - `CORS_ORIGINS=<comma-separated allowed frontend origins>`
   - Optionally `ADMISSION_LETTER_INSTITUTION_NAME` and `ADMISSION_LETTER_INSTITUTION_ADDRESS`
4. Deploy. Each deploy runs Alembic migrations against Neon, then starts Uvicorn on `$PORT`.
5. Bootstrap the first `super_admin` once from the Render Shell:
   - Add `SUPER_ADMIN_EMAIL`, `SUPER_ADMIN_PASSWORD`, and `SUPER_ADMIN_PHONE` to the service environment (optional `SUPER_ADMIN_FULL_NAME`).
   - Run `uv run python scripts/create_super_admin.py`.
   - Remove `SUPER_ADMIN_PASSWORD` from the environment later if desired. The password must be at least 8 characters with a letter and a number.
6. Verify the deployment: `GET https://<service>.onrender.com/api/v1/health` should return `{"status":"ok","database":"ok"}`.
7. Never run `scripts/seed.py` or `scripts/e2e_test.py` against production or Neon. Both refuse production environments, and the e2e suite also refuses non-local databases by default.

Free-plan notes: Render free web services spin down after inactivity, so the first request can be slow. The in-process rate limiter resets on restart/cold start and is per worker; keep one worker on the free plan, and move rate-limit state to Redis if you scale to multiple instances.

## API

Base prefix: `/api/v1`. See the feature sections above for all endpoints, and `TESTING.md` for the complete Swagger testing flow.
