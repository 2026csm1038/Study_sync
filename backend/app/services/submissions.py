"""Direct student PDF upload to Google Drive and resource metadata persistence."""
import hashlib
import re
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from pypdf import PdfReader

from ..deps import CurrentUser
from ..exceptions import BadRequest, Conflict, PayloadTooLarge, UnsupportedMediaType
from ..repositories import courses, departments, submissions
from ..schemas.course import CourseOut
from ..schemas.department import DepartmentOut
from ..schemas.submission import NewCourse, SubmissionCreate, SubmissionInsert, SubmissionOut, SubmissionRow
from . import catalog, google_drive, storage

MAX_BYTES = 10 * 1024 * 1024  # 10 MB; keep in sync with both upload UIs


def read_pdf(file: UploadFile) -> bytes:
    """Read and validate a non-empty, readable PDF up to 10 MB before sending it to Drive."""
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise PayloadTooLarge("The file is larger than 10 MB.")
    if not content:
        raise BadRequest("The PDF is empty.")

    name = (file.filename or "").lower()
    looks_like_pdf = content.startswith(b"%PDF-") and (
        file.content_type in ("application/pdf", "application/x-pdf") or name.endswith(".pdf")
    )
    if not looks_like_pdf:
        raise UnsupportedMediaType("Only PDF files are allowed.")
    try:
        if len(PdfReader(BytesIO(content)).pages) < 1:
            raise ValueError("no pages")
    except Exception as exc:
        raise UnsupportedMediaType("This PDF can't be read. It may be damaged or password-protected.") from exc
    return content


def _safe_filename(raw: str | None) -> str:
    name = Path((raw or "paper.pdf").replace("\\", "/")).name
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip() or "paper.pdf"
    if not name.lower().endswith(".pdf"):
        name += ".pdf"
    return name[:255]


def _label(course: CourseOut, exam_type: str, exam_year: int) -> str:
    return f"{course.course_code} · {exam_type} {exam_year}"


def _duplicate_reason(
    course: CourseOut | None,
    exam_type: str,
    exam_year: int,
    sha256: str,
    new_course_code: str | None = None,
) -> str | None:
    """Why this upload is a duplicate, or None if it is fine."""
    # Midsem and Endsem: only one paper per course, year and exam type. A brand-new course
    # has no papers yet, so there is nothing to compare with.
    if course is not None and exam_type in ("Midsem", "Endsem"):
        if submissions.find_live_by_metadata(str(course.id), exam_year, exam_type):
            label = _label(course, exam_type, exam_year)
            return f"A paper for {label} is already available on StudySync."

    # A request for a not-yet-existing course may already be waiting for the same paper.
    if course is None and new_course_code and exam_type in ("Midsem", "Endsem"):
        for waiting in submissions.list_pending_new_course(new_course_code):
            if waiting.exam_year == exam_year and waiting.exam_type == exam_type:
                return f"A request for {new_course_code} · {exam_type} {exam_year} is already waiting for admin approval."

    # Any exam type: the exact same PDF can't be uploaded twice, whatever details it comes with.
    if submissions.find_live_by_hash(sha256):
        return "This exact PDF has already been uploaded to StudySync."

    return None


def _undo_catalog(course: CourseOut | None, created_course: bool, dept: DepartmentOut | None) -> None:
    """Remove a course/department that an approval created, if the approval then failed.
    Best effort: if somebody else has started using them meanwhile, the delete is refused and they stay."""
    try:
        if created_course and course:
            courses.delete_course(course.id)
        if dept:
            departments.delete(dept.id)
    except Exception:
        pass


def submit_paper(user: CurrentUser, data: SubmissionCreate, file: UploadFile) -> SubmissionOut:
    """Two routes, depending on whether the course already exists:

    existing course  -> straight to the shared Google Drive and published at once (status 'approved')
    new course/dept + professor -> create the course/department immediately, then publish the PDF
    new course/dept + student   -> store the PDF temporarily and send a pending request for admin review
    """
    content = read_pdf(file)

    course = courses.get_course(data.course_id) if data.course_id else courses.find_by_code(data.course_code)
    created_course = False
    created_department = None

    # Professors can add a missing course directly. Students still create a review request.
    if course is None and user.role == "professor":
        if not data.course_code or not data.course_name or not data.department or not data.semester:
            raise BadRequest("Course code, course name, department and semester are required for a new course.")
        course, created_course, created_department = catalog.get_or_create_course(
            code=data.course_code,
            name=data.course_name,
            department=data.department,
            semester=data.semester,
        )

    if course is not None and not course.is_active:
        _undo_catalog(course, created_course, created_department)
        raise BadRequest("This course is not accepting uploads.")

    sha256 = hashlib.sha256(content).hexdigest()
    reason = _duplicate_reason(course, data.exam_type, data.exam_year, sha256, data.course_code)
    if reason:
        _undo_catalog(course, created_course, created_department)
        raise Conflict(reason)

    filename = _safe_filename(file.filename)
    if course is None:
        return _submit_for_review(user, data, content, filename, sha256)

    drive_name = f"{course.course_code} · {data.exam_type} {data.exam_year} - {filename}"
    try:
        uploaded = google_drive.upload_pdf_bytes_to_shared_drive(content, drive_name)
    except Exception:
        _undo_catalog(course, created_course, created_department)
        raise
    drive_file_id = uploaded["file_id"]
    try:
        row = submissions.create(SubmissionInsert(
            course_id=course.id,
            exam_year=data.exam_year,
            exam_type=data.exam_type,
            tags=data.tags,
            original_filename=filename,
            storage_path=None,
            file_size_bytes=len(content),
            file_sha256=sha256,
            uploaded_by=user.id,
            status="approved",
            drive_file_id=drive_file_id,
        ))
    except submissions.DuplicateSubmission as exc:
        google_drive.delete_file_from_shared_drive(drive_file_id)
        _undo_catalog(course, created_course, created_department)
        raise Conflict(_duplicate_reason(course, data.exam_type, data.exam_year, sha256, data.course_code) or
                       "This paper was just uploaded by someone else.") from exc
    except Exception:
        # Compensate for a successful Drive upload if saving the details fails.
        google_drive.delete_file_from_shared_drive(drive_file_id)
        _undo_catalog(course, created_course, created_department)
        raise

    return to_out(row)


def _submit_for_review(user: CurrentUser, data: SubmissionCreate, content: bytes, filename: str, sha256: str) -> SubmissionOut:
    """Park the PDF in temporary storage and create a pending request for a new course/department."""
    path = f"{user.id}/{uuid4()}.pdf"
    storage.upload_pdf(path, content)
    try:
        row = submissions.create(SubmissionInsert(
            course_id=None,
            new_course=NewCourse(code=data.course_code, name=data.course_name,
                                 department=data.department, semester=data.semester),
            exam_year=data.exam_year,
            exam_type=data.exam_type,
            tags=data.tags,
            original_filename=filename,
            storage_path=path,
            file_size_bytes=len(content),
            file_sha256=sha256,
            uploaded_by=user.id,
            status="pending",
            drive_file_id=None,
        ))
    except submissions.DuplicateSubmission as exc:
        storage.delete_file(path)
        raise Conflict("This exact PDF has already been uploaded to StudySync.") from exc
    except Exception:
        storage.delete_file(path)
        raise
    return to_out(row)


def to_out(row: SubmissionRow) -> SubmissionOut:
    return SubmissionOut(**row.model_dump(include=set(SubmissionOut.model_fields)))