"""All database access for the `departments` table.

Same rules as the other repositories: it is the only place that calls supabase for this table,
it returns Pydantic models, and it raises domain errors, never HTTP errors.

The list is read on almost every page (filters, forms), and changes rarely, so it is cached for a few
seconds. Every write below clears the cache, so an admin sees their own change immediately.
"""
import re
from uuid import UUID

from postgrest.exceptions import APIError

from .. import cache
from ..exceptions import Conflict, NotFound
from ..schemas.department import DepartmentOut
from ..supabase_client import admin

TABLE = "departments"
UNIQUE_VIOLATION = "23505"
FOREIGN_KEY_VIOLATION = "23503"
CACHE_KEY = "departments"


def list_departments() -> list[DepartmentOut]:
    def load():
        rows = admin().table(TABLE).select("*").order("name").execute().data
        return [DepartmentOut.model_validate(row) for row in rows]

    return cache.catalog.get_or_set(CACHE_KEY, cache.CATALOG_TTL_SECONDS, load)


def get(department_id: UUID | str) -> DepartmentOut:
    rows = admin().table(TABLE).select("*").eq("id", str(department_id)).limit(1).execute().data
    if not rows:
        raise NotFound("Department not found.")
    return DepartmentOut.model_validate(rows[0])


def find_by_name_or_code(text: str) -> DepartmentOut | None:
    """Match what a student typed against existing departments, ignoring case and extra spaces.
    "cse", "CSE" and "computer  science" style variations all find the same row."""
    wanted = re.sub(r"\s+", " ", text).strip().lower()
    for dept in list_departments():
        if wanted in (dept.name.strip().lower(), (dept.code or "").strip().lower()):
            return dept
    return None


def create(name: str, code: str) -> DepartmentOut:
    try:
        rows = admin().table(TABLE).insert({"name": name, "code": code}).execute().data
    except APIError as exc:
        if exc.json().get("code") == UNIQUE_VIOLATION:
            raise Conflict("A department with this code already exists.")
        raise
    finally:
        cache.catalog.delete(CACHE_KEY)
    return DepartmentOut.model_validate(rows[0])


def update(department_id: UUID | str, changes: dict) -> DepartmentOut:
    try:
        rows = admin().table(TABLE).update(changes).eq("id", str(department_id)).execute().data
    except APIError as exc:
        if exc.json().get("code") == UNIQUE_VIOLATION:
            raise Conflict("A department with this code already exists.")
        raise
    finally:
        cache.catalog.delete(CACHE_KEY)
    if not rows:
        raise NotFound("Department not found.")
    return DepartmentOut.model_validate(rows[0])


def delete(department_id) -> None:
    try:
        admin().table(TABLE).delete().eq("id", str(department_id)).execute()
    except APIError as exc:
        if exc.json().get("code") == FOREIGN_KEY_VIOLATION:
            raise Conflict("This department still has courses. Move or delete them first.")
        raise
    finally:
        cache.catalog.delete(CACHE_KEY)
