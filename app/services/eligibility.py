from datetime import UTC, date, datetime
from typing import Any

from app.models import ProgramCriteria, StudentProfile


def calculate_age(date_of_birth: date, on_date: date) -> int:
    return (
        on_date.year
        - date_of_birth.year
        - ((on_date.month, on_date.day) < (date_of_birth.month, date_of_birth.day))
    )


def evaluate_eligibility(
    profile: StudentProfile,
    criteria: ProgramCriteria,
    present_documents: set[str],
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build a JSON-serializable eligibility snapshot for a program's criteria."""
    evaluated_at = now or datetime.now(UTC)
    today = evaluated_at.date()

    checks: list[dict[str, Any]] = []

    required_average = f"{criteria.min_average_score:.2f}"
    actual_average = f"{profile.average_score:.2f}"
    average_passed = profile.average_score >= criteria.min_average_score
    checks.append(
        {
            "criterion": "min_average_score",
            "passed": average_passed,
            "required": required_average,
            "actual": actual_average,
            "message": (
                f"Average score {actual_average} meets minimum {required_average}"
                if average_passed
                else f"Average score {actual_average} is below minimum {required_average}"
            ),
        }
    )

    age = calculate_age(profile.date_of_birth, today)
    age_passed = age >= criteria.min_age and (criteria.max_age is None or age <= criteria.max_age)
    required_age: dict[str, Any] = {"min": criteria.min_age, "max": criteria.max_age}
    if criteria.max_age is None:
        age_required_text = f"at least {criteria.min_age}"
    else:
        age_required_text = f"between {criteria.min_age} and {criteria.max_age}"
    checks.append(
        {
            "criterion": "age",
            "passed": age_passed,
            "required": required_age,
            "actual": age,
            "message": (
                f"Age {age} is {age_required_text}"
                if age_passed
                else f"Age {age} is not {age_required_text}"
            ),
        }
    )

    allowed = list(criteria.allowed_combinations or [])
    allowed_upper = {combination.upper() for combination in allowed}
    combination_passed = (not allowed) or profile.combination.upper() in allowed_upper
    checks.append(
        {
            "criterion": "allowed_combinations",
            "passed": combination_passed,
            "required": allowed,
            "actual": profile.combination,
            "message": (
                "No combination restriction applies"
                if not allowed
                else (
                    f"Combination {profile.combination} is allowed"
                    if combination_passed
                    else f"Combination {profile.combination} is not in {', '.join(allowed)}"
                )
            ),
        }
    )

    completion_passed = profile.completion_year >= criteria.earliest_completion_year
    checks.append(
        {
            "criterion": "earliest_completion_year",
            "passed": completion_passed,
            "required": criteria.earliest_completion_year,
            "actual": profile.completion_year,
            "message": (
                f"Completion year {profile.completion_year} meets minimum "
                f"{criteria.earliest_completion_year}"
                if completion_passed
                else f"Completion year {profile.completion_year} is before "
                f"{criteria.earliest_completion_year}"
            ),
        }
    )

    required_documents = list(criteria.required_documents or [])
    missing_documents = [
        document for document in required_documents if document not in present_documents
    ]
    documents_passed = not missing_documents
    checks.append(
        {
            "criterion": "required_documents",
            "passed": documents_passed,
            "required": required_documents,
            "actual": sorted(present_documents),
            "missing": missing_documents,
            "message": (
                "All required documents are present"
                if documents_passed
                else f"Missing required documents: {', '.join(missing_documents)}"
            ),
        }
    )

    eligible = all(check["passed"] for check in checks)
    return {
        "eligible": eligible,
        "evaluated_at": evaluated_at.isoformat(),
        "criteria": {
            "min_average_score": required_average,
            "min_age": criteria.min_age,
            "max_age": criteria.max_age,
            "allowed_combinations": allowed,
            "earliest_completion_year": criteria.earliest_completion_year,
            "required_documents": required_documents,
        },
        "checks": checks,
    }
