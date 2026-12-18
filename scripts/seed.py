#!/usr/bin/env python
"""Seed idempotent development/test data. Refuses to run in production.

Creates: 1 super_admin, 2 admins, 3 campuses, 6 programs with criteria and
20 students with complete profiles, documents, and applications covering every
status (draft, submitted, under_review, approved, rejected, withdrawn).
"""

import re
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.models import (  # noqa: E402
    Application,
    ApplicationHistory,
    ApplicationStatus,
    Campus,
    Document,
    DocumentType,
    Program,
    ProgramCriteria,
    StudentProfile,
    User,
    UserRole,
)
from app.services.auth import next_registration_number  # noqa: E402
from app.services.eligibility import evaluate_eligibility  # noqa: E402
from app.services.passwords import (  # noqa: E402
    hash_password,
    validate_password_policy,
    verify_password,
)


class SeedError(Exception):
    pass


CAMPUSES = (
    ("KGL", "Kigali Main Campus", "Kigali"),
    ("HUY", "Huye Campus", "Huye"),
    ("MUS", "Musanze Campus", "Musanze"),
)

PROGRAMS = (
    {
        "code": "CS",
        "name": "Computer Science",
        "campus_code": "KGL",
        "capacity": 50,
        "criteria": {
            "min_average_score": Decimal("65.00"),
            "min_age": 16,
            "max_age": 25,
            "allowed_combinations": ["PCM", "MPC", "PCB"],
            "earliest_completion_year": 2020,
            "required_documents": ["national_id", "transcript"],
        },
    },
    {
        "code": "EE",
        "name": "Electrical Engineering",
        "campus_code": "KGL",
        "capacity": 40,
        "criteria": {
            "min_average_score": Decimal("60.00"),
            "min_age": 16,
            "max_age": 28,
            "allowed_combinations": ["PCM", "MPC", "MEG"],
            "earliest_completion_year": 2019,
            "required_documents": ["national_id", "transcript", "certificate"],
        },
    },
    {
        "code": "NUR",
        "name": "Nursing",
        "campus_code": "HUY",
        "capacity": 60,
        "criteria": {
            "min_average_score": Decimal("60.00"),
            "min_age": 17,
            "max_age": 30,
            "allowed_combinations": ["PCB", "BCP", "MCB"],
            "earliest_completion_year": 2018,
            "required_documents": ["national_id", "transcript", "certificate"],
        },
    },
    {
        "code": "AGR",
        "name": "Agronomy",
        "campus_code": "HUY",
        "capacity": 45,
        "criteria": {
            "min_average_score": Decimal("55.00"),
            "min_age": 16,
            "max_age": 35,
            "allowed_combinations": ["PCB", "MCB", "HEG"],
            "earliest_completion_year": 2015,
            "required_documents": ["national_id", "transcript"],
        },
    },
    {
        "code": "TTM",
        "name": "Tourism Management",
        "campus_code": "MUS",
        "capacity": 35,
        "criteria": {
            "min_average_score": Decimal("50.00"),
            "min_age": 16,
            "max_age": 35,
            "allowed_combinations": ["HEG", "HGL", "HEL"],
            "earliest_completion_year": 2015,
            "required_documents": ["national_id", "transcript"],
        },
    },
    {
        "code": "CIV",
        "name": "Civil Engineering",
        "campus_code": "MUS",
        "capacity": 30,
        "criteria": {
            "min_average_score": Decimal("58.00"),
            "min_age": 16,
            "max_age": 30,
            "allowed_combinations": ["PCM", "MPC", "MEG"],
            "earliest_completion_year": 2018,
            "required_documents": ["national_id", "transcript", "certificate"],
        },
    },
)

STUDENT_NAMES = (
    "Alice Mukamana",
    "Bob Niyonzima",
    "Chantal Uwase",
    "David Habimana",
    "Eric Nshimiyimana",
    "Faith Ingabire",
    "Gilbert Mugisha",
    "Hope Umutoni",
    "Innocent Bizimana",
    "Josiane Nyiraneza",
    "Kevin Tuyisenge",
    "Liliane Mutesi",
    "Moses Ndayisaba",
    "Nadine Iradukunda",
    "Olivier Rukundo",
    "Peace Uwimana",
    "Queen Imanizabayo",
    "Samuel Hakizimana",
    "Solange Uwizeye",
    "Thierry Manzi",
)

