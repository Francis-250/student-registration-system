# Testing Flow

Base path: `/api/v1`

Base URL: `http://127.0.0.1:8000` (or the deployed API:
`https://<your-service>.onrender.com`). The root and health endpoints are
outside `/api/v1`: `GET /` and `GET /health` (`GET /api/v1/health` is the
documented health endpoint).

For protected endpoints: login, copy `access_token`, click **Authorize** in
Swagger and paste it. The seeded accounts below are for development only. Run
`uv run python scripts/seed.py` first (it refuses to run in production).

| Role | Email | Password |
| --- | --- | --- |
| Super Admin | `superadmin@student-registration.local` | `SUPER_ADMIN_PASSWORD` from `.env` |
| Admin | `admin@example.com` | `SEED_ADMIN_PASSWORD` from `.env` |
| Admin | `admin2@example.com` | same as `SEED_ADMIN_PASSWORD` unless `SEED_ADMIN2_PASSWORD` is set |
| Student | `student@example.com` | `SEED_STUDENT_PASSWORD` from `.env` |
| Students 2–20 | `student2@example.com` … `student20@example.com` | `SEED_STUDENT_PASSWORD` from `.env` |

Seed data also includes 3 campuses and 6 programs with criteria. The first
seeded student uses `student@example.com`; the remaining students use
`student2@example.com` through `student20@example.com`. Seeded applications
cover every status:

| Students | Seeded application status |
| --- | --- |
| 1–4 (`student@example.com`, `student2`, `student3`, `student4`) | `draft` |
| 5–8 | `submitted` |
| 9–12 | `under_review` |
| 13–16 | `approved` |
| 17–19 | `rejected` |
| 20 | `withdrawn` |

Seeded programs:

| Campus | Code | Program | Capacity | Min average | Age | Allowed combinations | Earliest completion | Required documents |
| --- | --- | --- | ---: | ---: | --- | --- | ---: | --- |
| Kigali Main Campus (`KGL`) | `CS` | Computer Science | 50 | 65.00 | 16–25 | `PCM`, `MPC`, `PCB` | 2020 | `national_id`, `transcript` |
| Kigali Main Campus (`KGL`) | `EE` | Electrical Engineering | 40 | 60.00 | 16–28 | `PCM`, `MPC`, `MEG` | 2019 | `national_id`, `transcript`, `certificate` |
| Huye Campus (`HUY`) | `NUR` | Nursing | 60 | 60.00 | 17–30 | `PCB`, `BCP`, `MCB` | 2018 | `national_id`, `transcript`, `certificate` |
| Huye Campus (`HUY`) | `AGR` | Agronomy | 45 | 55.00 | 16–35 | `PCB`, `MCB`, `HEG` | 2015 | `national_id`, `transcript` |
| Musanze Campus (`MUS`) | `TTM` | Tourism Management | 35 | 50.00 | 16–35 | `HEG`, `HGL`, `HEL` | 2015 | `national_id`, `transcript` |
| Musanze Campus (`MUS`) | `CIV` | Civil Engineering | 30 | 58.00 | 16–30 | `PCM`, `MPC`, `MEG` | 2018 | `national_id`, `transcript`, `certificate` |

Use unique emails, phone numbers and national IDs when repeating the flow so
the seed data is not duplicated or mutated. All errors use one envelope:
`{"error": {"code": "…", "message": "…", "details": …}}`.

Passwords must be at least 8 characters and contain at least one letter and one
number. Registration, password setup and failed logins are rate limited:
5 registration requests per hour per IP, 5 password setup requests per 15
minutes per IP + registration number, and 5 failed logins per 5 minutes per
IP + identifier. Rate-limited responses return `429 rate_limit_exceeded` with
`Retry-After`.

---

## 1. Root

**Endpoint:** `GET /`
**Access:** Public
**Body:** none

Returns `{"message": "Welcome to Student Registration System"}` (`200`).

---

## 2. Health check

**Endpoint:** `GET /api/v1/health` (also `GET /health`, which is hidden from
the OpenAPI schema)
**Access:** Public
**Body:** none

