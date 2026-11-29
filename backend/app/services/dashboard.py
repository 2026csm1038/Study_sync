"""Business logic for the Admin Dashboard.

The dashboard needs about a dozen independent database reads. Run one after another, each waits for the
network round trip of the one before it; here they run side by side, so the page takes about as long as
the slowest single read.
"""
from concurrent.futures import ThreadPoolExecutor
from typing import get_args

from ..repositories import dashboard as stats
from ..repositories import profiles
from ..schemas.dashboard import ActivityOut, DashboardOut
from ..schemas.submission import ExamType, SubmissionRow

EXAM_TYPES = list(get_args(ExamType))

_pool = ThreadPoolExecutor(max_workers=10, thread_name_prefix="dashboard")


def _parallel(*calls):
    """Run the callables at the same time and return their results in the same order."""
    futures = [_pool.submit(call) for call in calls]
    return [future.result() for future in futures]


def _title(row: SubmissionRow, codes: dict[str, str]) -> str:
    code = codes.get(row.course_id) if row.course_id else (row.new_course.code if row.new_course else None)
    return f"{code} {row.exam_type} {row.exam_year}" if code else row.original_filename


def _activity(limit: int) -> list[ActivityOut]:
    """Recent Activity has two tabs. Admin: what admins did (their uploads, approvals, rejections, removals,
    courses added). Student: what students and professors did (published uploads, new-course requests)."""
    uploads, requests, decisions, removals, courses = _parallel(
        lambda: stats.latest_submissions(limit),
        lambda: stats.latest_pending_requests(limit),
        lambda: stats.latest_decisions(limit),
        lambda: stats.latest_removals(limit),
        lambda: stats.latest_courses(limit),
    )

    rows = uploads + requests + decisions + removals
    person_ids = (
        [row.uploaded_by for row in rows]
        + [row.reviewed_by for row in decisions if row.reviewed_by]
        + [row.deleted_by for row in removals if row.deleted_by]
    )
    codes, people = _parallel(
        lambda: stats.course_codes([row.course_id for row in rows if row.course_id]),
        lambda: profiles.get_many(person_ids),
    )

    def name(user_id: str | None) -> str | None:
        person = people.get(user_id) if user_id else None
        return person.full_name if person else None

    def is_admin(user_id: str | None) -> bool:
        person = people.get(user_id) if user_id else None
        return bool(person and person.role == "admin")

    events: list[ActivityOut] = []
    for row in uploads:
        if not row.created_at:
            continue
        if row.reviewed_by:
            # published through a request: the student's side is the request itself, the admin's side the approval
            events.append(ActivityOut(
                id=f"{row.id}:requested", kind="requested", audience="student", at=row.created_at,
                text=f"{_title(row, codes)} submitted for approval", actor=name(row.uploaded_by),
            ))
            continue
        events.append(ActivityOut(
            id=f"{row.id}:uploaded", kind="uploaded", at=row.created_at,
            audience="admin" if is_admin(row.uploaded_by) else "student",
            text=f"{_title(row, codes)} uploaded and published", actor=name(row.uploaded_by),
        ))
    for row in requests:
        if row.created_at:
            events.append(ActivityOut(
                id=f"{row.id}:requested", kind="requested", audience="student", at=row.created_at,
                text=f"{_title(row, codes)} submitted for approval", actor=name(row.uploaded_by),
            ))
    for row in decisions:
        approved = row.status == "approved"
        events.append(ActivityOut(
            id=f"{row.id}:{row.status}", kind="approved" if approved else "rejected", audience="admin",
            at=row.reviewed_at,
            text=f"{'Approved' if approved else 'Rejected'} request: {_title(row, codes)}", actor=name(row.reviewed_by),
        ))
    for row in removals:
        events.append(ActivityOut(
            id=f"{row.id}:removed", kind="removed", audience="admin", at=row.deleted_at,
            text=f"Removed {_title(row, codes)}", actor=name(row.deleted_by),
        ))
    for course in courses:
        if course.created_at:
            events.append(ActivityOut(
                id=f"{course.id}:course_added", kind="course_added", audience="admin", at=course.created_at,
                text=f"New course added: {course.course_code}",
            ))
    events.sort(key=lambda event: event.at, reverse=True)

    # keep the newest `limit` of EACH tab, so a busy student tab cannot push the admin tab out
    kept: list[ActivityOut] = []
    for audience in ("admin", "student"):
        kept += [e for e in events if e.audience == audience][:limit]
    kept.sort(key=lambda event: event.at, reverse=True)
    return kept


def build(activity_limit: int = 20) -> DashboardOut:
    # start every count first, then build the activity list while they run
    students = _pool.submit(stats.count_students)
    total_courses = _pool.submit(stats.count_courses)
    type_counts = {t: _pool.submit(stats.count_approved_of_type, t) for t in EXAM_TYPES}
    activity = _activity(activity_limit)
    by_type = {t: future.result() for t, future in type_counts.items()}
    return DashboardOut(
        total_students=students.result(),
        total_courses=total_courses.result(),
        total_resources=sum(by_type.values()),
        resources_by_type=by_type,
        recent_activity=activity,
    )