DISTRICTS = ("Gasabo", "Kicukiro", "Nyarugenge", "Huye", "Musanze", "Muhanga")
COMBINATIONS = ("PCM", "PCB", "HEG", "MEG", "HGL", "MCB")
SEED_PDF = b"%PDF-1.4\n% seed document\n%%EOF\n"


def derive_email(base: str, index: int) -> str:
    if index == 1:
        return base
    local, sep, domain = base.partition("@")
    match = re.search(r"(\d+)$", local)
    new_local = local[: match.start()] + str(index) if match else f"{local}{index}"
    return f"{new_local}{sep}{domain}"


def derive_second_admin_email(base: str) -> str:
    local, sep, domain = base.partition("@")
    match = re.search(r"(\d+)$", local)
    if match:
        new_local = local[: match.start()] + str(int(match.group(1)) + 1)
    else:
        new_local = f"{local}2"
    return f"{new_local}{sep}{domain}"


def seed_status(index: int) -> ApplicationStatus:
    if index <= 4:
        return ApplicationStatus.DRAFT
    if index <= 8:
        return ApplicationStatus.SUBMITTED
    if index <= 12:
        return ApplicationStatus.UNDER_REVIEW
    if index <= 16:
        return ApplicationStatus.APPROVED
    if index <= 19:
        return ApplicationStatus.REJECTED
    return ApplicationStatus.WITHDRAWN


def require_seed_password(name: str, value: str | None) -> str:
    if not value:
        raise SeedError(f"{name} is required to run the seed script")
    try:
        validate_password_policy(value)
    except ValueError as exc:
        raise SeedError(f"{name} violates the password policy: {exc}") from exc
    return value


def check_phone(db: Session, phone: str, user_id=None) -> None:
    existing = db.scalar(select(User).where(User.phone == phone))
    if existing is not None and existing.id != user_id:
        raise SeedError(f"Phone number {phone} already belongs to another user")


def upsert_user(
    db: Session,
    *,
    email: str,
    full_name: str,
    phone: str,
    role: UserRole,
    password: str,
    registration_number: str | None = None,
) -> tuple[User, bool]:
    user = db.scalar(select(User).where(User.email == email))
    if user is not None:
        if user.role != role:
            raise SeedError(f"User {email} already exists with role {user.role.value}")
        check_phone(db, phone, user.id)
        user.full_name = full_name
        user.phone = phone
        user.is_active = True
        if user.password_hash is None or not verify_password(password, user.password_hash):
            user.password_hash = hash_password(password)
        return user, False

    check_phone(db, phone)
    user = User(
        email=email,
        full_name=full_name,
        phone=phone,
        role=role,
        is_active=True,
        password_hash=hash_password(password),
    )
    if role == UserRole.STUDENT:
        user.registration_number = registration_number or next_registration_number(db)
    db.add(user)
    db.flush()
    return user, True


def ensure_super_admin(db: Session) -> tuple[User, bool]:
    existing = db.scalar(
        select(User).where(User.role == UserRole.SUPER_ADMIN).order_by(User.created_at).limit(1)
    )
    if existing is not None:
        return existing, False

    email = (settings.super_admin_email or "").strip().lower()
    password = require_seed_password("SUPER_ADMIN_PASSWORD", settings.super_admin_password)
    phone = (settings.super_admin_phone or "").strip()
    if not email or not phone:
        raise SeedError(
            "SUPER_ADMIN_EMAIL and SUPER_ADMIN_PHONE are required to create super_admin"
        )
    full_name = (settings.super_admin_full_name or "System Administrator").strip()
    user, created = upsert_user(
        db,
        email=email,
        full_name=full_name,
        phone=phone,
        role=UserRole.SUPER_ADMIN,
        password=password,
    )
    return user, created


