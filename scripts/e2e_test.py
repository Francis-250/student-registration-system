#!/usr/bin/env python
"""End-to-end API tests against a disposable local PostgreSQL test database.

Covers every operation in ``/openapi.json`` with both a success and a failure
case, including the concurrent last-seat approval race. The script refuses to
run against production or remote databases unless explicitly overridden.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.session import SessionLocal, engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User, UserRole  # noqa: E402
from app.services.passwords import hash_password  # noqa: E402

SUPER_EMAIL = "e2e-super@example.com"
SUPER_PASSWORD = "E2eSuperPass123"
SUPER_PHONE = "+250799999901"
ADMIN_PASSWORD = "E2eAdminPass123"
STUDENT_PASSWORD = "E2eStudentPass123"
STUDENT_NEW_PASSWORD = "E2eStudentPass456"
PDF_BYTES = b"%PDF-1.4\n% e2e test document\n%%EOF\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 32
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
REGISTRATION_PATTERN = re.compile(r"^REG-\d{4}-\d{6}$")
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


@dataclass
class CheckResult:
    case: str
    method: str
    endpoint: str
    expected: str
    actual: str
    passed: bool


class Runner:
    """Small HTTP assertion harness that tracks OpenAPI coverage."""

    def __init__(self) -> None:
        self.client = TestClient(app, raise_server_exceptions=False)
        self.results: list[CheckResult] = []
        self.successes: set[tuple[str, str]] = set()
        self.failures: set[tuple[str, str]] = set()
        self._ip_counter = 0

    def new_ip(self) -> str:
        self._ip_counter += 1
        value = self._ip_counter
        return f"10.{(value >> 16) & 255}.{(value >> 8) & 255}.{value & 255}"

    def request(self, method: str, path: str, *, ip: str | None = None, **kwargs: Any):
        headers = dict(kwargs.pop("headers", None) or {})
        headers.setdefault("X-Forwarded-For", ip or self.new_ip())
        return self.client.request(method, path, headers=headers, **kwargs)

    def mark(
        self,
        case: str,
        method: str,
        endpoint: str,
        expected: str,
        actual: str,
        passed: bool,
        *,
        op: tuple[str, str] | None = None,
        outcome: str | None = None,
    ) -> None:
        if op is not None and outcome is not None:
            if outcome == "success":
                self.successes.add(op)
            elif outcome == "failure":
                self.failures.add(op)
            else:
                raise ValueError(f"Unknown coverage outcome: {outcome}")
        self.results.append(CheckResult(case, method, endpoint, expected, actual, passed))
        if not passed:
            print(
                f"FAIL: {case}: method={method} endpoint={endpoint} "
                f"expected={expected} actual={actual}",
                file=sys.stderr,
            )

    @staticmethod
    def _error_info(response) -> tuple[bool, str]:
        content_type = response.headers.get("content-type", "")
        if not content_type.startswith("application/json"):
            return False, ""
        try:
            body = response.json()
        except ValueError:
            return False, ""
        error = body.get("error") if isinstance(body, dict) else None
        if not isinstance(error, dict):
            return False, ""
        valid = {"code", "message", "details"} <= set(error)
        return valid, str(error.get("code", ""))

    def check(
        self,
        case: str,
        method: str,
        path: str,
        *,
        expect: int | tuple[int, ...] | list[int] | set[int],
        op: tuple[str, str] | None = None,
        outcome: str | None = None,
        error_code: str | None = None,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        data: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        ip: str | None = None,
        validator=None,
    ):
        response = self.request(
            method,
            path,
            ip=ip,
            headers=headers,
            json=json_body,
            data=data,
            files=files,
            params=params,
        )
        expected_statuses = expect if isinstance(expect, (tuple, list, set)) else (expect,)
        passed = response.status_code in expected_statuses
        actual = str(response.status_code)
        if response.status_code >= 400:
            envelope_valid, code = self._error_info(response)
            if code:
                actual += f" {code}"
            passed = passed and envelope_valid
            if error_code is not None:
                passed = passed and code == error_code
        elif error_code is not None:
            passed = False
        if validator is not None:
            try:
                passed = passed and bool(validator(response))
            except Exception as exc:  # noqa: BLE001
                print(f"Validator error for '{case}': {exc}", file=sys.stderr)
                passed = False

        expected_text = ", ".join(str(status) for status in expected_statuses)
        if error_code:
            expected_text += f" {error_code}"
        if validator is not None:
            expected_text += " (validated)"
        endpoint = op[1] if op else path
        self.mark(
            case,
            method,
            endpoint,
            expected_text,
            actual,
            passed,
            op=op,
            outcome=outcome,
        )
        if not passed:
            preview = response.text[:600] if response.text else "<empty>"
            print(f"  response body: {preview}", file=sys.stderr)
        return response


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def require_status(response, expected: int, label: str) -> dict[str, Any]:
    if response.status_code != expected:
        raise RuntimeError(
            f"{label} failed: expected {expected}, got {response.status_code}: "
            f"{response.text[:400]}"
        )
    if expected == 204 or not response.content:
        return {}
    return response.json()


@dataclass
class Identity:
    email: str
    phone: str
    national_id: str


class IdentityFactory:
    def __init__(self) -> None:
        self.counter = 0

    def make(self, label: str) -> Identity:
        self.counter += 1
        return Identity(
            email=f"e2e-{label}-{self.counter}@example.com",
            phone=f"+25078{self.counter:07d}",
            national_id=f"E2E-NID-{label.upper()}-{self.counter}",
        )


def profile_payload(
    identity: Identity,
    *,
    average_score: float = 80.0,
    combination: str = "PCM",
    date_of_birth: str = "2005-03-15",
    completion_year: int = 2022,
) -> dict[str, Any]:
    return {
        "date_of_birth": date_of_birth,
        "gender": "female",
        "national_id": identity.national_id,
        "district": "Gasabo",
        "address": "E2E Test Address",
        "previous_school": "E2E Secondary School",
        "completion_year": completion_year,
        "average_score": average_score,
        "combination": combination,
    }


def login_raw(runner: Runner, identifier: str, password: str) -> dict[str, Any]:
    response = runner.request(
        "POST",
        "/api/v1/auth/login",
        json={"identifier": identifier, "password": password},
    )
    return require_status(response, 200, f"login {identifier}")


def activate_student(
    runner: Runner,
    identity: Identity,
    full_name: str,
    *,
    profile: dict[str, Any] | None,
    password: str = STUDENT_PASSWORD,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "full_name": full_name,
        "email": identity.email,
        "phone": identity.phone,
    }
    if profile is not None:
        payload.update(profile)
    registered = require_status(
        runner.request("POST", "/api/v1/auth/register", json=payload),
        201,
        f"register {identity.email}",
    )
    require_status(
        runner.request(
            "POST",
            "/api/v1/auth/set-password",
            json={
                "registration_number": registered["registration_number"],
                "setup_token": registered["setup_token"],
                "password": password,
            },
        ),
        200,
        f"set password {identity.email}",
    )
    tokens = login_raw(runner, identity.email, password)
    return {
        "id": registered["id"],
        "registration_number": registered["registration_number"],
        "email": identity.email,
        "phone": identity.phone,
        "password": password,
        "token": tokens["access_token"],
        "refresh": tokens["refresh_token"],
        "identity": identity,
    }


def upload_document_raw(
    runner: Runner,
    student: dict[str, Any],
    document_type: str,
    data: bytes,
    filename: str,
) -> dict[str, Any]:
    response = runner.request(
        "POST",
        "/api/v1/documents",
        headers=auth(student["token"]),
        data={"type": document_type},
        files={"file": (filename, data, "application/octet-stream")},
    )
    return require_status(response, 201, f"upload {document_type} for {student['email']}")


def create_application_raw(
    runner: Runner,
    student: dict[str, Any],
    program_id: str,
    academic_year: str,
) -> str:
    response = runner.request(
        "POST",
        "/api/v1/applications",
        headers=auth(student["token"]),
        json={"program_id": program_id, "academic_year": academic_year},
    )
    data = require_status(response, 201, f"create app for {student['email']}")
    return data["id"]


def submit_application_raw(
    runner: Runner, student: dict[str, Any], application_id: str
) -> dict[str, Any]:
    response = runner.request(
        "POST",
        f"/api/v1/applications/{application_id}/submit",
        headers=auth(student["token"]),
    )
    return require_status(response, 200, f"submit app {application_id} for {student['email']}")


def start_review_raw(runner: Runner, admin_token: str, application_id: str) -> dict[str, Any]:
    response = runner.request(
        "POST",
        f"/api/v1/admin/applications/{application_id}/start-review",
        headers=auth(admin_token),
    )
    return require_status(response, 200, f"start review {application_id}")


def create_campus_raw(
    runner: Runner,
    admin_token: str,
    name: str,
    code: str,
    district: str,
) -> str:
    response = runner.request(
        "POST",
        "/api/v1/campuses",
        headers=auth(admin_token),
        json={"name": name, "code": code, "district": district},
    )
    return require_status(response, 201, f"create campus {code}")["id"]


def create_program_raw(
    runner: Runner,
    admin_token: str,
    *,
    campus_id: str,
    name: str,
    code: str,
    capacity: int,
    opens_at: datetime,
    closes_at: datetime,
    criteria: dict[str, Any] | None = None,
) -> str:
    response = runner.request(
        "POST",
        "/api/v1/programs",
        headers=auth(admin_token),
        json={
            "campus_id": campus_id,
            "name": name,
            "code": code,
            "capacity": capacity,
            "application_opens_at": opens_at.isoformat(),
            "application_closes_at": closes_at.isoformat(),
        },
    )
    program_id = require_status(response, 201, f"create program {code}")["id"]
    if criteria is not None:
        criteria_response = runner.request(
            "PUT",
            f"/api/v1/programs/{program_id}/criteria",
            headers=auth(admin_token),
            json=criteria,
        )
        require_status(criteria_response, 200, f"set criteria {code}")
    return program_id


def run_suite(runner: Runner) -> None:
    now = datetime.now(UTC)
    academic_year = f"{now.year}/{now.year + 1}"
    closed_year = f"{now.year - 1}/{now.year}"
    window_opens = now - timedelta(days=1)
    window_closes = now + timedelta(days=30)
    closed_opens = now - timedelta(days=10)
    closed_closes = now - timedelta(days=1)
    identities = IdentityFactory()

    # Root and health checks -------------------------------------------------
    runner.check(
        "root welcome message",
        "GET",
        "/",
        expect=200,
        op=("GET", "/"),
        outcome="success",
        validator=lambda r: r.json().get("message") == f"Welcome to {settings.app_name}",
    )
    runner.check(
        "root rejects unsupported method",
        "PUT",
        "/",
        expect=405,
        op=("GET", "/"),
        outcome="failure",
        error_code="method_not_allowed",
    )
    runner.check(
        "api health check",
        "GET",
        "/api/v1/health",
        expect=200,
        op=("GET", "/api/v1/health"),
        outcome="success",
        validator=lambda r: r.json() == {"status": "ok", "database": "ok"},
    )
    runner.check(
        "alias health endpoint",
        "GET",
        "/health",
        expect=200,
        validator=lambda r: r.json() == {"status": "ok", "database": "ok"},
    )

    class BrokenSession:
        def execute(self, *_args: Any, **_kwargs: Any):
            raise SQLAlchemyError("simulated database failure")

    app.dependency_overrides[get_db] = BrokenSession
    try:
        runner.check(
            "health reports database unavailable",
            "GET",
            "/api/v1/health",
            expect=503,
            op=("GET", "/api/v1/health"),
            outcome="failure",
            error_code="database_unavailable",
        )
    finally:
        app.dependency_overrides.pop(get_db, None)

    # Super admin and auth flow ---------------------------------------------
    super_tokens = login_raw(runner, SUPER_EMAIL, SUPER_PASSWORD)
    super_token = super_tokens["access_token"]

    alpha_payload = {
        "full_name": "E2E Student Alpha",
        "email": "e2e-alpha@example.com",
        "phone": "+250788100001",
        "date_of_birth": "2005-05-10",
        "gender": "female",
        "national_id": "E2E-NID-ALPHA-001",
        "district": "Gasabo",
        "address": "E2E Alpha Address",
        "previous_school": "E2E Alpha Secondary School",
        "completion_year": 2022,
        "average_score": 82.5,
        "combination": "PCM",
    }
    alpha_reg_resp = runner.check(
        "register student with complete profile",
        "POST",
        "/api/v1/auth/register",
        expect=201,
        op=("POST", "/api/v1/auth/register"),
        outcome="success",
        json_body=alpha_payload,
        validator=lambda r: (
            bool(REGISTRATION_PATTERN.match(r.json()["registration_number"]))
            and bool(r.json()["setup_token"])
            and r.json()["profile_completed"] is True
        ),
    )
    alpha_reg = alpha_reg_resp.json()
    alpha_id = alpha_reg["id"]
    alpha_registration = alpha_reg["registration_number"]
    alpha_setup_token = alpha_reg["setup_token"]

    runner.check(
        "register rejects duplicate email",
        "POST",
        "/api/v1/auth/register",
        expect=409,
        op=("POST", "/api/v1/auth/register"),
        outcome="failure",
        error_code="email_already_registered",
        json_body=alpha_payload,
    )
    runner.check(
        "register rejects partial profile",
        "POST",
        "/api/v1/auth/register",
        expect=422,
        error_code="validation_error",
        json_body={
            "full_name": "E2E Partial Profile",
            "email": "e2e-partial@example.com",
            "phone": "+250788100099",
            "date_of_birth": "2005-01-01",
        },
    )
    runner.check(
        "set password rejects invalid setup token",
        "POST",
        "/api/v1/auth/set-password",
        expect=400,
        op=("POST", "/api/v1/auth/set-password"),
        outcome="failure",
        error_code="invalid_setup_token",
        json_body={
            "registration_number": alpha_registration,
            "setup_token": "not-a-real-token",
            "password": STUDENT_PASSWORD,
        },
    )
    runner.check(
        "set password with valid setup token",
        "POST",
        "/api/v1/auth/set-password",
        expect=200,
        op=("POST", "/api/v1/auth/set-password"),
        outcome="success",
        json_body={
            "registration_number": alpha_registration,
            "setup_token": alpha_setup_token,
            "password": STUDENT_PASSWORD,
        },
    )
    runner.check(
        "set password token is single-use",
        "POST",
        "/api/v1/auth/set-password",
        expect=400,
        error_code="invalid_setup_token",
        json_body={
            "registration_number": alpha_registration,
            "setup_token": alpha_setup_token,
            "password": STUDENT_PASSWORD,
        },
    )
    runner.check(
        "login rejects wrong password",
        "POST",
        "/api/v1/auth/login",
        expect=401,
        op=("POST", "/api/v1/auth/login"),
        outcome="failure",
        error_code="invalid_credentials",
        json_body={"identifier": "e2e-alpha@example.com", "password": "WrongPass123"},
    )
    alpha_login_resp = runner.check(
        "login with email",
        "POST",
        "/api/v1/auth/login",
        expect=200,
        op=("POST", "/api/v1/auth/login"),
        outcome="success",
        json_body={"identifier": "e2e-alpha@example.com", "password": STUDENT_PASSWORD},
        validator=lambda r: (
            bool(r.json()["access_token"])
            and bool(r.json()["refresh_token"])
            and "password_hash" not in r.json()["user"]
            and r.json()["user"]["role"] == "student"
        ),
    )
    alpha_tokens = alpha_login_resp.json()
    runner.check(
        "login with registration number",
        "POST",
        "/api/v1/auth/login",
        expect=200,
        json_body={
            "identifier": alpha_registration,
            "password": STUDENT_PASSWORD,
        },
    )
    runner.check(
        "get current user",
        "GET",
        "/api/v1/auth/me",
        expect=200,
        op=("GET", "/api/v1/auth/me"),
        outcome="success",
        headers=auth(alpha_tokens["access_token"]),
        validator=lambda r: r.json()["id"] == alpha_id and "password_hash" not in r.json(),
    )
    runner.check(
        "get current user requires authentication",
        "GET",
        "/api/v1/auth/me",
        expect=401,
        op=("GET", "/api/v1/auth/me"),
        outcome="failure",
        error_code="unauthorized",
    )
    refreshed_resp = runner.check(
        "refresh token rotates session",
        "POST",
        "/api/v1/auth/refresh",
        expect=200,
        op=("POST", "/api/v1/auth/refresh"),
        outcome="success",
        json_body={"refresh_token": alpha_tokens["refresh_token"]},
        validator=lambda r: (
            bool(r.json()["access_token"])
            and r.json()["refresh_token"] != alpha_tokens["refresh_token"]
        ),
    )
    rotated_tokens = refreshed_resp.json()
    runner.check(
        "refresh rejects rotated-out token",
        "POST",
        "/api/v1/auth/refresh",
        expect=401,
        op=("POST", "/api/v1/auth/refresh"),
        outcome="failure",
        error_code="invalid_token",
        json_body={"refresh_token": alpha_tokens["refresh_token"]},
    )
    runner.check(
        "logout revokes refresh token",
        "POST",
        "/api/v1/auth/logout",
        expect=200,
        op=("POST", "/api/v1/auth/logout"),
        outcome="success",
        headers=auth(rotated_tokens["access_token"]),
        json_body={"refresh_token": rotated_tokens["refresh_token"]},
    )
    runner.check(
        "logout requires authentication",
        "POST",
        "/api/v1/auth/logout",
        expect=401,
        op=("POST", "/api/v1/auth/logout"),
        outcome="failure",
        error_code="unauthorized",
    )
    alpha_tokens = login_raw(runner, "e2e-alpha@example.com", STUDENT_PASSWORD)

    runner.check(
        "change password rejects wrong current password",
        "POST",
        "/api/v1/auth/change-password",
        expect=400,
        op=("POST", "/api/v1/auth/change-password"),
        outcome="failure",
        error_code="invalid_current_password",
        headers=auth(alpha_tokens["access_token"]),
        json_body={
            "current_password": "WrongCurrent123",
            "new_password": STUDENT_NEW_PASSWORD,
        },
    )
    runner.check(
        "change password rejects unchanged password",
        "POST",
        "/api/v1/auth/change-password",
        expect=400,
        error_code="password_unchanged",
        headers=auth(alpha_tokens["access_token"]),
        json_body={
            "current_password": STUDENT_PASSWORD,
            "new_password": STUDENT_PASSWORD,
        },
    )
    runner.check(
        "change password success",
        "POST",
        "/api/v1/auth/change-password",
        expect=200,
        op=("POST", "/api/v1/auth/change-password"),
        outcome="success",
        headers=auth(alpha_tokens["access_token"]),
        json_body={
            "current_password": STUDENT_PASSWORD,
            "new_password": STUDENT_NEW_PASSWORD,
        },
    )
    runner.check(
        "refresh token revoked after password change",
        "POST",
        "/api/v1/auth/refresh",
        expect=401,
        error_code="invalid_token",
        json_body={"refresh_token": alpha_tokens["refresh_token"]},
    )
    runner.check(
        "login rejects old password after change",
        "POST",
        "/api/v1/auth/login",
        expect=401,
        error_code="invalid_credentials",
        json_body={"identifier": "e2e-alpha@example.com", "password": STUDENT_PASSWORD},
    )
    alpha_tokens = login_raw(runner, "e2e-alpha@example.com", STUDENT_NEW_PASSWORD)
    alpha = {
        "id": alpha_id,
        "registration_number": alpha_registration,
        "email": "e2e-alpha@example.com",
        "phone": "+250788100001",
        "password": STUDENT_NEW_PASSWORD,
        "token": alpha_tokens["access_token"],
        "refresh": alpha_tokens["refresh_token"],
    }

    # Admin account management ----------------------------------------------
    admin1_payload = {
        "full_name": "E2E Admin One",
        "email": "e2e-admin1@example.com",
        "phone": "+250788200001",
        "password": ADMIN_PASSWORD,
    }
    admin1_resp = runner.check(
        "super admin creates admin",
        "POST",
        "/api/v1/admin/admins",
        expect=201,
        op=("POST", "/api/v1/admin/admins"),
        outcome="success",
        headers=auth(super_token),
        json_body=admin1_payload,
        validator=lambda r: (
            r.json()["role"] == "admin"
            and r.json()["is_active"] is True
            and "password_hash" not in r.json()
        ),
    )
    admin1 = admin1_resp.json()
    admin1_tokens = login_raw(runner, admin1["email"], ADMIN_PASSWORD)
    admin1_token = admin1_tokens["access_token"]

    runner.check(
        "create admin rejects duplicate email",
        "POST",
        "/api/v1/admin/admins",
        expect=409,
        error_code="email_already_registered",
        headers=auth(super_token),
        json_body={
            "full_name": "E2E Admin Duplicate",
            "email": admin1["email"],
            "phone": "+250788200009",
            "password": ADMIN_PASSWORD,
        },
    )
    runner.check(
        "create admin requires super admin",
        "POST",
        "/api/v1/admin/admins",
        expect=403,
        op=("POST", "/api/v1/admin/admins"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(admin1_token),
        json_body={
            "full_name": "E2E Admin Forbidden",
            "email": "e2e-admin-forbidden@example.com",
            "phone": "+250788200010",
            "password": ADMIN_PASSWORD,
        },
    )
    admin2_resp = runner.request(
        "POST",
        "/api/v1/admin/admins",
        headers=auth(super_token),
        json={
            "full_name": "E2E Admin Two",
            "email": "e2e-admin2@example.com",
            "phone": "+250788200002",
            "password": ADMIN_PASSWORD,
        },
    )
    admin2 = require_status(admin2_resp, 201, "create admin2")
    admin2_tokens = login_raw(runner, admin2["email"], ADMIN_PASSWORD)
    runner.check(
        "super admin lists admins",
        "GET",
        "/api/v1/admin/admins",
        expect=200,
        op=("GET", "/api/v1/admin/admins"),
        outcome="success",
        headers=auth(super_token),
        validator=lambda r: any(item["id"] == admin1["id"] for item in r.json()),
    )
    runner.check(
        "list admins requires super admin",
        "GET",
        "/api/v1/admin/admins",
        expect=403,
        op=("GET", "/api/v1/admin/admins"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(admin1_token),
    )
    runner.check(
        "deactivate admin",
        "POST",
        f"/api/v1/admin/admins/{admin2['id']}/deactivate",
        expect=200,
        op=("POST", "/api/v1/admin/admins/{admin_id}/deactivate"),
        outcome="success",
        headers=auth(super_token),
        validator=lambda r: r.json()["is_active"] is False,
    )
    runner.check(
        "deactivate missing admin",
        "POST",
        f"/api/v1/admin/admins/{uuid.uuid4()}/deactivate",
        expect=404,
        op=("POST", "/api/v1/admin/admins/{admin_id}/deactivate"),
        outcome="failure",
        error_code="admin_not_found",
        headers=auth(super_token),
    )
    runner.check(
        "deactivated admin access rejected",
        "GET",
        "/api/v1/auth/me",
        expect=403,
        error_code="account_inactive",
        headers=auth(admin2_tokens["access_token"]),
    )
    runner.check(
        "deactivated admin refresh revoked",
        "POST",
        "/api/v1/auth/refresh",
        expect=401,
        error_code="invalid_token",
        json_body={"refresh_token": admin2_tokens["refresh_token"]},
    )

    # Campuses --------------------------------------------------------------
    campus_payload = {
        "name": "E2E Kigali Campus",
        "code": "e2e_kgl",
        "district": "Gasabo",
    }
    campus_resp = runner.check(
        "admin creates campus",
        "POST",
        "/api/v1/campuses",
        expect=201,
        op=("POST", "/api/v1/campuses"),
        outcome="success",
        headers=auth(admin1_token),
        json_body=campus_payload,
        validator=lambda r: r.json()["code"] == "E2E_KGL",
    )
    campus1_id = campus_resp.json()["id"]
    runner.check(
        "create campus rejects duplicate code",
        "POST",
        "/api/v1/campuses",
        expect=409,
        op=("POST", "/api/v1/campuses"),
        outcome="failure",
        error_code="campus_code_taken",
        headers=auth(admin1_token),
        json_body={
            "name": "E2E Other Campus",
            "code": "E2E_KGL",
            "district": "Huye",
        },
    )
    runner.check(
        "create campus requires admin role",
        "POST",
        "/api/v1/campuses",
        expect=403,
        error_code="forbidden",
        headers=auth(alpha["token"]),
        json_body={
            "name": "E2E Student Campus",
            "code": "E2E_STU",
            "district": "Huye",
        },
    )
    runner.check(
        "list campuses",
        "GET",
        "/api/v1/campuses",
        expect=200,
        op=("GET", "/api/v1/campuses"),
        outcome="success",
        validator=lambda r: any(item["id"] == campus1_id for item in r.json()),
    )
    runner.check(
        "list campuses rejects unsupported method",
        "PUT",
        "/api/v1/campuses",
        expect=405,
        op=("GET", "/api/v1/campuses"),
        outcome="failure",
        error_code="method_not_allowed",
    )
    runner.check(
        "get campus detail",
        "GET",
        f"/api/v1/campuses/{campus1_id}",
        expect=200,
        op=("GET", "/api/v1/campuses/{campus_id}"),
        outcome="success",
        validator=lambda r: r.json()["id"] == campus1_id,
    )
    runner.check(
        "get missing campus",
        "GET",
        f"/api/v1/campuses/{uuid.uuid4()}",
        expect=404,
        op=("GET", "/api/v1/campuses/{campus_id}"),
        outcome="failure",
        error_code="campus_not_found",
    )
    runner.check(
        "update campus",
        "PATCH",
        f"/api/v1/campuses/{campus1_id}",
        expect=200,
        op=("PATCH", "/api/v1/campuses/{campus_id}"),
        outcome="success",
        headers=auth(admin1_token),
        json_body={"district": "Kigali City"},
        validator=lambda r: r.json()["district"] == "Kigali City",
    )
    runner.check(
        "update missing campus",
        "PATCH",
        f"/api/v1/campuses/{uuid.uuid4()}",
        expect=404,
        op=("PATCH", "/api/v1/campuses/{campus_id}"),
        outcome="failure",
        error_code="campus_not_found",
        headers=auth(admin1_token),
        json_body={"district": "Huye"},
    )
    temp_campus_id = create_campus_raw(runner, admin1_token, "E2E Temp Campus", "E2E_TMP", "Huye")
    runner.check(
        "deactivate campus",
        "POST",
        f"/api/v1/campuses/{temp_campus_id}/deactivate",
        expect=200,
        op=("POST", "/api/v1/campuses/{campus_id}/deactivate"),
        outcome="success",
        headers=auth(admin1_token),
        validator=lambda r: r.json()["is_active"] is False,
    )
    runner.check(
        "deactivate missing campus",
        "POST",
        f"/api/v1/campuses/{uuid.uuid4()}/deactivate",
        expect=404,
        op=("POST", "/api/v1/campuses/{campus_id}/deactivate"),
        outcome="failure",
        error_code="campus_not_found",
        headers=auth(admin1_token),
    )
    runner.check(
        "public campus list hides inactive campus",
        "GET",
        "/api/v1/campuses",
        expect=200,
        validator=lambda r: all(item["id"] != temp_campus_id for item in r.json()),
    )

    # Programs and criteria -------------------------------------------------
    program1_payload = {
        "campus_id": campus1_id,
        "name": "BSc Computer Science E2E",
        "code": "cse2e",
        "capacity": 2,
        "application_opens_at": window_opens.isoformat(),
        "application_closes_at": window_closes.isoformat(),
    }
    program1_resp = runner.check(
        "admin creates program",
        "POST",
        "/api/v1/programs",
        expect=201,
        op=("POST", "/api/v1/programs"),
        outcome="success",
        headers=auth(admin1_token),
        json_body=program1_payload,
        validator=lambda r: (
            r.json()["code"] == "CSE2E"
            and r.json()["capacity"] == 2
            and r.json()["is_active"] is True
        ),
    )
    program1_id = program1_resp.json()["id"]
    runner.check(
        "create program rejects duplicate code",
        "POST",
        "/api/v1/programs",
        expect=409,
        op=("POST", "/api/v1/programs"),
        outcome="failure",
        error_code="program_code_taken",
        headers=auth(admin1_token),
        json_body={**program1_payload, "name": "E2E Other Program"},
    )
    runner.check(
        "create program rejects invalid window",
        "POST",
        "/api/v1/programs",
        expect=422,
        error_code="validation_error",
        headers=auth(admin1_token),
        json_body={
            **program1_payload,
            "name": "E2E Bad Window",
            "code": "BADWIN",
            "application_opens_at": window_closes.isoformat(),
            "application_closes_at": window_opens.isoformat(),
        },
    )
    criteria1_payload = {
        "min_average_score": "60.00",
        "min_age": 16,
        "max_age": 30,
        "allowed_combinations": ["pcm", "mpc"],
        "earliest_completion_year": 2018,
        "required_documents": ["national_id", "transcript"],
    }
    runner.check(
        "set program criteria",
        "PUT",
        f"/api/v1/programs/{program1_id}/criteria",
        expect=200,
        op=("PUT", "/api/v1/programs/{program_id}/criteria"),
        outcome="success",
        headers=auth(admin1_token),
        json_body=criteria1_payload,
        validator=lambda r: (
            r.json()["criteria"] is not None
            and r.json()["criteria"]["allowed_combinations"] == ["PCM", "MPC"]
            and r.json()["criteria"]["required_documents"] == ["national_id", "transcript"]
        ),
    )
    runner.check(
        "set criteria rejects invalid age range",
        "PUT",
        f"/api/v1/programs/{program1_id}/criteria",
        expect=422,
        op=("PUT", "/api/v1/programs/{program_id}/criteria"),
        outcome="failure",
        error_code="validation_error",
        headers=auth(admin1_token),
        json_body={**criteria1_payload, "min_age": 25, "max_age": 20},
    )
    runner.check(
        "list programs",
        "GET",
        "/api/v1/programs",
        expect=200,
        op=("GET", "/api/v1/programs"),
        outcome="success",
        validator=lambda r: any(item["id"] == program1_id for item in r.json()),
    )
    runner.check(
        "list programs filters by campus",
        "GET",
        "/api/v1/programs",
        params={"campus_id": campus1_id},
        expect=200,
        validator=lambda r: len(r.json()) == 1 and r.json()[0]["id"] == program1_id,
    )
    runner.check(
        "list programs rejects invalid campus filter",
        "GET",
        "/api/v1/programs",
        params={"campus_id": "not-a-uuid"},
        expect=422,
        op=("GET", "/api/v1/programs"),
        outcome="failure",
        error_code="validation_error",
    )
    runner.check(
        "get program detail",
        "GET",
        f"/api/v1/programs/{program1_id}",
        expect=200,
        op=("GET", "/api/v1/programs/{program_id}"),
        outcome="success",
        validator=lambda r: r.json()["criteria"]["min_average_score"] == "60.00",
    )
    runner.check(
        "get missing program",
        "GET",
        f"/api/v1/programs/{uuid.uuid4()}",
        expect=404,
        op=("GET", "/api/v1/programs/{program_id}"),
        outcome="failure",
        error_code="program_not_found",
    )
    runner.check(
        "update program",
        "PATCH",
        f"/api/v1/programs/{program1_id}",
        expect=200,
        op=("PATCH", "/api/v1/programs/{program_id}"),
        outcome="success",
        headers=auth(admin1_token),
        json_body={"name": "BSc Computer Science E2E Updated"},
        validator=lambda r: r.json()["name"] == "BSc Computer Science E2E Updated",
    )
    runner.check(
        "update missing program",
        "PATCH",
        f"/api/v1/programs/{uuid.uuid4()}",
        expect=404,
        op=("PATCH", "/api/v1/programs/{program_id}"),
        outcome="failure",
        error_code="program_not_found",
        headers=auth(admin1_token),
        json_body={"name": "No Such Program"},
    )
    deactivated_program_id = create_program_raw(
        runner,
        admin1_token,
        campus_id=campus1_id,
        name="E2E Deactivated Program",
        code="DEACT1",
        capacity=5,
        opens_at=window_opens,
        closes_at=window_closes,
    )
    runner.check(
        "deactivate program",
        "POST",
        f"/api/v1/programs/{deactivated_program_id}/deactivate",
        expect=200,
        op=("POST", "/api/v1/programs/{program_id}/deactivate"),
        outcome="success",
        headers=auth(admin1_token),
        validator=lambda r: r.json()["is_active"] is False,
    )
    runner.check(
        "deactivate missing program",
        "POST",
        f"/api/v1/programs/{uuid.uuid4()}/deactivate",
        expect=404,
        op=("POST", "/api/v1/programs/{program_id}/deactivate"),
        outcome="failure",
        error_code="program_not_found",
        headers=auth(admin1_token),
    )
    # Student profiles and documents ---------------------------------------
    alpha_profile_resp = runner.check(
        "get own student profile",
        "GET",
        "/api/v1/profile",
        expect=200,
        op=("GET", "/api/v1/profile"),
        outcome="success",
        headers=auth(alpha["token"]),
        validator=lambda r: r.json()["national_id"] == "E2E-NID-ALPHA-001",
    )
    if alpha_profile_resp.json()["combination"] != "PCM":
        raise RuntimeError("alpha profile combination was not preserved")

    beta_identity = identities.make("beta")
    beta = activate_student(runner, beta_identity, "E2E Student Beta", profile=None)
    runner.check(
        "get profile missing for new student",
        "GET",
        "/api/v1/profile",
        expect=404,
        op=("GET", "/api/v1/profile"),
        outcome="failure",
        error_code="profile_not_found",
        headers=auth(beta["token"]),
    )
    beta_profile_payload = profile_payload(beta_identity, average_score=75.5, combination="mpc")
    runner.check(
        "create student profile",
        "POST",
        "/api/v1/profile",
        expect=201,
        op=("POST", "/api/v1/profile"),
        outcome="success",
        headers=auth(beta["token"]),
        json_body=beta_profile_payload,
        validator=lambda r: (
            r.json()["combination"] == "MPC" and r.json()["average_score"] == "75.50"
        ),
    )
    runner.check(
        "create profile rejects duplicate",
        "POST",
        "/api/v1/profile",
        expect=409,
        op=("POST", "/api/v1/profile"),
        outcome="failure",
        error_code="profile_already_exists",
        headers=auth(beta["token"]),
        json_body=beta_profile_payload,
    )
    runner.check(
        "update student profile",
        "PATCH",
        "/api/v1/profile",
        expect=200,
        op=("PATCH", "/api/v1/profile"),
        outcome="success",
        headers=auth(beta["token"]),
        json_body={"district": "Kicukiro"},
        validator=lambda r: r.json()["district"] == "Kicukiro",
    )
    runner.check(
        "update profile rejects empty body",
        "PATCH",
        "/api/v1/profile",
        expect=422,
        op=("PATCH", "/api/v1/profile"),
        outcome="failure",
        error_code="validation_error",
        headers=auth(beta["token"]),
        json_body={},
    )

    alpha_doc_resp = runner.check(
        "upload national ID document",
        "POST",
        "/api/v1/documents",
        expect=201,
        op=("POST", "/api/v1/documents"),
        outcome="success",
        headers=auth(alpha["token"]),
        data={"type": "national_id"},
        files={"file": ("national-id.pdf", PDF_BYTES, "application/octet-stream")},
        validator=lambda r: (
            r.json()["content_type"] == "application/pdf"
            and r.json()["size"] == len(PDF_BYTES)
            and "data" not in r.json()
        ),
    )
    alpha_nid_doc_id = alpha_doc_resp.json()["id"]
    upload_document_raw(runner, alpha, "transcript", PNG_BYTES, "transcript.png")
    runner.check(
        "upload document rejects invalid file signature",
        "POST",
        "/api/v1/documents",
        expect=422,
        op=("POST", "/api/v1/documents"),
        outcome="failure",
        error_code="invalid_file_type",
        headers=auth(alpha["token"]),
        data={"type": "certificate"},
        files={"file": ("notes.txt", b"not an allowed document", "text/plain")},
    )
    runner.check(
        "upload document rejects duplicate type",
        "POST",
        "/api/v1/documents",
        expect=409,
        error_code="document_type_already_uploaded",
        headers=auth(alpha["token"]),
        data={"type": "transcript"},
        files={"file": ("transcript-2.png", PNG_BYTES, "image/png")},
    )
    oversized = b"%PDF-" + b"0" * (2 * 1024 * 1024)
    runner.check(
        "upload document rejects file over 2 MB",
        "POST",
        "/api/v1/documents",
        expect=413,
        error_code="file_too_large",
        headers=auth(alpha["token"]),
        data={"type": "certificate"},
        files={"file": ("oversized.pdf", oversized, "application/pdf")},
    )
    runner.check(
        "list own documents",
        "GET",
        "/api/v1/documents",
        expect=200,
        op=("GET", "/api/v1/documents"),
        outcome="success",
        headers=auth(alpha["token"]),
        validator=lambda r: len(r.json()) == 2 and all("data" not in item for item in r.json()),
    )
    runner.check(
        "list documents requires student role",
        "GET",
        "/api/v1/documents",
        expect=403,
        op=("GET", "/api/v1/documents"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(admin1_token),
    )
    runner.check(
        "download own document",
        "GET",
        f"/api/v1/documents/{alpha_nid_doc_id}/download",
        expect=200,
        op=("GET", "/api/v1/documents/{document_id}/download"),
        outcome="success",
        headers=auth(alpha["token"]),
        validator=lambda r: (
            r.content == PDF_BYTES
            and r.headers["content-type"].startswith("application/pdf")
            and "national-id.pdf" in r.headers.get("content-disposition", "")
        ),
    )
    runner.check(
        "admin downloads student document",
        "GET",
        f"/api/v1/documents/{alpha_nid_doc_id}/download",
        expect=200,
        headers=auth(admin1_token),
        validator=lambda r: r.content == PDF_BYTES,
    )
    runner.check(
        "download another student's document forbidden",
        "GET",
        f"/api/v1/documents/{alpha_nid_doc_id}/download",
        expect=403,
        op=("GET", "/api/v1/documents/{document_id}/download"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(beta["token"]),
    )
    beta_extra_doc = upload_document_raw(runner, beta, "certificate", JPG_BYTES, "certificate.jpg")
    runner.check(
        "delete own document",
        "DELETE",
        f"/api/v1/documents/{beta_extra_doc['id']}",
        expect=204,
        op=("DELETE", "/api/v1/documents/{document_id}"),
        outcome="success",
        headers=auth(beta["token"]),
    )
    runner.check(
        "delete another student's document forbidden",
        "DELETE",
        f"/api/v1/documents/{alpha_nid_doc_id}",
        expect=403,
        op=("DELETE", "/api/v1/documents/{document_id}"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(beta["token"]),
    )

    # Alpha application: create -> submit -> review -> approve --------------
    alpha_app_resp = runner.check(
        "create application draft",
        "POST",
        "/api/v1/applications",
        expect=201,
        op=("POST", "/api/v1/applications"),
        outcome="success",
        headers=auth(alpha["token"]),
        json_body={"program_id": program1_id, "academic_year": academic_year},
        validator=lambda r: (
            r.json()["status"] == "draft"
            and len(r.json()["history"]) == 1
            and r.json()["eligibility_result"] is None
        ),
    )
    alpha_app_id = alpha_app_resp.json()["id"]
    runner.check(
        "create duplicate active application rejected",
        "POST",
        "/api/v1/applications",
        expect=409,
        op=("POST", "/api/v1/applications"),
        outcome="failure",
        error_code="active_application_exists",
        headers=auth(alpha["token"]),
        json_body={"program_id": program1_id, "academic_year": academic_year},
    )
    runner.check(
        "create application rejects inactive program",
        "POST",
        "/api/v1/applications",
        expect=409,
        error_code="program_inactive",
        headers=auth(alpha["token"]),
        json_body={
            "program_id": deactivated_program_id,
            "academic_year": academic_year,
        },
    )
    runner.check(
        "create application rejects invalid academic year",
        "POST",
        "/api/v1/applications",
        expect=422,
        error_code="validation_error",
        headers=auth(alpha["token"]),
        json_body={"program_id": program1_id, "academic_year": "summer"},
    )
    runner.check(
        "list own applications",
        "GET",
        "/api/v1/applications",
        expect=200,
        op=("GET", "/api/v1/applications"),
        outcome="success",
        headers=auth(alpha["token"]),
        validator=lambda r: any(item["id"] == alpha_app_id for item in r.json()),
    )
    runner.check(
        "list applications requires student role",
        "GET",
        "/api/v1/applications",
        expect=403,
        op=("GET", "/api/v1/applications"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(admin1_token),
    )
    runner.check(
        "get own application detail",
        "GET",
        f"/api/v1/applications/{alpha_app_id}",
        expect=200,
        op=("GET", "/api/v1/applications/{application_id}"),
        outcome="success",
        headers=auth(alpha["token"]),
        validator=lambda r: r.json()["id"] == alpha_app_id,
    )
    runner.check(
        "get another student's application forbidden",
        "GET",
        f"/api/v1/applications/{alpha_app_id}",
        expect=403,
        op=("GET", "/api/v1/applications/{application_id}"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(beta["token"]),
    )
    runner.check(
        "submit application evaluates eligibility",
        "POST",
        f"/api/v1/applications/{alpha_app_id}/submit",
        expect=200,
        op=("POST", "/api/v1/applications/{application_id}/submit"),
        outcome="success",
        headers=auth(alpha["token"]),
        validator=lambda r: (
            r.json()["status"] == "submitted"
            and r.json()["eligibility_result"]["eligible"] is True
            and len(r.json()["eligibility_result"]["checks"]) == 5
            and len(r.json()["history"]) == 2
        ),
    )
    runner.check(
        "submit already submitted application rejected",
        "POST",
        f"/api/v1/applications/{alpha_app_id}/submit",
        expect=409,
        op=("POST", "/api/v1/applications/{application_id}/submit"),
        outcome="failure",
        error_code="invalid_status_transition",
        headers=auth(alpha["token"]),
    )
    runner.check(
        "profile locked while application pending",
        "PATCH",
        "/api/v1/profile",
        expect=409,
        error_code="profile_locked",
        headers=auth(alpha["token"]),
        json_body={"district": "Musanze"},
    )
    runner.check(
        "document upload locked while application pending",
        "POST",
        "/api/v1/documents",
        expect=409,
        error_code="documents_locked",
        headers=auth(alpha["token"]),
        data={"type": "certificate"},
        files={"file": ("certificate.pdf", PDF_BYTES, "application/pdf")},
    )
    runner.check(
        "document delete locked while application pending",
        "DELETE",
        f"/api/v1/documents/{alpha_nid_doc_id}",
        expect=409,
        error_code="documents_locked",
        headers=auth(alpha["token"]),
    )
    # Admin review flow: alpha application --------------------------------
    runner.check(
        "admin starts review",
        "POST",
        f"/api/v1/admin/applications/{alpha_app_id}/start-review",
        expect=200,
        op=("POST", "/api/v1/admin/applications/{application_id}/start-review"),
        outcome="success",
        headers=auth(admin1_token),
        validator=lambda r: (
            r.json()["status"] == "under_review"
            and r.json()["history"][-1]["to_status"] == "under_review"
        ),
    )
    runner.check(
        "start review rejects invalid status transition",
        "POST",
        f"/api/v1/admin/applications/{alpha_app_id}/start-review",
        expect=409,
        op=("POST", "/api/v1/admin/applications/{application_id}/start-review"),
        outcome="failure",
        error_code="invalid_status_transition",
        headers=auth(admin1_token),
    )
    runner.check(
        "admin approves eligible application",
        "POST",
        f"/api/v1/admin/applications/{alpha_app_id}/approve",
        expect=200,
        op=("POST", "/api/v1/admin/applications/{application_id}/approve"),
        outcome="success",
        headers=auth(admin1_token),
        validator=lambda r: (
            r.json()["status"] == "approved"
            and r.json()["reviewed_by"] == admin1["id"]
            and r.json()["decision_reason"] is None
            and r.json()["history"][-1]["to_status"] == "approved"
        ),
    )
    alpha_letter_resp = runner.check(
        "download admission letter as student owner",
        "GET",
        f"/api/v1/applications/{alpha_app_id}/admission-letter",
        expect=200,
        op=("GET", "/api/v1/applications/{application_id}/admission-letter"),
        outcome="success",
        headers=auth(alpha["token"]),
        validator=lambda r: (
            r.content.startswith(b"%PDF-")
            and r.headers["content-type"].startswith("application/pdf")
            and f"admission-letter-{alpha['registration_number']}.pdf"
            in r.headers.get("content-disposition", "")
        ),
    )
    if not alpha_letter_resp.content.startswith(b"%PDF-"):
        raise RuntimeError("alpha admission letter was not a PDF")
    runner.check(
        "admin downloads admission letter",
        "GET",
        f"/api/v1/applications/{alpha_app_id}/admission-letter",
        expect=200,
        headers=auth(admin1_token),
        validator=lambda r: r.content.startswith(b"%PDF-"),
    )
    runner.check(
        "admission letter forbidden for another student",
        "GET",
        f"/api/v1/applications/{alpha_app_id}/admission-letter",
        expect=403,
        op=("GET", "/api/v1/applications/{application_id}/admission-letter"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(beta["token"]),
    )
    runner.check(
        "profile unlocks after decision",
        "PATCH",
        "/api/v1/profile",
        expect=200,
        headers=auth(alpha["token"]),
        json_body={"district": "Gasabo"},
        validator=lambda r: r.json()["district"] == "Gasabo",
    )

    # Eligibility override flow --------------------------------------------
    echo_identity = identities.make("echo")
    echo = activate_student(
        runner,
        echo_identity,
        "E2E Student Echo",
        profile=profile_payload(echo_identity, average_score=40.0),
    )
    upload_document_raw(runner, echo, "national_id", PDF_BYTES, "echo-id.pdf")
    upload_document_raw(runner, echo, "transcript", PNG_BYTES, "echo-transcript.png")
    echo_app_id = create_application_raw(runner, echo, program1_id, academic_year)
    echo_submitted = submit_application_raw(runner, echo, echo_app_id)
    if echo_submitted["eligibility_result"]["eligible"] is not False:
        raise RuntimeError("echo application should have failed eligibility")
    start_review_raw(runner, admin1_token, echo_app_id)
    runner.check(
        "approve ineligible application requires override reason",
        "POST",
        f"/api/v1/admin/applications/{echo_app_id}/approve",
        expect=422,
        op=("POST", "/api/v1/admin/applications/{application_id}/approve"),
        outcome="failure",
        error_code="override_reason_required",
        headers=auth(admin1_token),
        json_body={},
    )
    runner.check(
        "approve ineligible application with override reason",
        "POST",
        f"/api/v1/admin/applications/{echo_app_id}/approve",
        expect=200,
        headers=auth(admin1_token),
        json_body={"override_reason": "Eligibility override approved by E2E admin"},
        validator=lambda r: (
            r.json()["status"] == "approved"
            and r.json()["decision_reason"] == "Eligibility override approved by E2E admin"
            and "override" in r.json()["history"][-1]["note"].lower()
        ),
    )

    # Capacity is now full (2 approved for program1/academic_year) ----------
    mike_identity = identities.make("mike")
    mike = activate_student(
        runner,
        mike_identity,
        "E2E Student Mike",
        profile=profile_payload(mike_identity, average_score=88.0),
    )
    upload_document_raw(runner, mike, "national_id", PDF_BYTES, "mike-id.pdf")
    upload_document_raw(runner, mike, "transcript", PDF_BYTES, "mike-transcript.pdf")
    mike_app_id = create_application_raw(runner, mike, program1_id, academic_year)
    submit_application_raw(runner, mike, mike_app_id)
    start_review_raw(runner, admin1_token, mike_app_id)
    runner.check(
        "approve rejects when program capacity is full",
        "POST",
        f"/api/v1/admin/applications/{mike_app_id}/approve",
        expect=409,
        op=("POST", "/api/v1/admin/applications/{application_id}/approve"),
        outcome="failure",
        error_code="program_capacity_full",
        headers=auth(admin1_token),
    )

    # Rejection flow --------------------------------------------------------
    india_identity = identities.make("india")
    india = activate_student(
        runner,
        india_identity,
        "E2E Student India",
        profile=profile_payload(india_identity, average_score=85.0),
    )
    upload_document_raw(runner, india, "national_id", PDF_BYTES, "india-id.pdf")
    upload_document_raw(runner, india, "transcript", PNG_BYTES, "india-transcript.png")
    india_app_id = create_application_raw(runner, india, program1_id, academic_year)
    submit_application_raw(runner, india, india_app_id)
    start_review_raw(runner, admin1_token, india_app_id)
    runner.check(
        "reject requires a decision reason",
        "POST",
        f"/api/v1/admin/applications/{india_app_id}/reject",
        expect=422,
        op=("POST", "/api/v1/admin/applications/{application_id}/reject"),
        outcome="failure",
        error_code="validation_error",
        headers=auth(admin1_token),
        json_body={"reason": "   "},
    )
    runner.check(
        "admin rejects application with reason",
        "POST",
        f"/api/v1/admin/applications/{india_app_id}/reject",
        expect=200,
        op=("POST", "/api/v1/admin/applications/{application_id}/reject"),
        outcome="success",
        headers=auth(admin1_token),
        json_body={"reason": "Transcript did not meet program requirements"},
        validator=lambda r: (
            r.json()["status"] == "rejected"
            and r.json()["decision_reason"] == "Transcript did not meet program requirements"
            and r.json()["history"][-1]["to_status"] == "rejected"
        ),
    )
    runner.check(
        "reject rejects invalid status transition",
        "POST",
        f"/api/v1/admin/applications/{alpha_app_id}/reject",
        expect=409,
        error_code="invalid_status_transition",
        headers=auth(admin1_token),
        json_body={"reason": "Too late to reject"},
    )
    runner.check(
        "admission letter unavailable for rejected application",
        "GET",
        f"/api/v1/applications/{india_app_id}/admission-letter",
        expect=409,
        op=("GET", "/api/v1/applications/{application_id}/admission-letter"),
        outcome="failure",
        error_code="application_not_approved",
        headers=auth(india["token"]),
    )
    # Withdrawal flow -------------------------------------------------------
    golf_identity = identities.make("golf")
    golf = activate_student(
        runner,
        golf_identity,
        "E2E Student Golf",
        profile=profile_payload(golf_identity, average_score=78.0),
    )
    upload_document_raw(runner, golf, "national_id", PDF_BYTES, "golf-id.pdf")
    upload_document_raw(runner, golf, "transcript", PNG_BYTES, "golf-transcript.png")
    golf_app_id = create_application_raw(runner, golf, program1_id, academic_year)
    submit_application_raw(runner, golf, golf_app_id)
    runner.check(
        "student withdraws submitted application",
        "POST",
        f"/api/v1/applications/{golf_app_id}/withdraw",
        expect=200,
        op=("POST", "/api/v1/applications/{application_id}/withdraw"),
        outcome="success",
        headers=auth(golf["token"]),
        validator=lambda r: (
            r.json()["status"] == "withdrawn"
            and r.json()["history"][-1]["to_status"] == "withdrawn"
        ),
    )
    runner.check(
        "withdraw rejects already withdrawn application",
        "POST",
        f"/api/v1/applications/{golf_app_id}/withdraw",
        expect=409,
        op=("POST", "/api/v1/applications/{application_id}/withdraw"),
        outcome="failure",
        error_code="invalid_status_transition",
        headers=auth(golf["token"]),
    )
    runner.check(
        "withdrawal reopens application slot",
        "POST",
        "/api/v1/applications",
        expect=201,
        headers=auth(golf["token"]),
        json_body={"program_id": program1_id, "academic_year": academic_year},
        validator=lambda r: r.json()["status"] == "draft",
    )
    runner.check(
        "profile unlocks after withdrawal",
        "PATCH",
        "/api/v1/profile",
        expect=200,
        headers=auth(golf["token"]),
        json_body={"district": "Huye"},
        validator=lambda r: r.json()["district"] == "Huye",
    )

    # Profile/doc validation failures and admin setup token ----------------
    foxtrot_identity = identities.make("foxtrot")
    foxtrot = activate_student(runner, foxtrot_identity, "E2E Student Foxtrot", profile=None)
    foxtrot_app_id = create_application_raw(runner, foxtrot, program1_id, closed_year)
    runner.check(
        "submit requires complete profile",
        "POST",
        f"/api/v1/applications/{foxtrot_app_id}/submit",
        expect=422,
        error_code="profile_incomplete",
        headers=auth(foxtrot["token"]),
    )
    profile_create_resp = runner.request(
        "POST",
        "/api/v1/profile",
        headers=auth(foxtrot["token"]),
        json=profile_payload(foxtrot_identity, average_score=80.0),
    )
    require_status(profile_create_resp, 201, "create foxtrot profile")
    runner.check(
        "submit requires required documents",
        "POST",
        f"/api/v1/applications/{foxtrot_app_id}/submit",
        expect=422,
        error_code="missing_required_documents",
        headers=auth(foxtrot["token"]),
    )
    token_resp = runner.check(
        "admin issues password setup token",
        "POST",
        f"/api/v1/admin/students/{foxtrot['id']}/setup-token",
        expect=201,
        op=("POST", "/api/v1/admin/students/{student_id}/setup-token"),
        outcome="success",
        headers=auth(admin1_token),
        validator=lambda r: (
            r.json()["user_id"] == foxtrot["id"]
            and r.json()["registration_number"] == foxtrot["registration_number"]
            and bool(r.json()["setup_token"])
        ),
    )
    foxtrot_new_password = "E2eFoxtrotPass789"
    reset_resp = runner.request(
        "POST",
        "/api/v1/auth/set-password",
        json={
            "registration_number": foxtrot["registration_number"],
            "setup_token": token_resp.json()["setup_token"],
            "password": foxtrot_new_password,
        },
    )
    require_status(reset_resp, 200, "foxtrot set password from admin token")
    runner.check(
        "admin setup token rejects missing student",
        "POST",
        f"/api/v1/admin/students/{uuid.uuid4()}/setup-token",
        expect=404,
        op=("POST", "/api/v1/admin/students/{student_id}/setup-token"),
        outcome="failure",
        error_code="student_not_found",
        headers=auth(admin1_token),
    )

    # Closed window flow and concurrency programs ---------------------------
    concurrency_criteria = {
        "min_average_score": "50.00",
        "min_age": 16,
        "max_age": 30,
        "allowed_combinations": ["PCM"],
        "earliest_completion_year": 2018,
        "required_documents": [],
    }
    program2_id = create_program_raw(
        runner,
        admin1_token,
        campus_id=campus1_id,
        name="E2E Concurrency Program",
        code="CONC1",
        capacity=1,
        opens_at=window_opens,
        closes_at=window_closes,
        criteria=concurrency_criteria,
    )
    program3_id = create_program_raw(
        runner,
        admin1_token,
        campus_id=campus1_id,
        name="E2E Closed Window Program",
        code="CLOSED1",
        capacity=10,
        opens_at=closed_opens,
        closes_at=closed_closes,
        criteria={**concurrency_criteria, "min_average_score": "0.00"},
    )
    charlie_identity = identities.make("charlie")
    charlie = activate_student(runner, charlie_identity, "E2E Student Charlie", profile=None)
    charlie_app_id = create_application_raw(runner, charlie, program3_id, closed_year)
    runner.check(
        "submit rejects application outside window",
        "POST",
        f"/api/v1/applications/{charlie_app_id}/submit",
        expect=409,
        error_code="application_window_closed",
        headers=auth(charlie["token"]),
    )
    # Concurrent last-seat approval ----------------------------------------
    juliet_identity = identities.make("juliet")
    kilo_identity = identities.make("kilo")
    juliet = activate_student(
        runner,
        juliet_identity,
        "E2E Student Juliet",
        profile=profile_payload(juliet_identity, average_score=80.0),
    )
    kilo = activate_student(
        runner,
        kilo_identity,
        "E2E Student Kilo",
        profile=profile_payload(kilo_identity, average_score=80.0),
    )
    concurrent_app_ids: list[str] = []
    for student in (juliet, kilo):
        app_id = create_application_raw(runner, student, program2_id, academic_year)
        submitted = submit_application_raw(runner, student, app_id)
        if submitted["eligibility_result"]["eligible"] is not True:
            raise RuntimeError("concurrency student should be eligible")
        start_review_raw(runner, admin1_token, app_id)
        concurrent_app_ids.append(app_id)

    barrier = threading.Barrier(2)
    concurrency_ips = [runner.new_ip(), runner.new_ip()]

    def approve_worker(index: int, application_id: str):
        barrier.wait(timeout=15)
        with TestClient(app, raise_server_exceptions=False) as local_client:
            response = local_client.post(
                f"/api/v1/admin/applications/{application_id}/approve",
                headers={
                    "Authorization": f"Bearer {admin1_token}",
                    "X-Forwarded-For": concurrency_ips[index],
                },
            )
            body = response.json() if response.content else {}
            return response.status_code, body

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(approve_worker, index, app_id)
            for index, app_id in enumerate(concurrent_app_ids)
        ]
        outcomes = [future.result(timeout=40) for future in futures]

    statuses = sorted(status for status, _ in outcomes)
    error_codes = [
        body.get("error", {}).get("code")
        for status, body in outcomes
        if status >= 400 and isinstance(body, dict)
    ]
    concurrent_check = require_status(
        runner.request(
            "GET",
            "/api/v1/admin/applications",
            headers=auth(admin1_token),
            params={
                "program_id": program2_id,
                "academic_year": academic_year,
                "page_size": 10,
            },
        ),
        200,
        "verify concurrency outcomes",
    )
    result_statuses = sorted(item["status"] for item in concurrent_check["items"])
    capacity_ok = (
        statuses == [200, 409]
        and "program_capacity_full" in error_codes
        and concurrent_check["total"] == 2
        and result_statuses == ["approved", "under_review"]
    )
    runner.mark(
        "concurrent last-seat approval allows only one",
        "POST",
        "/api/v1/admin/applications/{application_id}/approve",
        "200 + 409 program_capacity_full; one approved, one under_review",
        f"{statuses}, codes={error_codes}, statuses={result_statuses}",
        capacity_ok,
    )

    # Admin listing, detail, and statistics --------------------------------
    runner.check(
        "admin lists applications",
        "GET",
        "/api/v1/admin/applications",
        expect=200,
        op=("GET", "/api/v1/admin/applications"),
        outcome="success",
        headers=auth(admin1_token),
        validator=lambda r: (
            r.json()["total"] >= 8
            and r.json()["page"] == 1
            and r.json()["page_size"] == 20
            and len(r.json()["items"]) <= 20
        ),
    )
    runner.check(
        "admin filters applications",
        "GET",
        "/api/v1/admin/applications",
        headers=auth(admin1_token),
        params={
            "status": "approved",
            "program_id": program1_id,
            "campus_id": campus1_id,
            "academic_year": academic_year,
            "eligible": "true",
            "search": "Alpha",
            "page": 1,
            "page_size": 5,
        },
        expect=200,
        validator=lambda r: (
            r.json()["total"] == 1
            and r.json()["items"][0]["student"]["full_name"] == "E2E Student Alpha"
            and r.json()["pages"] == 1
        ),
    )
    runner.check(
        "admin application list forbids students",
        "GET",
        "/api/v1/admin/applications",
        expect=403,
        op=("GET", "/api/v1/admin/applications"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(alpha["token"]),
    )
    runner.check(
        "admin gets application detail",
        "GET",
        f"/api/v1/admin/applications/{alpha_app_id}",
        expect=200,
        op=("GET", "/api/v1/admin/applications/{application_id}"),
        outcome="success",
        headers=auth(admin1_token),
        validator=lambda r: (
            r.json()["id"] == alpha_app_id
            and r.json()["profile"] is not None
            and len(r.json()["documents"]) == 2
            and r.json()["student"]["profile_completed"] is True
        ),
    )
    runner.check(
        "admin application detail not found",
        "GET",
        f"/api/v1/admin/applications/{uuid.uuid4()}",
        expect=404,
        op=("GET", "/api/v1/admin/applications/{application_id}"),
        outcome="failure",
        error_code="application_not_found",
        headers=auth(admin1_token),
    )
    statuses_expected = {
        "draft",
        "submitted",
        "under_review",
        "approved",
        "rejected",
        "withdrawn",
    }
    runner.check(
        "admin statistics summary",
        "GET",
        "/api/v1/admin/statistics",
        expect=200,
        op=("GET", "/api/v1/admin/statistics"),
        outcome="success",
        headers=auth(admin1_token),
        validator=lambda r: (
            set(r.json()["applications_by_status"]) == statuses_expected
            and r.json()["totals"]["students"] >= 10
            and r.json()["totals"]["programs"] >= 4
            and any(item["program_code"] == "CSE2E" for item in r.json()["by_program"])
        ),
    )
    runner.check(
        "statistics require admin role",
        "GET",
        "/api/v1/admin/statistics",
        expect=403,
        op=("GET", "/api/v1/admin/statistics"),
        outcome="failure",
        error_code="forbidden",
        headers=auth(alpha["token"]),
    )
    # Rate limiting ---------------------------------------------------------
    login_ip = runner.new_ip()
    for _ in range(5):
        response = runner.request(
            "POST",
            "/api/v1/auth/login",
            ip=login_ip,
            json={
                "identifier": "e2e-rate-limit@example.com",
                "password": STUDENT_PASSWORD,
            },
        )
        if response.status_code != 401:
            raise RuntimeError(f"login rate-limit setup expected 401, got {response.status_code}")
    runner.check(
        "login rate limited after five failed attempts",
        "POST",
        "/api/v1/auth/login",
        expect=429,
        error_code="rate_limit_exceeded",
        ip=login_ip,
        json_body={
            "identifier": "e2e-rate-limit@example.com",
            "password": STUDENT_PASSWORD,
        },
        validator=lambda r: "retry-after" in r.headers,
    )

    register_ip = runner.new_ip()
    for _ in range(5):
        response = runner.request(
            "POST",
            "/api/v1/auth/register",
            ip=register_ip,
            json=alpha_payload,
        )
        if response.status_code != 409:
            raise RuntimeError(
                f"register rate-limit setup expected 409, got {response.status_code}"
            )
    runner.check(
        "registration rate limited after five attempts",
        "POST",
        "/api/v1/auth/register",
        expect=429,
        error_code="rate_limit_exceeded",
        ip=register_ip,
        json_body=alpha_payload,
    )

    setup_ip = runner.new_ip()
    setup_payload = {
        "registration_number": "REG-1999-999999",
        "setup_token": "bogus-token",
        "password": STUDENT_PASSWORD,
    }
    for _ in range(5):
        response = runner.request(
            "POST",
            "/api/v1/auth/set-password",
            ip=setup_ip,
            json=setup_payload,
        )
        if response.status_code != 400:
            raise RuntimeError(
                f"set-password rate-limit setup expected 400, got {response.status_code}"
            )
    runner.check(
        "password setup rate limited after five attempts",
        "POST",
        "/api/v1/auth/set-password",
        expect=429,
        error_code="rate_limit_exceeded",
        ip=setup_ip,
        json_body=setup_payload,
    )


def expected_operations() -> set[tuple[str, str]]:
    schema = app.openapi()
    return {
        (method.upper(), path)
        for path, operations in schema["paths"].items()
        for method in operations
        if method.lower() in HTTP_METHODS
    }


def guard_target() -> str:
    environment = (settings.environment or "").strip().lower()
    if environment in {"production", "prod"} or environment.startswith("prod"):
        raise RuntimeError("Refusing to run destructive e2e tests in production")

    url = make_url(settings.database_url)
    host = (url.host or "").lower()
    database = url.database or ""
    allow_remote = os.environ.get("E2E_ALLOW_REMOTE") == "1"
    allow_non_test = os.environ.get("E2E_ALLOW_NON_TEST_DB") == "1"
    if not allow_remote and host not in LOCAL_HOSTS:
        raise RuntimeError(
            f"Refusing to reset non-local database host '{host}'. "
            "Point DATABASE_URL at the local test database or set E2E_ALLOW_REMOTE=1."
        )
    if not allow_non_test and "test" not in database.lower():
        raise RuntimeError(
            f"Refusing to reset database '{database}' because its name lacks 'test'. "
            "Use the dedicated test database or set E2E_ALLOW_NON_TEST_DB=1."
        )
    return url.render_as_string(hide_password=True)


def reset_database() -> None:
    tables = (
        "application_history",
        "applications",
        "documents",
        "student_profiles",
        "program_criteria",
        "programs",
        "campuses",
        "password_setup_tokens",
        "refresh_tokens",
        "users",
    )
    with engine.begin() as connection:
        connection.execute(text(f"TRUNCATE TABLE {', '.join(tables)} RESTART IDENTITY CASCADE"))
        connection.execute(text("ALTER SEQUENCE registration_number_seq RESTART WITH 1"))


def bootstrap_super_admin() -> None:
    with SessionLocal() as db:
        db.add(
            User(
                full_name="E2E System Administrator",
                email=SUPER_EMAIL,
                phone=SUPER_PHONE,
                role=UserRole.SUPER_ADMIN,
                is_active=True,
                password_hash=hash_password(SUPER_PASSWORD),
            )
        )
        db.commit()


def markdown_cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def write_report(
    report_path: Path,
    runner: Runner,
    safe_database_url: str,
    expected_count: int,
    coverage_complete: bool,
    passed: int,
    total: int,
) -> None:
    lines = [
        "# End-to-End Test Results",
        "",
        f"- Run date: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
        f"- Environment: `{settings.environment}`",
        f"- Target: local test database `{safe_database_url}`",
        (
            '- Command: `DATABASE_URL="$TEST_DATABASE_URL" '
            "uv run python scripts/e2e_test.py --report TESTING.md`"
        ),
        f"- Result: **{passed}/{total} checks passed**",
        (
            "- OpenAPI coverage: "
            f"**{'all' if coverage_complete else 'incomplete'} "
            f"{expected_count} operations have both success and failure cases**"
        ),
        (
            "- All failure responses are verified to use the "
            '`{"error": {"code", "message", "details"}}` envelope.'
        ),
        (
            "- The suite resets only a local database whose name contains `test`; "
            "it refuses production and remote hosts by default."
        ),
        "",
        "| # | Case | Method | Endpoint | Expected | Actual | Result |",
        "|---:|---|---|---|---|---|---|",
    ]
    for index, result in enumerate(runner.results, start=1):
        lines.append(
            "| "
            + " | ".join(
                [
                    str(index),
                    markdown_cell(result.case),
                    markdown_cell(result.method),
                    f"`{markdown_cell(result.endpoint)}`",
                    markdown_cell(result.expected),
                    markdown_cell(result.actual),
                    "PASS" if result.passed else "FAIL",
                ]
            )
            + " |"
        )
    lines.append("")
    report_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report",
        type=Path,
        help="Optional path for a Markdown results report (e.g. TESTING.md)",
    )
    args = parser.parse_args()

    try:
        safe_database_url = guard_target()
    except RuntimeError as exc:
        print(f"E2E refused: {exc}", file=sys.stderr)
        return 2

    print(f"Running e2e tests against {safe_database_url}")
    reset_database()
    bootstrap_super_admin()

    runner = Runner()
    try:
        run_suite(runner)
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        runner.mark(
            "suite completed without unexpected errors",
            "-",
            "-",
            "no exception",
            f"{type(exc).__name__}: {exc}",
            False,
        )

    expected_ops = expected_operations()
    missing_success = sorted(expected_ops - runner.successes)
    missing_failure = sorted(expected_ops - runner.failures)
    coverage_complete = not missing_success and not missing_failure
    if missing_success:
        print(f"Missing success coverage: {missing_success}", file=sys.stderr)
    if missing_failure:
        print(f"Missing failure coverage: {missing_failure}", file=sys.stderr)
    runner.mark(
        "OpenAPI coverage: every operation has success and failure cases",
        "ALL",
        "/openapi.json",
        f"{len(expected_ops)} operations x 2 outcomes",
        (
            f"{len(runner.successes & expected_ops)} success / "
            f"{len(runner.failures & expected_ops)} failure"
        ),
        coverage_complete,
    )

    passed = sum(1 for result in runner.results if result.passed)
    total = len(runner.results)
    if args.report is not None:
        report_path = args.report
        if not report_path.is_absolute():
            report_path = Path.cwd() / report_path
        write_report(
            report_path,
            runner,
            safe_database_url,
            len(expected_ops),
            coverage_complete,
            passed,
            total,
        )
        print(f"Wrote report to {report_path}")

    print(f"E2E result: {passed}/{total} checks passed")
    print(
        "OpenAPI coverage: "
        f"{len(expected_ops)} operations, "
        f"{len(runner.successes & expected_ops)} with success, "
        f"{len(runner.failures & expected_ops)} with failure"
    )
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