Returns `{"status": "ok", "database": "ok"}` (`200`). Returns `503` with
`database_unavailable` if PostgreSQL is unreachable.

---

## 3. Register

**Endpoint:** `POST /api/v1/auth/register`
**Access:** Public
**Body (with complete profile):**

```json
{
  "full_name": "Diane Mukamana",
  "email": "diane.flow@example.com",
  "phone": "+250788123456",
  "date_of_birth": "2005-05-10",
  "gender": "female",
  "national_id": "FLOW-NID-2026-001",
  "district": "Gasabo",
  "address": "Kigali, Nyarutarama",
  "previous_school": "Kigali Secondary School",
  "completion_year": 2022,
  "average_score": 82.5,
  "combination": "PCM"
}
```

**Body (minimal registration, profile completed later):**

```json
{
  "full_name": "Diane Mukamana",
  "email": "diane.flow@example.com",
  "phone": "+250788123456"
}
```

Creates a `student` account (`201`) and returns `id`, a `registration_number`
matching `REG-YYYY-000001`, a one-time `setup_token`, `setup_token_expires_at`
(24 hours by default), `profile_completed` and `message`. Registration always
creates the `student` role. Copy `id`, `registration_number` and `setup_token`.
The 9 optional profile fields are all-or-nothing: sending only some of them
returns `422 validation_error`. A duplicate email returns `409
email_already_registered`; a duplicate phone returns `409
phone_already_registered`; a duplicate national ID returns `409
national_id_already_registered`.

---

## 4. Set password

**Endpoint:** `POST /api/v1/auth/set-password`
**Access:** Public with a valid setup token
**Body:**

```json
{
  "registration_number": "REG-2026-000001",
  "setup_token": "<paste setup_token from register>",
  "password": "NewStudent123!"
}
```

Sets the Argon2 password (`200`). The setup token is single-use and expires
after 24 hours; reusing it or sending an invalid token returns `400
invalid_setup_token`. A password that fails the policy returns `422
validation_error`. Setting a password revokes existing refresh tokens.

---

## 5. Login

**Endpoint:** `POST /api/v1/auth/login`
**Access:** Public
**Body (student, by email):**

```json
{
  "identifier": "student@example.com",
  "password": "<SEED_STUDENT_PASSWORD>"
}
```

**Body (student, by registration number):**

```json
{
  "identifier": "REG-2026-000001",
  "password": "NewStudent123!"
}
```

**Body (admin):**

```json
{
  "identifier": "admin@example.com",
  "password": "<SEED_ADMIN_PASSWORD>"
}
```

**Body (super admin):**

```json
{
  "identifier": "superadmin@student-registration.local",
  "password": "<SUPER_ADMIN_PASSWORD>"
}
```

Returns `access_token`, `refresh_token`, `token_type` (`bearer`), `expires_in`,
`refresh_expires_at` and `user` (`200`). Copy `access_token` into Swagger
**Authorize**. Copy `refresh_token` for the refresh and logout steps. Wrong
credentials return `401 invalid_credentials`; a deactivated account returns
`403 account_inactive`; repeated failed attempts return `429
rate_limit_exceeded`.

---

## 6. Current user

**Endpoint:** `GET /api/v1/auth/me`
**Access:** Authenticated (student, admin or super_admin)
**Body:** none

Returns the logged-in user's summary (`200`) without `password_hash`. Without a
valid access token it returns `401 unauthorized` or `401 invalid_token`. A
deactivated account returns `403 account_inactive`.

---

## 7. Refresh token

**Endpoint:** `POST /api/v1/auth/refresh`
**Access:** Public with a valid refresh token
**Body:**

```json
{
  "refresh_token": "<paste refresh_token from login>"
}
```

Returns a new access/refresh token pair (`200`). The old refresh token is
revoked; reusing it returns `401 invalid_token`.

---

## 8. Logout

**Endpoint:** `POST /api/v1/auth/logout`
**Access:** Authenticated (access token required)
**Body (optional):**

