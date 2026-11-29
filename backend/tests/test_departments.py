"""Admin add / edit / delete of departments (Manage Courses > Departments)."""
from postgrest.exceptions import APIError

from .conftest import ADMIN, DEPT_CSE, DEPT_MATH, STUDENT, as_user

GHOST = "00000000-0000-4000-8000-000000000000"


def admin_h(env):
    return as_user(env, ADMIN)


def names(env):
    return sorted(d["name"] for d in env.db["departments"])


def test_everyone_logged_in_can_list_but_only_admin_can_see_counts(env):
    assert env.client.get("/api/departments", headers=as_user(env, STUDENT)).status_code == 200
    assert env.client.get("/api/departments/admin/overview", headers=as_user(env, STUDENT)).status_code == 403
    assert env.client.get("/api/departments/admin/overview").status_code in (401, 403)


def test_overview_counts_courses_and_flags_deletable(env):
    r = env.client.get("/api/departments/admin/overview", headers=admin_h(env))
    assert r.status_code == 200
    by_id = {d["id"]: d for d in r.json()}
    cse_courses = len([c for c in env.db["courses"] if c["department_id"] == DEPT_CSE])
    assert by_id[DEPT_CSE]["course_count"] == cse_courses and by_id[DEPT_CSE]["can_delete"] == (cse_courses == 0)


def test_add_department_cleans_up_name_and_code(env):
    r = env.client.post("/api/departments", json={"name": "  Physics   and Astronomy ", "code": " phy "}, headers=admin_h(env))
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["name"], body["code"], body["course_count"], body["can_delete"]) == ("Physics and Astronomy", "PHY", 0, True)
    assert "Physics and Astronomy" in names(env)


def test_add_without_a_code_makes_one_from_the_name(env):
    r = env.client.post("/api/departments", json={"name": "Chemical Engineering"}, headers=admin_h(env))
    assert r.status_code == 201 and r.json()["code"] == "CE"


def test_add_rejects_duplicate_name_ignoring_case(env):
    existing = env.db["departments"][0]["name"]
    r = env.client.post("/api/departments", json={"name": existing.upper(), "code": "ZZZ"}, headers=admin_h(env))
    assert r.status_code == 409 and "name already exists" in r.json()["detail"]


def test_add_duplicate_code_is_a_conflict(env):
    env.state.fail_next = APIError({"code": "23505", "message": "duplicate key"})
    r = env.client.post("/api/departments", json={"name": "Biology", "code": "BIO"}, headers=admin_h(env))
    assert r.status_code == 409 and "code already exists" in r.json()["detail"]


def test_add_validation(env):
    h = admin_h(env)
    assert env.client.post("/api/departments", json={"name": "A"}, headers=h).status_code == 422
    assert env.client.post("/api/departments", json={"name": "Biology", "code": "b!o"}, headers=h).status_code == 422
    assert env.client.post("/api/departments", json={"name": "x" * 101}, headers=h).status_code == 422


def test_students_cannot_add_edit_or_delete(env):
    h = as_user(env, STUDENT)
    assert env.client.post("/api/departments", json={"name": "Biology"}, headers=h).status_code == 403
    assert env.client.patch(f"/api/departments/{DEPT_CSE}", json={"name": "X Y"}, headers=h).status_code == 403
    assert env.client.delete(f"/api/departments/{DEPT_CSE}", headers=h).status_code == 403


def test_edit_renames_and_recodes(env):
    r = env.client.patch(f"/api/departments/{DEPT_MATH}", json={"name": "Mathematics and Computing", "code": "mnc"}, headers=admin_h(env))
    assert r.status_code == 200, r.text
    row = next(d for d in env.db["departments"] if d["id"] == DEPT_MATH)
    assert (row["name"], row["code"]) == ("Mathematics and Computing", "MNC")


def test_edit_to_another_departments_name_is_a_conflict(env):
    other = next(d for d in env.db["departments"] if d["id"] == DEPT_CSE)["name"]
    r = env.client.patch(f"/api/departments/{DEPT_MATH}", json={"name": other}, headers=admin_h(env))
    assert r.status_code == 409


def test_edit_keeping_its_own_name_is_fine(env):
    own = next(d for d in env.db["departments"] if d["id"] == DEPT_MATH)["name"]
    assert env.client.patch(f"/api/departments/{DEPT_MATH}", json={"name": own.upper()}, headers=admin_h(env)).status_code == 200


def test_edit_unknown_and_empty(env):
    h = admin_h(env)
    assert env.client.patch(f"/api/departments/{GHOST}", json={"name": "Whatever"}, headers=h).status_code == 404
    assert env.client.patch(f"/api/departments/{DEPT_MATH}", json={}, headers=h).status_code == 200
    assert env.client.patch(f"/api/departments/{DEPT_MATH}", json={"code": "  "}, headers=h).status_code == 422


def test_cannot_delete_a_department_that_has_courses(env):
    assert [c for c in env.db["courses"] if c["department_id"] == DEPT_CSE]
    r = env.client.delete(f"/api/departments/{DEPT_CSE}", headers=admin_h(env))
    assert r.status_code == 409 and "course" in r.json()["detail"]
    assert any(d["id"] == DEPT_CSE for d in env.db["departments"])


def test_empty_department_can_be_deleted(env):
    created = env.client.post("/api/departments", json={"name": "Biology"}, headers=admin_h(env)).json()
    assert env.client.delete(f"/api/departments/{created['id']}", headers=admin_h(env)).status_code == 204
    assert "Biology" not in names(env)
    assert env.client.delete(f"/api/departments/{created['id']}", headers=admin_h(env)).status_code == 404


def test_database_foreign_key_is_still_a_friendly_conflict(env):
    created = env.client.post("/api/departments", json={"name": "Biology"}, headers=admin_h(env)).json()
    env.state.fail_next = APIError({"code": "23503", "message": "foreign key"})
    assert env.client.delete(f"/api/departments/{created['id']}", headers=admin_h(env)).status_code == 409