def ensure_campuses(db: Session) -> dict[str, Campus]:
    result: dict[str, Campus] = {}
    for code, name, district in CAMPUSES:
        campus = db.scalar(select(Campus).where(Campus.code == code))
        if campus is None:
            name_owner = db.scalar(select(Campus).where(Campus.name == name))
            if name_owner is not None:
                raise SeedError(f"Campus name '{name}' is already used by code {name_owner.code}")
            campus = Campus(code=code, name=name, district=district, is_active=True)
            db.add(campus)
            db.flush()
        else:
            campus.name = name
            campus.district = district
            campus.is_active = True
        result[code] = campus
    return result


def ensure_programs(
    db: Session, campuses: dict[str, Campus]
) -> tuple[dict[str, Program], dict[str, ProgramCriteria], datetime, datetime]:
    now = datetime.now(UTC)
    opens_at = datetime(now.year, 1, 1, tzinfo=UTC)
    closes_at = datetime(now.year + 2, 1, 1, tzinfo=UTC)

    programs: dict[str, Program] = {}
    criteria_map: dict[str, ProgramCriteria] = {}
    for definition in PROGRAMS:
        campus = campuses[definition["campus_code"]]
        program = db.scalar(select(Program).where(Program.code == definition["code"]))
        if program is None:
            program = Program(
                campus_id=campus.id,
                name=definition["name"],
                code=definition["code"],
                capacity=definition["capacity"],
                application_opens_at=opens_at,
                application_closes_at=closes_at,
                is_active=True,
            )
            db.add(program)
            db.flush()
        else:
            program.campus_id = campus.id
            program.name = definition["name"]
            program.capacity = definition["capacity"]
            program.application_opens_at = opens_at
            program.application_closes_at = closes_at
            program.is_active = True

        criteria_values = definition["criteria"]
        criteria = db.scalar(
            select(ProgramCriteria).where(ProgramCriteria.program_id == program.id)
        )
        if criteria is None:
            criteria = ProgramCriteria(program_id=program.id)
            db.add(criteria)
        for field, value in criteria_values.items():
            setattr(criteria, field, list(value) if isinstance(value, list) else value)
        db.flush()

        programs[definition["code"]] = program
        criteria_map[definition["code"]] = criteria
    return programs, criteria_map, opens_at, closes_at


def ensure_students(
    db: Session,
    student_password: str,
) -> tuple[list[User], dict, set[str]]:
    students: list[User] = []
    profiles: dict = {}
    document_types: dict = {}

    for index in range(1, 21):
        email = derive_email(settings.seed_student_email or "", index)
        user, _ = upsert_user(
            db,
            email=email,
            full_name=STUDENT_NAMES[index - 1],
            phone=f"+250781{index:06d}",
            role=UserRole.STUDENT,
            password=student_password,
        )
        students.append(user)

        national_id = f"SEED-NID-{index:03d}"
        nid_owner = db.scalar(
            select(StudentProfile).where(StudentProfile.national_id == national_id)
        )
        if nid_owner is not None and nid_owner.user_id != user.id:
            raise SeedError(f"National ID {national_id} already belongs to another user")

        values = {
            "date_of_birth": date(
                2000 + (index % 6), ((index * 3) % 12) + 1, ((index * 5) % 27) + 1
            ),
            "gender": "female" if index % 2 else "male",
            "national_id": national_id,
            "district": DISTRICTS[(index - 1) % len(DISTRICTS)],
            "address": f"Seed Address {index}",
            "previous_school": f"Seed Secondary School {((index - 1) % 5) + 1}",
            "completion_year": 2020 + (index % 6),
            "average_score": Decimal(str(60 + (index * 7) % 31)),
            "combination": COMBINATIONS[(index - 1) % len(COMBINATIONS)],
        }
        profile = db.scalar(select(StudentProfile).where(StudentProfile.user_id == user.id))
        if profile is None:
            profile = StudentProfile(user_id=user.id, **values)
            db.add(profile)
        else:
            for field, value in values.items():
                setattr(profile, field, value)
        db.flush()
        profiles[user.id] = profile

        existing_types = set(
            db.scalars(select(Document.type).where(Document.student_id == user.id)).all()
        )
        document_types[user.id] = existing_types

    return students, profiles, document_types