```json
{
  "refresh_token": "<paste refresh_token from login>"
}
```

Returns `{"message": "Logged out successfully."}` (`200`) and revokes the
supplied refresh token. Without an access token it returns `401 unauthorized`.
Existing access tokens remain valid until they expire unless the account is
deactivated.

---

## 9. Change password

**Endpoint:** `POST /api/v1/auth/change-password`
**Access:** Authenticated (any role)
**Body:**

```json
{
  "current_password": "NewStudent123!",
  "new_password": "UpdatedStudent456!"
}
```

Changes the password (`200`) and revokes all refresh tokens. A wrong current
password returns `400 invalid_current_password`; using the same password
returns `400 password_unchanged`; an invalid new password returns `422
validation_error`.

---

## 10. List campuses

**Endpoint:** `GET /api/v1/campuses`
**Access:** Public
**Body:** none

Returns active campuses (`200`), including the seeded `KGL`, `HUY` and `MUS`
campuses. Copy a campus `id` for creating programs.

---

## 11. Get campus

**Endpoint:** `GET /api/v1/campuses/{campus_id}`
**Access:** Public
**Body:** none
**Path param:** paste a campus `id`

Returns one campus (`200`). An unknown id returns `404 campus_not_found`.

---

## 12. Create campus

**Endpoint:** `POST /api/v1/campuses`
**Access:** Admin or Super Admin
**Body:**

```json
{
  "name": "Flow Test Campus",
  "code": "FLOW",
  "district": "Gasabo"
}
```

Creates a campus (`201`). `code` is normalized to uppercase. Copy the returned
`id`. Duplicate name returns `409 campus_name_taken`; duplicate code returns
`409 campus_code_taken`; a student receives `403 forbidden`.

---

## 13. Update campus

**Endpoint:** `PATCH /api/v1/campuses/{campus_id}`
**Access:** Admin or Super Admin
**Path param:** paste the temporary campus `id`
**Body:**

```json
{
  "district": "Kigali City"
}
```

Accepts any partial combination of `name`, `code` and `district`. Returns the
updated campus (`200`). An empty body returns `422 validation_error`; unknown id
returns `404 campus_not_found`; duplicate name/code returns `409`.

---

## 14. Deactivate campus

**Endpoint:** `POST /api/v1/campuses/{campus_id}/deactivate`
**Access:** Admin or Super Admin
**Body:** none
**Path param:** paste the temporary campus `id`

Returns the campus with `is_active: false` (`200`) and hides its programs from
the public program listing. Unknown id returns `404 campus_not_found`.

---

## 15. List programs

**Endpoint:** `GET /api/v1/programs`
**Access:** Public
**Body:** none
**Query params (optional):** `campus_id=<campus id>`

Returns active programs at active campuses with campus summary and criteria
(`200`). Copy a program `id` (for example seeded `CS`, Computer Science). An
invalid `campus_id` UUID returns `422 validation_error`.

---

## 16. Get program

**Endpoint:** `GET /api/v1/programs/{program_id}`
**Access:** Public
**Body:** none
**Path param:** paste a program `id`

Returns program detail including `campus` and `criteria` (`200`). Unknown id
returns `404 program_not_found`.

---

## 17. Create program

**Endpoint:** `POST /api/v1/programs`
**Access:** Admin or Super Admin
**Body:**

```json
{
  "campus_id": "<paste active campus id>",
  "name": "Flow Test Program",
  "code": "FLOWP",
  "capacity": 2,
  "application_opens_at": "2026-01-01T00:00:00+00:00",
  "application_closes_at": "2028-01-01T00:00:00+00:00"
}
```

Datetimes must include a timezone offset and `application_closes_at` must be
after `application_opens_at`. Creates an active program (`201`); `code` is
normalized to uppercase. Copy the `id` for criteria and program tests. Invalid
windows or missing timezones return `422 validation_error`; unknown campus
returns `404 campus_not_found`; inactive campus returns `409 campus_inactive`;
duplicate code returns `409 program_code_taken`.

