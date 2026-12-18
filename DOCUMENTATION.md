# Documentation

## 1. Overview

The Student Registration and Campus Admission API is a FastAPI and PostgreSQL backend that manages student registration and campus admission for a higher-education institution. Students create an account, set a password, complete an academic profile, upload admission documents, and apply to academic programs. Administrators manage campuses, programs and eligibility criteria, review applications, approve or reject them, and download admission letters.

The stack is Python, FastAPI, PostgreSQL, SQLAlchemy 2.0, Pydantic v2, Alembic, JWT access and refresh tokens, and Argon2 password hashing.

| Role | What they do |
| --- | --- |
| Visitor | Browse campuses and programs, register a student account, and set a password with a setup token |
| Student | Manage own profile and documents, create and submit applications, withdraw applications, and download own documents and approved admission letters |
| Admin | Manage campuses, programs and criteria, review applications, approve or reject, issue setup tokens, and view statistics |
| Super admin | Everything an admin can do, plus create, list and deactivate admin accounts |

---

## 2. Problem

Student admissions are often handled with paper forms, spreadsheets, email attachments and manual eligibility checks. This causes:

- Duplicate applications from the same student for one academic year
- Lost or incomplete documents with no clear record of what was submitted
- Manual eligibility checks that are inconsistent and hard to audit
- Programs filling over capacity without warning
- No clear application status for students or administrators
- Weak separation between student, admin and super-admin permissions

**Solution:** one secure API that stores users, student profiles, documents, campuses, programs, eligibility criteria and applications, enforces eligibility and capacity rules automatically, and records every application status change.

---

## 3. Requirements

### Functional

| ID | Requirement | Who |
| --- | --- | --- |
| FR-1 | Register as a student, set a password with a setup token, sign in, refresh tokens and manage the account | Visitor, all roles |
| FR-2 | Create, view and update a student academic profile | Student |
| FR-3 | Upload, list, download and delete admission documents with file type and size validation | Student, admin |
| FR-4 | Create, update and deactivate campuses, programs and program eligibility criteria | Admin, super admin |
| FR-5 | Create, list, view, submit and withdraw applications, and download approved admission letters | Student, admin |
| FR-6 | List and filter applications, start review, approve or reject with reasons, issue setup tokens and view statistics | Admin, super admin |
| FR-7 | Create, list and deactivate admin accounts | Super admin |

### Non-functional

| ID | Category | Requirement |
| --- | --- | --- |
| NFR-1 | Security | Argon2 password hashes, expiring JWT tokens, hashed refresh and setup tokens, role and ownership checks on every protected action, and no secrets or password hashes returned |
| NFR-2 | Integrity | Database constraints prevent invalid data, negative capacity, invalid document sizes, duplicate documents and invalid application status changes |
| NFR-3 | Concurrency | Row locking and partial unique indexes prevent capacity overruns and duplicate active applications for the same student and academic year |
| NFR-4 | Performance | Foreign keys and common filter columns are indexed, and admin application lists are paginated |
| NFR-5 | Reliability | Consistent error envelope, rate limiting on sensitive endpoints, health check against PostgreSQL, and transactional writes |

---

## 4. Data Model

### ERD

```mermaid
erDiagram
    USERS {
        uuid id PK
        varchar registration_number UK
        varchar full_name
        varchar email UK
        varchar phone UK
        varchar password_hash
        varchar role
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    STUDENT_PROFILES {
        uuid id PK
        uuid user_id FK
        date date_of_birth
        varchar gender
        varchar national_id UK
        varchar district
        varchar address
        varchar previous_school
        integer completion_year
        numeric average_score
        varchar combination
        timestamptz created_at
        timestamptz updated_at
    }

    PASSWORD_SETUP_TOKENS {
        uuid id PK
        uuid user_id FK
        varchar token_hash UK
        timestamptz expires_at
        timestamptz used_at
        timestamptz created_at
        timestamptz updated_at
    }

    REFRESH_TOKENS {
        uuid id PK
        uuid user_id FK
        varchar token_hash UK
        timestamptz expires_at
        timestamptz revoked_at
        timestamptz created_at
        timestamptz updated_at
    }

    CAMPUSES {
        uuid id PK
        varchar name UK
        varchar code UK
        varchar district
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    PROGRAMS {
        uuid id PK
        uuid campus_id FK
        varchar name
        varchar code UK
        integer capacity
        timestamptz application_opens_at
        timestamptz application_closes_at
        boolean is_active
        timestamptz created_at
        timestamptz updated_at
    }

    PROGRAM_CRITERIA {
        uuid id PK
        uuid program_id FK
        numeric min_average_score
        integer min_age
        integer max_age
        varchar_array allowed_combinations
        integer earliest_completion_year
        varchar_array required_documents
        timestamptz created_at
        timestamptz updated_at
    }

    DOCUMENTS {
        uuid id PK
        uuid student_id FK
        varchar type
        varchar file_name
        varchar content_type
        integer size
        bytea data
        timestamptz created_at
        timestamptz updated_at
    }

    APPLICATIONS {
        uuid id PK
        uuid student_id FK
        uuid program_id FK
        varchar academic_year
        varchar status
        jsonb eligibility_result
        uuid reviewed_by FK
        timestamptz reviewed_at
        text decision_reason
        timestamptz created_at
        timestamptz updated_at
    }

    APPLICATION_HISTORY {
        uuid id PK
        uuid application_id FK
        varchar from_status
        varchar to_status
        uuid changed_by FK
        text note
        timestamptz created_at
        timestamptz updated_at
    }

    USERS ||--o| STUDENT_PROFILES : has
    USERS ||--o{ PASSWORD_SETUP_TOKENS : owns
    USERS ||--o{ REFRESH_TOKENS : owns
    USERS ||--o{ DOCUMENTS : uploads
    USERS ||--o{ APPLICATIONS : submits
    USERS |o--o{ APPLICATIONS : reviews
    USERS ||--o{ APPLICATION_HISTORY : performs
    CAMPUSES ||--o{ PROGRAMS : hosts
    PROGRAMS ||--o| PROGRAM_CRITERIA : defines
    PROGRAMS ||--o{ APPLICATIONS : receives
    APPLICATIONS ||--o{ APPLICATION_HISTORY : records
```

