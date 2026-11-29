"""Business rules for the Departments tab of Manage Courses.

Plain reads and writes live in repositories/departments.py. What needs more than one table or a rule
beyond "the database accepted it" lives here:

  * list_for_admin  departments with how many courses each has
  * create / update  no two departments may share a name (the database only guards the code)
  * delete          refused while courses belong to the department, so no course is left without one
"""
from uuid import UUID

from ..exceptions import Conflict
from ..repositories import courses, departments
from ..schemas.department import DepartmentAdminOut, DepartmentCreate, DepartmentOut, DepartmentUpdate
from .catalog import department_code_for


def _with_count(dept: DepartmentOut, counts: dict[str, int]) -> DepartmentAdminOut:
    n = counts.get(str(dept.id), 0)
    return DepartmentAdminOut(**dept.model_dump(), course_count=n, can_delete=n == 0)


def list_for_admin() -> list[DepartmentAdminOut]:
    counts = courses.count_by_department()
    return [_with_count(d, counts) for d in departments.list_departments()]


def _name_taken(name: str, *, except_id: UUID | None = None) -> bool:
    wanted = name.strip().lower()
    return any(d.name.strip().lower() == wanted and d.id != except_id for d in departments.list_departments())


def create(data: DepartmentCreate) -> DepartmentAdminOut:
    if _name_taken(data.name):
        raise Conflict("A department with this name already exists.")
    code = data.code or department_code_for(data.name)
    return _with_count(departments.create(data.name, code), {})


def update(department_id: UUID, data: DepartmentUpdate) -> DepartmentAdminOut:
    current = departments.get(department_id)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    if "name" in changes and _name_taken(changes["name"], except_id=current.id):
        raise Conflict("A department with this name already exists.")
    updated = departments.update(department_id, changes) if changes else current
    return _with_count(updated, courses.count_by_department())


def delete(department_id: UUID) -> None:
    departments.get(department_id)  # 404 if it does not exist
    n = courses.count_by_department().get(str(department_id), 0)
    if n:
        raise Conflict(
            f"This department has {n} course{'s' if n != 1 else ''}. "
            "Move them to another department or delete them first."
        )
    departments.delete(department_id)