---

## 18. Update program

**Endpoint:** `PATCH /api/v1/programs/{program_id}`
**Access:** Admin or Super Admin
**Path param:** paste the created program `id`
**Body:**

```json
{
  "name": "Flow Test Program Updated",
  "capacity": 3
}
```

Accepts partial fields from the create body. Returns the updated program
(`200`). An empty body returns `422 validation_error`; an invalid window returns
`422 invalid_application_window`; unknown id returns `404 program_not_found`.

---

## 19. Set program criteria

**Endpoint:** `PUT /api/v1/programs/{program_id}/criteria`
**Access:** Admin or Super Admin
**Path param:** paste the created program `id`
**Body:**

```json
{
  "min_average_score": "60.00",
  "min_age": 16,
  "max_age": 30,
  "allowed_combinations": ["PCM", "MPC"],
  "earliest_completion_year": 2018,
  "required_documents": ["national_id", "transcript"]
}
```

Creates or replaces the program's eligibility criteria (`200`). Combinations
are normalized to uppercase and deduplicated; `required_documents` accepts
`national_id`, `transcript`, `certificate`, `photo`. `max_age` may be `null`.
If `max_age` is below `min_age`, or values are out of range, returns `422
validation_error`. Unknown program returns `404 program_not_found`.

---

## 20. Deactivate program

**Endpoint:** `POST /api/v1/programs/{program_id}/deactivate`
**Access:** Admin or Super Admin
**Body:** none
**Path param:** paste the temporary program `id`

Returns the program with `is_active: false` (`200`). It disappears from the
public list, and active applications cannot be created or submitted for it.
Unknown id returns `404 program_not_found`.

---

## 21. Get student profile

**Endpoint:** `GET /api/v1/profile`
**Access:** Student
**Body:** none

Returns the logged-in student's profile (`200`). If the student has not created
a profile yet, returns `404 profile_not_found`. Admins and super admins receive
`403 forbidden`.

---

## 22. Create student profile

**Endpoint:** `POST /api/v1/profile`
**Access:** Student
**Body:**

```json
{
  "date_of_birth": "2005-05-10",
  "gender": "female",
  "national_id": "FLOW-NID-2026-002",
  "district": "Gasabo",
  "address": "Kigali, Nyarutarama",
  "previous_school": "Kigali Secondary School",
  "completion_year": 2022,
  "average_score": 82.5,
  "combination": "PCM"
}
```

Creates the profile (`201`); `combination` is normalized to uppercase. Copy the
returned profile if needed. Creating a second profile returns `409
profile_already_exists`; duplicate national ID returns `409
national_id_already_registered`. While an application is `submitted` or
`under_review`, returns `409 profile_locked`.

---

## 23. Update student profile

**Endpoint:** `PATCH /api/v1/profile`
**Access:** Student
**Body:**

```json
{
  "district": "Kicukiro",
  "average_score": 85.0
}
```

Accepts any partial profile fields and returns the updated profile (`200`). An
empty body returns `422 validation_error`. While an application is `submitted`
or `under_review`, returns `409 profile_locked`; profile edits unlock after a
decision or withdrawal.

---

## 24. Upload document

**Endpoint:** `POST /api/v1/documents`
**Access:** Student
**Body (multipart form-data):**

| Field | Value |
| --- | --- |
| `type` | `national_id`, `transcript`, `certificate` or `photo` |
| `file` | a PDF, JPG or PNG file up to 2 MB |

Accepts PDF, JPG or PNG based on the real file signature, ignoring the client
content type, and stores the file (`201`). Response contains metadata (`id`,
`type`, `file_name`, `content_type`, `size`, timestamps) and never returns the
file bytes. Copy the document `id`. Uploading the same `type` again returns
`409 document_type_already_uploaded`; an unsupported file returns `422
invalid_file_type`; an empty file returns `422 empty_file`; a file over 2 MB
returns `413 file_too_large`. While an application is `submitted` or
`under_review`, returns `409 documents_locked`. Non-students receive `403
forbidden`.