### Relationships

| Parent | Child | Cardinality | Meaning |
| --- | --- | --- | --- |
| users | student_profiles | 1 : 0..1 | A student has at most one academic profile |
| users | password_setup_tokens | 1 : 0..* | A user can have password setup tokens over time |
| users | refresh_tokens | 1 : 0..* | A user can have many refresh tokens over time |
| users | documents | 1 : 0..* | A student uploads documents |
| users | applications | 1 : 0..* | A student submits many applications over time |
| users | applications | 0..1 : 0..* | An admin may review many applications (`reviewed_by`) |
| users | application_history | 1 : 0..* | A user performs many application status changes |
| campuses | programs | 1 : 0..* | A campus hosts many programs |
| programs | program_criteria | 1 : 0..1 | A program has at most one criteria record |
| programs | applications | 1 : 0..* | A program receives many applications over time |
| applications | application_history | 1 : 0..* | An application records every status transition |

Applications link students to programs and store the eligibility snapshot, review decision and history.

### Application flow

```mermaid
flowchart TD
    A[Create draft application] --> B[Submit application]
    A -- Student withdraws --> W[Withdrawn]
    B --> C{Active program and campus, window open, profile complete, criteria and required documents present?}
    C -- No --> D[Return 4xx error, stays draft]
    C -- Yes --> E[Evaluate eligibility and store snapshot]
    E --> F[Submitted]
    F -- Admin starts review --> G[Under review]
    F -- Student withdraws --> W
    G -- Student withdraws --> W
    G -- Approve with capacity available --> H[Approved]
    G -- Approve ineligible without override reason --> X[422 override_reason_required]
    G -- Reject with reason --> R[Rejected]
    H --> L[Admission letter PDF available]
```

### Data dictionary

Every table uses a UUID `id` as its primary key, and all application tables have `created_at` and `updated_at` timestamps with time zone.

#### users

Every account that can sign in, including students, admins and super admins.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| registration_number | VARCHAR(20) | Nullable; unique; student registration number in `REG-YYYY-NNNNNN` format; null for admins |
| full_name | VARCHAR(200) | Required |
| email | VARCHAR(255) | Required, unique, stored in lowercase |
| phone | VARCHAR(30) | Required, unique |
| password_hash | VARCHAR(255) | Nullable until password setup; Argon2 hash; never returned by any endpoint |
| role | VARCHAR(20) | Required, default `student`; `student`, `admin` or `super_admin` |
| is_active | BOOLEAN | Required, default true; inactive accounts are refused |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

#### student_profiles

Academic and personal details used for admission eligibility.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| user_id | UUID | Required, unique, FK to users, delete cascades |
| date_of_birth | DATE | Required, not in the future |
| gender | VARCHAR(30) | Required |
| national_id | VARCHAR(50) | Required, unique |
| district | VARCHAR(100) | Required |
| address | VARCHAR(500) | Required |
| previous_school | VARCHAR(200) | Required |
| completion_year | INTEGER | Required, 1950 to 2100 |
| average_score | NUMERIC(5,2) | Required, 0 to 100 |
| combination | VARCHAR(100) | Required, stored in uppercase |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

#### password_setup_tokens

Single-use tokens for setting a student's password.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| user_id | UUID | Required, FK to users, delete cascades, indexed |
| token_hash | VARCHAR(64) | Required, unique, SHA-256 hash of the raw token |
| expires_at | TIMESTAMPTZ | Required, default 24 hours after issue |
| used_at | TIMESTAMPTZ | Nullable; set when used or replaced by a newer token |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

#### refresh_tokens

Rotating refresh tokens for maintaining sessions.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| user_id | UUID | Required, FK to users, delete cascades, indexed |
| token_hash | VARCHAR(64) | Required, unique, SHA-256 hash of the refresh token |
| expires_at | TIMESTAMPTZ | Required, default 30 days after issue |
| revoked_at | TIMESTAMPTZ | Nullable; set on rotation, logout, password change, password setup or deactivation |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

