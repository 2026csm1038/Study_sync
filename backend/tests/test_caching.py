"""The short-lived caches that cut round trips to Supabase (app/cache.py)."""
import base64
import json
import time

import pytest

from app import cache, deps
from .conftest import ADMIN, DEPT_CSE, STUDENT, as_user


@pytest.fixture
def cached(monkeypatch):
    monkeypatch.setattr(deps, "AUTH_CACHE_SECONDS", 60)
    monkeypatch.setattr(cache, "CATALOG_TTL_SECONDS", 30)
    cache.sessions.clear()
    cache.catalog.clear()


def jwt(exp_in: float) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": time.time() + exp_in}).encode()).decode().rstrip("=")
    return f"h.{payload}.s"


# ------------------------------------------------------------------ TTL cache itself ---

def test_ttl_cache_expires_and_clears_by_prefix(monkeypatch):
    c = cache.TTLCache()
    c.set("a", 1, 10)
    c.set(("courses", "x"), 2, 10)
    c.set(("other", "y"), 3, 10)
    assert c.get("a") == 1
    c.clear_prefix("courses")
    assert c.get(("courses", "x")) is None and c.get(("other", "y")) == 3
    now = time.monotonic()
    monkeypatch.setattr(cache.time, "monotonic", lambda: now + 11)
    assert c.get("a") is None


def test_ttl_cache_never_stores_with_zero_ttl_and_is_bounded():
    c = cache.TTLCache(max_entries=3)
    c.set("zero", 1, 0)
    assert c.get("zero") is None
    for i in range(10):
        c.set(i, i, 5)
    assert len(c._data) <= 3


# -------------------------------------------------------------------- login cache ---

def calls(env):
    return env.admin.auth.get_user.call_count


def test_second_request_with_the_same_token_skips_supabase_auth(env, cached):
    h = as_user(env, STUDENT)
    for _ in range(3):
        assert env.client.get("/api/departments", headers=h).status_code == 200
    assert calls(env) == 1


def test_different_tokens_are_checked_separately(env, cached):
    as_user(env, STUDENT)
    env.client.get("/api/departments", headers={"Authorization": "Bearer one"})
    env.client.get("/api/departments", headers={"Authorization": "Bearer two"})
    assert calls(env) == 2


def test_cached_login_is_not_shared_between_users(env, cached):
    as_user(env, STUDENT)
    assert env.client.get("/api/courses/admin/overview", headers={"Authorization": "Bearer s"}).status_code == 403
    as_user(env, ADMIN)
    assert env.client.get("/api/courses/admin/overview", headers={"Authorization": "Bearer a"}).status_code == 200
    # the student's token still means a student
    assert env.client.get("/api/courses/admin/overview", headers={"Authorization": "Bearer s"}).status_code == 403


def test_failed_login_checks_are_never_cached(env, cached):
    env.admin.auth.get_user.side_effect = Exception("bad token")
    for _ in range(2):
        assert env.client.get("/api/departments", headers={"Authorization": "Bearer bad"}).status_code == 401
    assert calls(env) == 2


def test_logout_forgets_the_login(env, cached):
    h = as_user(env, STUDENT)
    env.client.get("/api/departments", headers=h)
    env.client.post("/api/auth/logout", headers=h)
    env.client.get("/api/departments", headers=h)
    assert calls(env) == 2


def test_login_is_remembered_no_longer_than_the_token_lives(env, cached):
    as_user(env, STUDENT)
    h = {"Authorization": f"Bearer {jwt(exp_in=0.05)}"}
    env.client.get("/api/departments", headers=h)
    time.sleep(0.1)
    env.client.get("/api/departments", headers=h)
    assert calls(env) == 2


def test_turning_the_login_cache_off(env, monkeypatch):
    monkeypatch.setattr(deps, "AUTH_CACHE_SECONDS", 0)
    h = as_user(env, STUDENT)
    env.client.get("/api/departments", headers=h)
    env.client.get("/api/departments", headers=h)
    assert calls(env) == 2


# ------------------------------------------------------------------ catalog cache ---

def table_reads(env, name):
    return [c for c in env.admin.table.call_args_list if c.args[0] == name]


def test_department_list_is_cached_and_a_write_clears_it(env, cached):
    h = as_user(env, ADMIN)
    env.client.get("/api/departments", headers=h)
    env.client.get("/api/departments", headers=h)
    assert len(table_reads(env, "departments")) == 1
    env.client.post("/api/departments", json={"name": "Biology"}, headers=h)
    listed = env.client.get("/api/departments", headers=h).json()
    assert "Biology" in [d["name"] for d in listed]          # the admin sees their own change at once


def test_department_edit_and_delete_clear_the_cache(env, cached):
    h = as_user(env, ADMIN)
    created = env.client.post("/api/departments", json={"name": "Biology"}, headers=h).json()
    env.client.get("/api/departments", headers=h)
    env.client.patch(f"/api/departments/{created['id']}", json={"name": "Life Sciences"}, headers=h)
    assert "Life Sciences" in [d["name"] for d in env.client.get("/api/departments", headers=h).json()]
    env.client.delete(f"/api/departments/{created['id']}", headers=h)
    assert "Life Sciences" not in [d["name"] for d in env.client.get("/api/departments", headers=h).json()]


def test_course_list_is_cached_per_filter_and_writes_clear_it(env, cached):
    h = as_user(env, ADMIN)
    env.client.get("/api/courses", headers=h)
    env.client.get("/api/courses", headers=h)
    env.client.get(f"/api/courses?department_id={DEPT_CSE}", headers=h)
    assert len(table_reads(env, "courses")) == 2             # one per distinct filter
    r = env.client.post("/api/courses", json={"course_code": "CSE999", "course_name": "New One", "department_id": DEPT_CSE, "semester": 4}, headers=h)
    assert r.status_code == 201
    assert "CSE999" in [c["course_code"] for c in env.client.get("/api/courses", headers=h).json()]
    env.client.patch(f"/api/courses/{r.json()['id']}", json={"is_active": False}, headers=h)
    assert "CSE999" not in [c["course_code"] for c in env.client.get("/api/courses", headers=h).json()]


def test_typed_searches_are_never_cached(env, cached):
    h = as_user(env, STUDENT)
    env.client.get("/api/courses?q=cse", headers=h)
    env.client.get("/api/courses?q=cse", headers=h)
    assert len(table_reads(env, "courses")) == 2
