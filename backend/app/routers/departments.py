"""Department endpoints. Read: any logged-in user. Write: admins only (Manage Courses > Departments).

    GET    /api/departments                  list (filters and forms)
    GET    /api/departments/admin/overview   admin: list + how many courses each has + can it be deleted
    POST   /api/departments                  admin: add
    PATCH  /api/departments/{id}             admin: rename / change the code
    DELETE /api/departments/{id}             admin: delete (refused while it still has courses)

The router only decides WHO may do WHAT; the rules live in services/department_admin.py.
"""
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status

from ..deps import CurrentUser, get_current_user, require_admin
from ..repositories import departments
from ..schemas.department import DepartmentAdminOut, DepartmentCreate, DepartmentOut, DepartmentUpdate
from ..services import department_admin

router = APIRouter(prefix="/api/departments", tags=["departments"])


@router.get("", response_model=list[DepartmentOut])
def list_departments(_user: CurrentUser = Depends(get_current_user)):
    return departments.list_departments()


@router.get("/admin/overview", response_model=list[DepartmentAdminOut])
def list_departments_for_admin(_admin: CurrentUser = Depends(require_admin)):
    return department_admin.list_for_admin()


@router.post("", response_model=DepartmentAdminOut, status_code=status.HTTP_201_CREATED)
def create_department(data: DepartmentCreate, _admin: CurrentUser = Depends(require_admin)):
    return department_admin.create(data)


@router.patch("/{department_id}", response_model=DepartmentAdminOut)
def update_department(department_id: UUID, data: DepartmentUpdate, _admin: CurrentUser = Depends(require_admin)):
    return department_admin.update(department_id, data)


@router.delete("/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_department(department_id: UUID, _admin: CurrentUser = Depends(require_admin)):
    department_admin.delete(department_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