#### campuses

Physical campuses that host academic programs.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| name | VARCHAR(200) | Required, unique |
| code | VARCHAR(50) | Required, unique, stored in uppercase |
| district | VARCHAR(100) | Required |
| is_active | BOOLEAN | Required, default true; deactivated campuses are hidden publicly |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

#### programs

Academic programs offered at a campus, with capacity and application window.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| campus_id | UUID | Required, FK to campuses, delete restricted, indexed |
| name | VARCHAR(200) | Required |
| code | VARCHAR(50) | Required, unique, stored in uppercase |
| capacity | INTEGER | Required, must be greater than 0 |
| application_opens_at | TIMESTAMPTZ | Required, timezone-aware |
| application_closes_at | TIMESTAMPTZ | Required, timezone-aware, must be after `application_opens_at` |
| is_active | BOOLEAN | Required, default true; deactivated programs are hidden publicly |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

#### program_criteria

Eligibility rules for a program.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| program_id | UUID | Required, unique, FK to programs, delete cascades |
| min_average_score | NUMERIC(5,2) | Required, 0 to 100 |
| min_age | INTEGER | Required, at least 0 |
| max_age | INTEGER | Nullable; when set, at least `min_age` |
| allowed_combinations | VARCHAR(100)[] | Required, default empty list, uppercase |
| earliest_completion_year | INTEGER | Required |
| required_documents | VARCHAR(30)[] | Required, default empty list; values from document types |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

#### documents

Uploaded admission documents stored as binary data.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| student_id | UUID | Required, FK to users, delete cascades, indexed |
| type | VARCHAR(20) | Required; `national_id`, `transcript`, `certificate` or `photo`; unique with student_id |
| file_name | VARCHAR(255) | Required, sanitized filename |
| content_type | VARCHAR(100) | Required, detected from file signature: PDF, JPEG or PNG |
| size | INTEGER | Required, greater than 0 and at most 2,097,152 bytes |
| data | BYTEA | Required, raw file bytes |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

#### applications

Admission applications submitted by students, including eligibility and review data.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| student_id | UUID | Required, FK to users, delete cascades, indexed |
| program_id | UUID | Required, FK to programs, delete restricted, indexed |
| academic_year | VARCHAR(20) | Required, indexed; for example `2026/2027` |
| status | VARCHAR(20) | Required, default `draft`, indexed; `draft`, `submitted`, `under_review`, `approved`, `rejected` or `withdrawn` |
| eligibility_result | JSONB | Nullable; eligibility snapshot stored at submission |
| reviewed_by | UUID | Nullable, FK to users, delete sets null |
| reviewed_at | TIMESTAMPTZ | Nullable; set when approved or rejected |
| decision_reason | TEXT | Nullable; rejection reason or eligibility override reason |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

A partial unique index on `(student_id, academic_year)` enforces one active application per student and academic year where status is `draft`, `submitted`, `under_review` or `approved`.

#### application_history

Audit trail of every application status transition.

| Column | Type | Rules |
| --- | --- | --- |
| id | UUID | Primary key |
| application_id | UUID | Required, FK to applications, delete cascades, indexed |
| from_status | VARCHAR(20) | Nullable; null for initial creation |
| to_status | VARCHAR(20) | Required |
| changed_by | UUID | Required, FK to users, delete restricted |
| note | TEXT | Nullable; transition note |
| created_at | TIMESTAMPTZ | Required, default now |
| updated_at | TIMESTAMPTZ | Required, default now, updated on change |

### Key rules

- Public registration always creates a `student` account. Email, phone and national ID must be unique.
- Passwords must be 8 to 128 characters with at least one letter and one number.
- Setup tokens are single-use, stored hashed, expire after 24 hours, and are invalidated when a new token is issued.
- Access tokens last 60 minutes by default; refresh tokens last 30 days by default and rotate on every refresh.
- Refresh tokens are revoked on logout, password change, password setup and admin deactivation.
- A student can have only one active application per academic year; `rejected` and `withdrawn` applications release the slot.
- Allowed application transitions are `draft` to `submitted`, `submitted` to `under_review`, `under_review` to `approved` or `rejected`, and `draft`, `submitted` or `under_review` to `withdrawn`.
- Submission requires active campus and program, an open application window, a complete profile, configured criteria and all required documents.
- Eligibility is evaluated at submission and stored as a snapshot. Approving an ineligible application requires an override reason; rejecting requires a reason.
- Program capacity is checked at approval time per program and academic year using row locking.
- Profile updates and document uploads or deletes are locked while the student has an application in `submitted` or `under_review`.
- Documents are accepted only as PDF, JPEG or PNG verified by file signature, maximum 2 MB each, and only one document per student and type.
- Deactivating an admin revokes their refresh tokens and blocks their existing access token.
- Rate limits apply to registration (5 per hour per IP), password setup (5 per 15 minutes per IP and registration number) and failed logins (5 per 5 minutes per IP and identifier).
