from fpdf import FPDF

from app.core.config import settings
from app.models import Application


def _safe(value: object) -> str:
    """Keep generated PDF text within the core fonts' Latin-1 range."""
    return str(value).encode("latin-1", "replace").decode("latin-1")


def generate_admission_letter(application: Application) -> bytes:
    student = application.student
    program = application.program
    campus = program.campus

    institution = _safe(settings.admission_letter_institution_name)
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=20)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    pdf.cell(0, 10, institution, new_x="LMARGIN", new_y="NEXT", align="C")
    address = _safe(settings.admission_letter_institution_address)
    if address:
        pdf.set_font("Helvetica", size=10)
        pdf.cell(0, 6, address, new_x="LMARGIN", new_y="NEXT", align="C")

    pdf.ln(6)
    pdf.set_font("Helvetica", "B", 14)
    pdf.cell(0, 10, "ADMISSION LETTER", new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(4)

    decided_at = application.reviewed_at or application.updated_at
    pdf.set_font("Helvetica", size=11)
    pdf.cell(0, 6, f"Date: {decided_at.date().isoformat()}", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, f"Application ID: {application.id}", new_x="LMARGIN", new_y="NEXT")
    registration_number = _safe(student.registration_number or "N/A")
    pdf.cell(
        0,
        6,
        f"Registration Number: {registration_number}",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(4)

    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 8, f"Dear {_safe(student.full_name)},", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=11)
    body = (
        f"Congratulations! On behalf of {institution}, we are pleased to offer you admission to "
        f"{_safe(program.name)} ({_safe(program.code)}) at {_safe(campus.name)} Campus in "
        f"{_safe(campus.district)} for the {_safe(application.academic_year)} academic year."
    )
    pdf.multi_cell(0, 7, body)
    pdf.ln(3)

    details = (
        ("Student name", _safe(student.full_name)),
        ("Email", _safe(student.email)),
        ("Program", _safe(program.name)),
        ("Campus", _safe(campus.name)),
        ("Academic year", _safe(application.academic_year)),
    )
    for label, value in details:
        pdf.cell(45, 7, f"{label}:")
        pdf.cell(0, 7, value, new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.multi_cell(
        0,
        7,
        "Please keep this letter for your records. We look forward to welcoming you to campus.",
    )
    pdf.ln(8)
    pdf.cell(0, 6, "Sincerely,", new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, "Office of Admissions", new_x="LMARGIN", new_y="NEXT")
    return bytes(pdf.output())