def ensure_documents_and_applications(
    db: Session,
    *,
    students: list[User],
    profiles: dict,
    existing_document_types: dict,
    programs: dict[str, Program],
    criteria_map: dict[str, ProgramCriteria],
    admin_id,
    academic_year: str,
) -> tuple[int, int]:
    program_codes = [definition["code"] for definition in PROGRAMS]
    now = datetime.now(UTC)
    documents_added = 0
    applications_added = 0

    for index, user in enumerate(students, start=1):
        program_code = program_codes[(index - 1) % len(program_codes)]
        program = programs[program_code]
        criteria = criteria_map[program_code]
        profile = profiles[user.id]

        present_types = set(existing_document_types.get(user.id, set()))
        for doc_value in criteria.required_documents or []:
            document_type = DocumentType(doc_value)
            if document_type in present_types:
                continue
            db.add(
                Document(
                    student_id=user.id,
                    type=document_type,
                    file_name=f"{doc_value}-{index}.pdf",
                    content_type="application/pdf",
                    size=len(SEED_PDF),
                    data=SEED_PDF,
                )
            )
            present_types.add(document_type)
            documents_added += 1
        db.flush()

        existing_application = db.scalar(
            select(Application.id).where(
                Application.student_id == user.id,
                Application.academic_year == academic_year,
            )
        )
        if existing_application is not None:
            continue

        status = seed_status(index)
        created_at = now - timedelta(days=31 - index)
        submitted_at = created_at + timedelta(days=1, hours=2)
        review_at = submitted_at + timedelta(hours=5)
        decision_at = review_at + timedelta(hours=4)

        snapshot = None
        if status != ApplicationStatus.DRAFT:
            snapshot = evaluate_eligibility(
                profile,
                criteria,
                {doc.value for doc in present_types},
                now=submitted_at,
            )

        decision_reason = None
        if status == ApplicationStatus.APPROVED:
            if snapshot is not None and not snapshot["eligible"]:
                decision_reason = "Seeded eligibility override"
        elif status == ApplicationStatus.REJECTED:
            decision_reason = "Application does not meet admission requirements"

        if status == ApplicationStatus.DRAFT:
            updated_at = created_at
        elif status == ApplicationStatus.SUBMITTED:
            updated_at = submitted_at
        elif status == ApplicationStatus.UNDER_REVIEW:
            updated_at = review_at
        else:
            updated_at = decision_at

        is_decided = status in (ApplicationStatus.APPROVED, ApplicationStatus.REJECTED)
        application = Application(
            student_id=user.id,
            program_id=program.id,
            academic_year=academic_year,
            status=status,
            eligibility_result=snapshot,
            reviewed_by=admin_id if is_decided else None,
            reviewed_at=decision_at if is_decided else None,
            decision_reason=decision_reason,
            created_at=created_at,
            updated_at=updated_at,
        )
        db.add(application)
        db.flush()
        applications_added += 1

        def add_event(
            from_status: ApplicationStatus | None,
            to_status: ApplicationStatus,
            actor_id,
            note: str,
            timestamp: datetime,
        ) -> None:
            db.add(
                ApplicationHistory(
                    application_id=application.id,
                    from_status=from_status,
                    to_status=to_status,
                    changed_by=actor_id,
                    note=note,
                    created_at=timestamp,
                    updated_at=timestamp,
                )
            )

        add_event(None, ApplicationStatus.DRAFT, user.id, "Application created", created_at)
        if status != ApplicationStatus.DRAFT:
            add_event(
                ApplicationStatus.DRAFT,
                ApplicationStatus.SUBMITTED,
                user.id,
                "Application submitted",
                submitted_at,
            )
        if status in (
            ApplicationStatus.UNDER_REVIEW,
            ApplicationStatus.APPROVED,
            ApplicationStatus.REJECTED,
        ):
            add_event(
                ApplicationStatus.SUBMITTED,
                ApplicationStatus.UNDER_REVIEW,
                admin_id,
                "Review started",
                review_at,
            )
        if status == ApplicationStatus.APPROVED:
            note = (
                f"Application approved with eligibility override: {decision_reason}"
                if decision_reason
                else "Application approved"
            )
            add_event(
                ApplicationStatus.UNDER_REVIEW,
                ApplicationStatus.APPROVED,
                admin_id,
                note,
                decision_at,
            )
        elif status == ApplicationStatus.REJECTED:
            add_event(
                ApplicationStatus.UNDER_REVIEW,
                ApplicationStatus.REJECTED,
                admin_id,
                f"Application rejected: {decision_reason}",
                decision_at,
            )
        elif status == ApplicationStatus.WITHDRAWN:
            add_event(
                ApplicationStatus.SUBMITTED,
                ApplicationStatus.WITHDRAWN,
                user.id,
                "Application withdrawn by student",
                review_at,
            )

    return documents_added, applications_added


