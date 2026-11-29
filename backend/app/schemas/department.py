"""Pydantic models for departments.

    DepartmentOut        what the API sends back; also validates the database row
    DepartmentCreate     body of POST /api/departments (admin)
    DepartmentUpdate     body of PATCH /api/departments/{id} (admin); every field optional
    DepartmentAdminOut   DepartmentOut plus how many courses belong to it (Manage Courses > Departments)
"""
import re
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class DepartmentOut(BaseModel):
    id: UUID
    name: str
    code: str | None = None


def _clean_name(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _clean_code(value: str) -> str:
    code = re.sub(r"\s+", "", value).upper()
    if not re.fullmatch(r"[A-Z0-9&-]{2,20}", code):
        raise ValueError("Code must be 2-20 letters or digits, for example CSE.")
    return code


class DepartmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    # optional: when empty, a short code is made from the name (Computer Science -> CS)
    code: str | None = Field(default=None, max_length=20)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = _clean_name(value)
        if len(value) < 2:
            raise ValueError("Department name is too short.")
        return value

    @field_validator("code")
    @classmethod
    def _code(cls, value: str | None) -> str | None:
        return _clean_code(value) if value and value.strip() else None


class DepartmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=100)
    code: str | None = Field(default=None, max_length=20)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = _clean_name(value)
        if len(value) < 2:
            raise ValueError("Department name is too short.")
        return value

    @field_validator("code")
    @classmethod
    def _code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not value.strip():
            raise ValueError("Code cannot be empty.")
        return _clean_code(value)


class DepartmentAdminOut(DepartmentOut):
    course_count: int = 0
    can_delete: bool = True  # false while any course (active or not) belongs to it
