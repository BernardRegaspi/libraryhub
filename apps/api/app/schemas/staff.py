from uuid import UUID

from pydantic import BaseModel


class StaffAssignmentOut(BaseModel):
    role_name: str
    department_id: UUID | None
    department_code: str | None
    department_name: str | None


class StaffUserOut(BaseModel):
    id: UUID
    display_name: str
    username: str
    status: str
    assignments: list[StaffAssignmentOut]


class StaffRoleOut(BaseModel):
    id: UUID
    name: str


class StaffDepartmentOut(BaseModel):
    id: UUID
    code: str
    name: str


class StaffUserListOut(BaseModel):
    items: list[StaffUserOut]
    total: int
    roles: list[StaffRoleOut]
    departments: list[StaffDepartmentOut]


class RoleAssignmentIn(BaseModel):
    role_id: UUID
    department_id: UUID | None