def seed_database(db: Session) -> dict[str, int]:
    environment = (settings.environment or "").strip().lower()
    if environment in {"production", "prod"} or environment.startswith("prod"):
        raise SeedError("Refusing to seed data when ENVIRONMENT is production")

    if not settings.seed_admin_email or not settings.seed_student_email:
        raise SeedError("SEED_ADMIN_EMAIL and SEED_STUDENT_EMAIL must be set")

    admin_password = require_seed_password("SEED_ADMIN_PASSWORD", settings.seed_admin_password)
    student_password = require_seed_password(
        "SEED_STUDENT_PASSWORD", settings.seed_student_password
    )
    admin1_email = settings.seed_admin_email.strip().lower()
    admin2_email = (
        settings.seed_admin2_email.strip().lower()
        if settings.seed_admin2_email
        else derive_second_admin_email(admin1_email)
    )
    admin2_password = (
        require_seed_password("SEED_ADMIN2_PASSWORD", settings.seed_admin2_password)
        if settings.seed_admin2_password
        else admin_password
    )
    student_base_email = settings.seed_student_email.strip().lower()

    stats = {"added": 0}

    _, super_created = ensure_super_admin(db)
    stats["added"] += int(super_created)

    admin1, admin1_created = upsert_user(
        db,
        email=admin1_email,
        full_name="Admissions Admin One",
        phone="+250780000001",
        role=UserRole.ADMIN,
        password=admin_password,
    )
    admin2, admin2_created = upsert_user(
        db,
        email=admin2_email,
        full_name="Admissions Admin Two",
        phone="+250780000002",
        role=UserRole.ADMIN,
        password=admin2_password,
    )
    admins_added = int(admin1_created) + int(admin2_created)

    existing_campuses = db.scalar(select(Campus.id).limit(1))
    campuses = ensure_campuses(db)
    campuses_added = 0 if existing_campuses is not None else len(campuses)

    existing_programs = db.scalar(select(Program.id).limit(1))
    programs, criteria_map, _, _ = ensure_programs(db, campuses)
    programs_added = 0 if existing_programs is not None else len(programs)

    existing_students = len(
        db.scalars(
            select(User.id).where(
                User.role == UserRole.STUDENT,
                User.email.in_([derive_email(student_base_email, index) for index in range(1, 21)]),
            )
        ).all()
    )
    students, profiles, document_types = ensure_students(db, student_password)
    students_added = len(students) - existing_students

    academic_year = f"{datetime.now(UTC).year}/{datetime.now(UTC).year + 1}"
    documents_added, applications_added = ensure_documents_and_applications(
        db,
        students=students,
        profiles=profiles,
        existing_document_types=document_types,
        programs=programs,
        criteria_map=criteria_map,
        admin_id=admin1.id,
        academic_year=academic_year,
    )

    db.commit()

    return {
        "super_admins": db.scalar(select(User.id).where(User.role == UserRole.SUPER_ADMIN).limit(1))
        is not None,
        "admins_added": admins_added,
        "campuses_added": campuses_added,
        "programs_added": programs_added,
        "students_added": students_added,
        "documents_added": documents_added,
        "applications_added": applications_added,
    }


def main() -> int:
    try:
        with SessionLocal() as db:
            stats = seed_database(db)
    except SeedError as exc:
        print(f"Seed refused/failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # pragma: no cover - defensive top-level handler
        print(f"Seed failed: {exc}", file=sys.stderr)
        return 1

    print(
        "Seed complete: "
        f"super_admin={'present' if stats['super_admins'] else 'missing'}, "
        f"admins_added={stats['admins_added']}, "
        f"campuses_added={stats['campuses_added']}, "
        f"programs_added={stats['programs_added']}, "
        f"students_added={stats['students_added']}, "
        f"documents_added={stats['documents_added']}, "
        f"applications_added={stats['applications_added']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
