# End-to-End Test Results

- Run date: 2026-12-18 06:17 UTC
- Environment: `development`
- Target: local test database `postgresql+psycopg2://francois:***@127.0.0.1:5432/student_registration_test`
- Command: `DATABASE_URL="$TEST_DATABASE_URL" uv run python scripts/e2e_test.py --report TESTING.md`
- Result: **125/125 checks passed**
- OpenAPI coverage: **all 43 operations have both success and failure cases**
- All failure responses are verified to use the `{"error": {"code", "message", "details"}}` envelope.
- The suite resets only a local database whose name contains `test`; it refuses production and remote hosts by default.

| # | Case | Method | Endpoint | Expected | Actual | Result |
|---:|---|---|---|---|---|---|
| 1 | root welcome message | GET | `/` | 200 (validated) | 200 | PASS |
| 2 | root rejects unsupported method | PUT | `/` | 405 method_not_allowed | 405 method_not_allowed | PASS |
| 3 | api health check | GET | `/api/v1/health` | 200 (validated) | 200 | PASS |
| 4 | alias health endpoint | GET | `/health` | 200 (validated) | 200 | PASS |
| 5 | health reports database unavailable | GET | `/api/v1/health` | 503 database_unavailable | 503 database_unavailable | PASS |
| 6 | register student with complete profile | POST | `/api/v1/auth/register` | 201 (validated) | 201 | PASS |
| 7 | register rejects duplicate email | POST | `/api/v1/auth/register` | 409 email_already_registered | 409 email_already_registered | PASS |
| 8 | register rejects partial profile | POST | `/api/v1/auth/register` | 422 validation_error | 422 validation_error | PASS |
| 9 | set password rejects invalid setup token | POST | `/api/v1/auth/set-password` | 400 invalid_setup_token | 400 invalid_setup_token | PASS |
| 10 | set password with valid setup token | POST | `/api/v1/auth/set-password` | 200 | 200 | PASS |
| 11 | set password token is single-use | POST | `/api/v1/auth/set-password` | 400 invalid_setup_token | 400 invalid_setup_token | PASS |
| 12 | login rejects wrong password | POST | `/api/v1/auth/login` | 401 invalid_credentials | 401 invalid_credentials | PASS |
| 13 | login with email | POST | `/api/v1/auth/login` | 200 (validated) | 200 | PASS |
| 14 | login with registration number | POST | `/api/v1/auth/login` | 200 | 200 | PASS |
| 15 | get current user | GET | `/api/v1/auth/me` | 200 (validated) | 200 | PASS |
| 16 | get current user requires authentication | GET | `/api/v1/auth/me` | 401 unauthorized | 401 unauthorized | PASS |
| 17 | refresh token rotates session | POST | `/api/v1/auth/refresh` | 200 (validated) | 200 | PASS |
| 18 | refresh rejects rotated-out token | POST | `/api/v1/auth/refresh` | 401 invalid_token | 401 invalid_token | PASS |
| 19 | logout revokes refresh token | POST | `/api/v1/auth/logout` | 200 | 200 | PASS |
| 20 | logout requires authentication | POST | `/api/v1/auth/logout` | 401 unauthorized | 401 unauthorized | PASS |
| 21 | change password rejects wrong current password | POST | `/api/v1/auth/change-password` | 400 invalid_current_password | 400 invalid_current_password | PASS |
| 22 | change password rejects unchanged password | POST | `/api/v1/auth/change-password` | 400 password_unchanged | 400 password_unchanged | PASS |
| 23 | change password success | POST | `/api/v1/auth/change-password` | 200 | 200 | PASS |
| 24 | refresh token revoked after password change | POST | `/api/v1/auth/refresh` | 401 invalid_token | 401 invalid_token | PASS |
| 25 | login rejects old password after change | POST | `/api/v1/auth/login` | 401 invalid_credentials | 401 invalid_credentials | PASS |
| 26 | super admin creates admin | POST | `/api/v1/admin/admins` | 201 (validated) | 201 | PASS |
| 27 | create admin rejects duplicate email | POST | `/api/v1/admin/admins` | 409 email_already_registered | 409 email_already_registered | PASS |
| 28 | create admin requires super admin | POST | `/api/v1/admin/admins` | 403 forbidden | 403 forbidden | PASS |
| 29 | super admin lists admins | GET | `/api/v1/admin/admins` | 200 (validated) | 200 | PASS |
| 30 | list admins requires super admin | GET | `/api/v1/admin/admins` | 403 forbidden | 403 forbidden | PASS |
| 31 | deactivate admin | POST | `/api/v1/admin/admins/{admin_id}/deactivate` | 200 (validated) | 200 | PASS |
| 32 | deactivate missing admin | POST | `/api/v1/admin/admins/{admin_id}/deactivate` | 404 admin_not_found | 404 admin_not_found | PASS |
| 33 | deactivated admin access rejected | GET | `/api/v1/auth/me` | 403 account_inactive | 403 account_inactive | PASS |
| 34 | deactivated admin refresh revoked | POST | `/api/v1/auth/refresh` | 401 invalid_token | 401 invalid_token | PASS |
| 35 | admin creates campus | POST | `/api/v1/campuses` | 201 (validated) | 201 | PASS |
| 36 | create campus rejects duplicate code | POST | `/api/v1/campuses` | 409 campus_code_taken | 409 campus_code_taken | PASS |
| 37 | create campus requires admin role | POST | `/api/v1/campuses` | 403 forbidden | 403 forbidden | PASS |
| 38 | list campuses | GET | `/api/v1/campuses` | 200 (validated) | 200 | PASS |
| 39 | list campuses rejects unsupported method | PUT | `/api/v1/campuses` | 405 method_not_allowed | 405 method_not_allowed | PASS |
| 40 | get campus detail | GET | `/api/v1/campuses/{campus_id}` | 200 (validated) | 200 | PASS |
| 41 | get missing campus | GET | `/api/v1/campuses/{campus_id}` | 404 campus_not_found | 404 campus_not_found | PASS |
| 42 | update campus | PATCH | `/api/v1/campuses/{campus_id}` | 200 (validated) | 200 | PASS |
| 43 | update missing campus | PATCH | `/api/v1/campuses/{campus_id}` | 404 campus_not_found | 404 campus_not_found | PASS |
| 44 | deactivate campus | POST | `/api/v1/campuses/{campus_id}/deactivate` | 200 (validated) | 200 | PASS |
| 45 | deactivate missing campus | POST | `/api/v1/campuses/{campus_id}/deactivate` | 404 campus_not_found | 404 campus_not_found | PASS |
| 46 | public campus list hides inactive campus | GET | `/api/v1/campuses` | 200 (validated) | 200 | PASS |
| 47 | admin creates program | POST | `/api/v1/programs` | 201 (validated) | 201 | PASS |
| 48 | create program rejects duplicate code | POST | `/api/v1/programs` | 409 program_code_taken | 409 program_code_taken | PASS |
| 49 | create program rejects invalid window | POST | `/api/v1/programs` | 422 validation_error | 422 validation_error | PASS |
| 50 | set program criteria | PUT | `/api/v1/programs/{program_id}/criteria` | 200 (validated) | 200 | PASS |
| 51 | set criteria rejects invalid age range | PUT | `/api/v1/programs/{program_id}/criteria` | 422 validation_error | 422 validation_error | PASS |
| 52 | list programs | GET | `/api/v1/programs` | 200 (validated) | 200 | PASS |
| 53 | list programs filters by campus | GET | `/api/v1/programs` | 200 (validated) | 200 | PASS |
| 54 | list programs rejects invalid campus filter | GET | `/api/v1/programs` | 422 validation_error | 422 validation_error | PASS |
| 55 | get program detail | GET | `/api/v1/programs/{program_id}` | 200 (validated) | 200 | PASS |
| 56 | get missing program | GET | `/api/v1/programs/{program_id}` | 404 program_not_found | 404 program_not_found | PASS |
| 57 | update program | PATCH | `/api/v1/programs/{program_id}` | 200 (validated) | 200 | PASS |
| 58 | update missing program | PATCH | `/api/v1/programs/{program_id}` | 404 program_not_found | 404 program_not_found | PASS |
| 59 | deactivate program | POST | `/api/v1/programs/{program_id}/deactivate` | 200 (validated) | 200 | PASS |
| 60 | deactivate missing program | POST | `/api/v1/programs/{program_id}/deactivate` | 404 program_not_found | 404 program_not_found | PASS |
| 61 | get own student profile | GET | `/api/v1/profile` | 200 (validated) | 200 | PASS |
| 62 | get profile missing for new student | GET | `/api/v1/profile` | 404 profile_not_found | 404 profile_not_found | PASS |
| 63 | create student profile | POST | `/api/v1/profile` | 201 (validated) | 201 | PASS |
| 64 | create profile rejects duplicate | POST | `/api/v1/profile` | 409 profile_already_exists | 409 profile_already_exists | PASS |
| 65 | update student profile | PATCH | `/api/v1/profile` | 200 (validated) | 200 | PASS |
| 66 | update profile rejects empty body | PATCH | `/api/v1/profile` | 422 validation_error | 422 validation_error | PASS |
| 67 | upload national ID document | POST | `/api/v1/documents` | 201 (validated) | 201 | PASS |
| 68 | upload document rejects invalid file signature | POST | `/api/v1/documents` | 422 invalid_file_type | 422 invalid_file_type | PASS |
| 69 | upload document rejects duplicate type | POST | `/api/v1/documents` | 409 document_type_already_uploaded | 409 document_type_already_uploaded | PASS |
| 70 | upload document rejects file over 2 MB | POST | `/api/v1/documents` | 413 file_too_large | 413 file_too_large | PASS |
| 71 | list own documents | GET | `/api/v1/documents` | 200 (validated) | 200 | PASS |
| 72 | list documents requires student role | GET | `/api/v1/documents` | 403 forbidden | 403 forbidden | PASS |
| 73 | download own document | GET | `/api/v1/documents/{document_id}/download` | 200 (validated) | 200 | PASS |
| 74 | admin downloads student document | GET | `/api/v1/documents/74a63784-834c-4935-911b-7fb5719e3ed5/download` | 200 (validated) | 200 | PASS |
| 75 | download another student's document forbidden | GET | `/api/v1/documents/{document_id}/download` | 403 forbidden | 403 forbidden | PASS |
| 76 | delete own document | DELETE | `/api/v1/documents/{document_id}` | 204 | 204 | PASS |
| 77 | delete another student's document forbidden | DELETE | `/api/v1/documents/{document_id}` | 403 forbidden | 403 forbidden | PASS |
| 78 | create application draft | POST | `/api/v1/applications` | 201 (validated) | 201 | PASS |
| 79 | create duplicate active application rejected | POST | `/api/v1/applications` | 409 active_application_exists | 409 active_application_exists | PASS |
| 80 | create application rejects inactive program | POST | `/api/v1/applications` | 409 program_inactive | 409 program_inactive | PASS |
| 81 | create application rejects invalid academic year | POST | `/api/v1/applications` | 422 validation_error | 422 validation_error | PASS |
| 82 | list own applications | GET | `/api/v1/applications` | 200 (validated) | 200 | PASS |
| 83 | list applications requires student role | GET | `/api/v1/applications` | 403 forbidden | 403 forbidden | PASS |
| 84 | get own application detail | GET | `/api/v1/applications/{application_id}` | 200 (validated) | 200 | PASS |
| 85 | get another student's application forbidden | GET | `/api/v1/applications/{application_id}` | 403 forbidden | 403 forbidden | PASS |
| 86 | submit application evaluates eligibility | POST | `/api/v1/applications/{application_id}/submit` | 200 (validated) | 200 | PASS |
| 87 | submit already submitted application rejected | POST | `/api/v1/applications/{application_id}/submit` | 409 invalid_status_transition | 409 invalid_status_transition | PASS |
| 88 | profile locked while application pending | PATCH | `/api/v1/profile` | 409 profile_locked | 409 profile_locked | PASS |
| 89 | document upload locked while application pending | POST | `/api/v1/documents` | 409 documents_locked | 409 documents_locked | PASS |
| 90 | document delete locked while application pending | DELETE | `/api/v1/documents/74a63784-834c-4935-911b-7fb5719e3ed5` | 409 documents_locked | 409 documents_locked | PASS |
| 91 | admin starts review | POST | `/api/v1/admin/applications/{application_id}/start-review` | 200 (validated) | 200 | PASS |
| 92 | start review rejects invalid status transition | POST | `/api/v1/admin/applications/{application_id}/start-review` | 409 invalid_status_transition | 409 invalid_status_transition | PASS |
| 93 | admin approves eligible application | POST | `/api/v1/admin/applications/{application_id}/approve` | 200 (validated) | 200 | PASS |
| 94 | download admission letter as student owner | GET | `/api/v1/applications/{application_id}/admission-letter` | 200 (validated) | 200 | PASS |
| 95 | admin downloads admission letter | GET | `/api/v1/applications/2cd48bee-d5c9-4c18-8aee-627a91c763c7/admission-letter` | 200 (validated) | 200 | PASS |
| 96 | admission letter forbidden for another student | GET | `/api/v1/applications/{application_id}/admission-letter` | 403 forbidden | 403 forbidden | PASS |
| 97 | profile unlocks after decision | PATCH | `/api/v1/profile` | 200 (validated) | 200 | PASS |
| 98 | approve ineligible application requires override reason | POST | `/api/v1/admin/applications/{application_id}/approve` | 422 override_reason_required | 422 override_reason_required | PASS |
| 99 | approve ineligible application with override reason | POST | `/api/v1/admin/applications/2c1f0e93-6914-4e24-8f9a-000a1d16c633/approve` | 200 (validated) | 200 | PASS |
| 100 | approve rejects when program capacity is full | POST | `/api/v1/admin/applications/{application_id}/approve` | 409 program_capacity_full | 409 program_capacity_full | PASS |
| 101 | reject requires a decision reason | POST | `/api/v1/admin/applications/{application_id}/reject` | 422 validation_error | 422 validation_error | PASS |
| 102 | admin rejects application with reason | POST | `/api/v1/admin/applications/{application_id}/reject` | 200 (validated) | 200 | PASS |
| 103 | reject rejects invalid status transition | POST | `/api/v1/admin/applications/2cd48bee-d5c9-4c18-8aee-627a91c763c7/reject` | 409 invalid_status_transition | 409 invalid_status_transition | PASS |
| 104 | admission letter unavailable for rejected application | GET | `/api/v1/applications/{application_id}/admission-letter` | 409 application_not_approved | 409 application_not_approved | PASS |
| 105 | student withdraws submitted application | POST | `/api/v1/applications/{application_id}/withdraw` | 200 (validated) | 200 | PASS |
| 106 | withdraw rejects already withdrawn application | POST | `/api/v1/applications/{application_id}/withdraw` | 409 invalid_status_transition | 409 invalid_status_transition | PASS |
| 107 | withdrawal reopens application slot | POST | `/api/v1/applications` | 201 (validated) | 201 | PASS |
| 108 | profile unlocks after withdrawal | PATCH | `/api/v1/profile` | 200 (validated) | 200 | PASS |
| 109 | submit requires complete profile | POST | `/api/v1/applications/62f8ded4-3377-4d2a-9324-e57dc802c328/submit` | 422 profile_incomplete | 422 profile_incomplete | PASS |
| 110 | submit requires required documents | POST | `/api/v1/applications/62f8ded4-3377-4d2a-9324-e57dc802c328/submit` | 422 missing_required_documents | 422 missing_required_documents | PASS |
| 111 | admin issues password setup token | POST | `/api/v1/admin/students/{student_id}/setup-token` | 201 (validated) | 201 | PASS |
| 112 | admin setup token rejects missing student | POST | `/api/v1/admin/students/{student_id}/setup-token` | 404 student_not_found | 404 student_not_found | PASS |
| 113 | submit rejects application outside window | POST | `/api/v1/applications/4060da12-0a96-4d3b-ac18-b88ce43b5bdf/submit` | 409 application_window_closed | 409 application_window_closed | PASS |
| 114 | concurrent last-seat approval allows only one | POST | `/api/v1/admin/applications/{application_id}/approve` | 200 + 409 program_capacity_full; one approved, one under_review | [200, 409], codes=['program_capacity_full'], statuses=['approved', 'under_review'] | PASS |
| 115 | admin lists applications | GET | `/api/v1/admin/applications` | 200 (validated) | 200 | PASS |
| 116 | admin filters applications | GET | `/api/v1/admin/applications` | 200 (validated) | 200 | PASS |
| 117 | admin application list forbids students | GET | `/api/v1/admin/applications` | 403 forbidden | 403 forbidden | PASS |
| 118 | admin gets application detail | GET | `/api/v1/admin/applications/{application_id}` | 200 (validated) | 200 | PASS |
| 119 | admin application detail not found | GET | `/api/v1/admin/applications/{application_id}` | 404 application_not_found | 404 application_not_found | PASS |
| 120 | admin statistics summary | GET | `/api/v1/admin/statistics` | 200 (validated) | 200 | PASS |
| 121 | statistics require admin role | GET | `/api/v1/admin/statistics` | 403 forbidden | 403 forbidden | PASS |
| 122 | login rate limited after five failed attempts | POST | `/api/v1/auth/login` | 429 rate_limit_exceeded (validated) | 429 rate_limit_exceeded | PASS |
| 123 | registration rate limited after five attempts | POST | `/api/v1/auth/register` | 429 rate_limit_exceeded | 429 rate_limit_exceeded | PASS |
| 124 | password setup rate limited after five attempts | POST | `/api/v1/auth/set-password` | 429 rate_limit_exceeded | 429 rate_limit_exceeded | PASS |
| 125 | OpenAPI coverage: every operation has success and failure cases | ALL | `/openapi.json` | 43 operations x 2 outcomes | 43 success / 43 failure | PASS |
