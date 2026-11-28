"""Recent Activity is split into an admin tab and a student tab; Quiz is an upload category."""
from .conftest import ADMIN, STUDENT, as_user
from .test_review import admin_post, new_request, remove
from .test_submissions import make_pdf, upload


def dashboard(env):
    r = env.client.get("/api/admin/dashboard", headers=as_user(env, ADMIN))
    assert r.status_code == 200, r.text
    return r.json()


def lines(data, audience):
    return [(a["kind"], a["text"]) for a in data["recent_activity"] if a["audience"] == audience]


def stamp(env):
    """The fake database leaves timestamps empty; give every row one so it shows up."""
    for i, row in enumerate(env.db["resource_submissions"]):
        row["created_at"] = row["created_at"] or f"2026-11-0{i + 1}T10:00:00+00:00"
        if row["status"] in ("approved", "rejected") and row.get("reviewed_by"):
            row["reviewed_at"] = "2026-11-09T10:00:00+00:00"
        if row["status"] == "deleted":
            row["deleted_at"] = "2026-11-10T10:00:00+00:00"


def test_student_upload_is_student_activity_and_admin_upload_is_admin_activity(env):
    upload(env, user=STUDENT, year="2024")
    assert upload(env, user=ADMIN, year="2025", exam="Endsem", content=make_pdf("b")).status_code == 201
    stamp(env)
    data = dashboard(env)
    assert ("uploaded", "CSE201 Midsem 2024 uploaded and published") in lines(data, "student")
    assert ("uploaded", "CSE201 Endsem 2025 uploaded and published") in lines(data, "admin")
    assert all(a["actor"] for a in data["recent_activity"] if a["kind"] == "uploaded")


def test_courses_added_are_admin_activity(env):
    data = dashboard(env)
    assert ("course_added", "New course added: CSE201") in lines(data, "admin")
    assert not [k for k, _ in lines(data, "student") if k == "course_added"]


def test_pending_request_shows_for_students_and_the_decision_for_admins(env):
    new_request(env)
    stamp(env)
    assert ("requested", "CSE301 Midsem 2025 submitted for approval") in lines(dashboard(env), "student")

    admin_post(env, f"/api/admin/submissions/{env.db['resource_submissions'][0]['id']}/approve")
    stamp(env)
    data = dashboard(env)
    assert ("approved", "Approved request: CSE301 Midsem 2025") in lines(data, "admin")
    # the student still sees their request, and it is not duplicated as a plain upload
    student = lines(data, "student")
    assert student.count(("requested", "CSE301 Midsem 2025 submitted for approval")) == 1
    assert not [k for k, _ in student if k == "uploaded"]


def test_rejection_and_removal_are_admin_activity(env):
    sid = new_request(env)
    admin_post(env, f"/api/admin/submissions/{sid}/reject", json={"reason": "Not ours"})
    upload(env, year="2023")
    rid = [r["id"] for r in env.db["resource_submissions"] if r["status"] == "approved"][0]
    remove(env, rid)
    stamp(env)
    admin_lines = lines(dashboard(env), "admin")
    assert ("rejected", "Rejected request: CSE301 Midsem 2025") in admin_lines
    assert ("removed", "Removed CSE201 Midsem 2023") in admin_lines


def test_direct_uploads_are_not_counted_as_decisions(env):
    upload(env)
    stamp(env)
    assert not [k for k, _ in lines(dashboard(env), "admin") if k in ("approved", "rejected")]


# ------------------------------------------------------------------ quizzes ---

def test_quiz_can_be_uploaded_and_counts_on_the_dashboard(env):
    r = upload(env, exam="Quiz")
    assert r.status_code == 201 and r.json()["exam_type"] == "Quiz"
    assert env.drive_upload.call_args.args[1] == "CSE201 · Quiz 2025 - paper.pdf"
    data = dashboard(env)
    assert data["resources_by_type"]["Quiz"] == 1 and data["total_resources"] == 1


def test_several_quizzes_for_one_course_and_year_are_allowed(env):
    assert upload(env, exam="Quiz", content=make_pdf("q1")).status_code == 201
    assert upload(env, exam="Quiz", content=make_pdf("q2")).status_code == 201


def test_quiz_filter_and_unknown_type_rejected(env):
    upload(env, exam="Quiz")
    ok = env.client.get("/api/resources?exam_type=Quiz", headers=as_user(env, STUDENT))
    assert ok.status_code == 200 and len(ok.json()) == 1
    assert upload(env, exam="Pop Quiz").status_code == 422