---

## 25. List documents

**Endpoint:** `GET /api/v1/documents`
**Access:** Student
**Body:** none

Returns the current student's document metadata (`200`). File bytes are never
included. Admins and other roles receive `403 forbidden`.

---

## 26. Download document

**Endpoint:** `GET /api/v1/documents/{document_id}/download`
**Access:** Document owner, Admin or Super Admin
**Body:** none
**Path param:** paste a document `id`

Streams the stored file with its detected content type and a
`Content-Disposition` attachment header (`200`). Another student receives `403
forbidden`; unknown id returns `404 document_not_found`.

---

## 27. Delete document

**Endpoint:** `DELETE /api/v1/documents/{document_id}`
**Access:** Student owner only
**Body:** none
**Path param:** paste a document `id` (for example a temporary `photo` or
`certificate` so required documents remain in place)

Returns `204` with no body. Another student receives `403 forbidden`; unknown
id returns `404 document_not_found`; while an application is `submitted` or
`under_review`, returns `409 documents_locked`.

---

## 28. Create application

**Endpoint:** `POST /api/v1/applications`
**Access:** Student
**Body:**

```json
{
  "program_id": "<paste program id>",
  "academic_year": "2026/2027"
}
```

Creates a `draft` application (`201`) with status history. `academic_year`
accepts `YYYY` or `YYYY/YYYY`. Only one active application (`draft`,
`submitted`, `under_review`, `approved`) per student per academic year is
allowed; a duplicate returns `409 active_application_exists` with `details`
containing the existing `application_id`. An inactive program or campus returns
`409 program_inactive`; an invalid academic year returns `422 validation_error`.

---

## 29. List applications

**Endpoint:** `GET /api/v1/applications`
**Access:** Student
**Body:** none

Returns the logged-in student's applications newest first (`200`), including
program details, eligibility snapshot and status history. Admins receive `403
forbidden`.

---

## 30. Get application

**Endpoint:** `GET /api/v1/applications/{application_id}`
**Access:** Student owner
**Body:** none
**Path param:** paste an application `id`

Returns one application with program, eligibility snapshot and `history`
(`200`). Another student receives `403 forbidden`; unknown id returns `404
application_not_found`.

---

## 31. Submit application

**Endpoint:** `POST /api/v1/applications/{application_id}/submit`
**Access:** Student owner
**Body:** none
**Path param:** paste the draft application `id`

Moves `draft -> submitted` (`200`), stores the eligibility snapshot
(`eligible`, `criteria`, `checks`, `evaluated_at`) and appends history. It
requires an open application window, an active program and campus, a complete
profile, configured criteria and every required document uploaded. Failures:
`409 program_inactive`, `409 campus_inactive`, `409
application_window_closed`, `409 program_criteria_missing`, `422
profile_incomplete`, `422 missing_required_documents`, and `409
invalid_status_transition` when not in `draft`. While `submitted` or
`under_review`, profile edits and document uploads/deletes return `409
profile_locked` / `409 documents_locked`.

---

## 32. Withdraw application

**Endpoint:** `POST /api/v1/applications/{application_id}/withdraw`
**Access:** Student owner
**Body:** none
**Path param:** paste an application `id` in `draft`, `submitted` or
`under_review`

Moves the application to `withdrawn` (`200`) and appends history. This unlocks
profile/document edits and frees the student's academic year slot. Approving or
rejecting an application changes its status outside the student's control;
withdrawing an `approved`, `rejected` or `withdrawn` application returns `409
invalid_status_transition`. Another student receives `403 forbidden`.

---

## 33. Download admission letter

**Endpoint:** `GET /api/v1/applications/{application_id}/admission-letter`
**Access:** Student owner, Admin or Super Admin
**Body:** none
**Path param:** paste an application `id`

Returns a PDF admission letter (`200`, `application/pdf`,
`Content-Disposition: attachment; filename="admission-letter-<registration_number>.pdf"`).
Available only when the application status is `approved`; otherwise returns
`409 application_not_approved`. Another student receives `403 forbidden`;
unknown id returns `404 application_not_found`.

---

## 34. List applications for review

**Endpoint:** `GET /api/v1/admin/applications`
**Access:** Admin or Super Admin
**Body:** none
**Query params (optional):** `status=draft|submitted|under_review|approved|rejected|withdrawn`,
`program_id=<program id>`, `campus_id=<campus id>`, `academic_year=2026/2027`,
`eligible=true|false`, `search=Alice`, `page=1`, `page_size=20`

Returns a paginated list (`200`) with `items`, `total`, `page`, `page_size` and
`pages`. Each item includes a `student` summary. `page_size` must be 1–100.
Students receive `403 forbidden`; invalid filters return `422 validation_error`.

---

## 35. Get application detail for review

**Endpoint:** `GET /api/v1/admin/applications/{application_id}`
**Access:** Admin or Super Admin
**Body:** none
**Path param:** paste an application `id`

Returns the application with student summary, full `profile`, document
metadata list, eligibility snapshot and `history` (`200`). Unknown id returns
`404 application_not_found`; students receive `403 forbidden`.

---

## 36. Start review

**Endpoint:** `POST /api/v1/admin/applications/{application_id}/start-review`
**Access:** Admin or Super Admin
**Body:** none
**Path param:** paste a `submitted` application `id`

Moves `submitted -> under_review` (`200`) and records the acting admin in
history. Any other status returns `409 invalid_status_transition`; unknown id
returns `404 application_not_found`.

---

## 37. Approve application

**Endpoint:** `POST /api/v1/admin/applications/{application_id}/approve`
**Access:** Admin or Super Admin
**Body (eligible application):**

```json
{}
```

**Body (ineligible application, override required):**

```json
{
  "override_reason": "Exceptional sports scholarship approved by committee"
}
```

Moves `under_review -> approved` (`200`), records `reviewed_by`, `reviewed_at`
and history, and stores `override_reason` in `decision_reason` when eligibility
failed. Approval locks the program row and counts `approved` applications for
the same program and academic year; if capacity is full, returns `409
program_capacity_full`. Approving an ineligible application without
`override_reason` returns `422 override_reason_required`. Any status other than
`under_review` returns `409 invalid_status_transition`.

---

## 38. Reject application

**Endpoint:** `POST /api/v1/admin/applications/{application_id}/reject`
**Access:** Admin or Super Admin
**Body:**

```json
{
  "reason": "Transcript does not meet program admission requirements"
}
```

Moves `under_review -> rejected` (`200`), records `reviewed_by`, `reviewed_at`,
`decision_reason` and history. A missing or blank `reason` returns `422
validation_error`; any status other than `under_review` returns `409
invalid_status_transition`.

---

## 39. Issue password setup token for a student

**Endpoint:** `POST /api/v1/admin/students/{student_id}/setup-token`
**Access:** Admin or Super Admin
**Body:** none
**Path param:** paste a student user `id` (returned by register or review list)

Returns a new `setup_token` and `setup_token_expires_at` (`201`) for an active
student and invalidates all previous unused tokens. Copy the token and use it
with `POST /api/v1/auth/set-password`. Unknown or non-student id returns `404
student_not_found`; inactive student returns `409 account_inactive`.

---

## 40. Statistics

**Endpoint:** `GET /api/v1/admin/statistics`
**Access:** Admin or Super Admin
**Body:** none

Returns `totals` (`students`, `admins`, `super_admins`, `campuses`, `programs`,
`applications`), `applications_by_status` with all six statuses initialized to
zero, and `by_program` capacity usage per program and academic year (`200`).
Students receive `403 forbidden`.

---

## 41. Create admin

**Endpoint:** `POST /api/v1/admin/admins`
**Access:** Super Admin only
**Body:**

```json
{
  "full_name": "Flow Admissions Admin",
  "email": "flow-admin@example.com",
  "phone": "+250788200001",
  "password": "FlowAdmin123!"
}
```

Creates an active `admin` account (`201`); never returns `password_hash`. Copy
the returned `id`. Duplicate email returns `409 email_already_registered`;
duplicate phone returns `409 phone_already_registered`; weak password returns
`422 validation_error`. Regular admins and students receive `403 forbidden`.

---

## 42. List admins

**Endpoint:** `GET /api/v1/admin/admins`
**Access:** Super Admin only
**Body:** none

Returns all admin accounts (`200`), excluding the super admin. Regular admins
and students receive `403 forbidden`.

---

## 43. Deactivate admin

**Endpoint:** `POST /api/v1/admin/admins/{admin_id}/deactivate`
**Access:** Super Admin only
**Body:** none
**Path param:** paste an admin `id`

Returns the admin with `is_active: false` (`200`) and revokes all that admin's
refresh tokens. After deactivation, the admin's access token immediately
returns `403 account_inactive` and refresh returns `401 invalid_token`. Unknown
or non-admin id returns `404 admin_not_found`; regular admins receive `403
forbidden`.

---

## Flow order in Swagger

1. Root (public)
2. Health check (public)
3. Register a fresh student **without** profile fields (copy `id`, `registration_number`, `setup_token`)
4. Set password with the setup token
5. Login as the fresh student
6. Current user
7. Get profile — expect `404 profile_not_found`
8. Create profile
9. Update profile
10. List campuses (public)
11. Get campus detail (copy seeded `KGL` campus `id`)
12. List programs filtered by `campus_id` (copy seeded `CS` program `id`)
13. Get program detail and note its criteria
14. Upload `national_id` document (PDF/JPG/PNG)
15. Upload `transcript` document
16. Upload a temporary `photo`, list documents, download `national_id`, then delete the temporary `photo`
17. Create application for the `CS` program and current academic year (`2026/2027`)
18. List applications
19. Get application detail
20. Submit application and inspect `eligibility_result`
21. Try updating profile or uploading a document — expect `409` lock
22. Try downloading admission letter before approval — expect `409 application_not_approved`
23. Login as admin (`admin@example.com`)
24. List applications for review with filters/search
25. Get application detail for review
26. Start review
27. Approve the application — expect `200` and status `approved`
28. Login as the fresh student (or switch back to the student token) and download the admission letter
29. Get admin statistics
30. Login as super admin
31. Create admin (copy the new admin `id`)
32. List admins
33. Login as the new admin, then as super admin deactivate the new admin — expect `403` when the deactivated admin calls `/auth/me` and `401` on refresh
34. Login as admin and create a temporary campus, update it, then deactivate it
35. Create a temporary program under an active campus, update it, set criteria, then deactivate it
36. Login as a student and refresh the token, then logout (revoke the refresh token)
37. Login as a student and change password, then login again with the new password
38. Register a second fresh student with a complete profile, set password, login, upload `national_id` and `transcript`, create and submit an application
39. Login as admin, start review and reject that application with a reason — expect `200` and status `rejected`
40. Register a third fresh student, set password, login, create a draft application, then withdraw it — expect `200` and status `withdrawn` and the academic year slot reopened
41. As admin, issue a new setup token for the third student, then call set-password with that token
42. Test failure cases:
    - Reuse a setup token or refresh token — expect `400 invalid_setup_token` / `401 invalid_token`
    - Duplicate email/phone/campus code/program code — expect `409`
    - Partial profile fields on register, empty `PATCH` bodies, invalid dates/windows, invalid age range — expect `422 validation_error`
    - Upload an unsupported file or a file over 2 MB — expect `422 invalid_file_type` / `413 file_too_large`
    - Submit with incomplete profile, missing required documents or a closed window — expect `422` / `409`
    - Approve an ineligible application without `override_reason` — expect `422 override_reason_required`; with a reason — expect `200`
    - Approve beyond program capacity — expect `409 program_capacity_full`
    - Call admin endpoints as a student — expect `403 forbidden`
    - Confirm `GET /api/v1/auth/me` without a token returns `401`
    - Confirm rate limits return `429 rate_limit_exceeded` with `Retry-After`
