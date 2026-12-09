"use client";

import { useCallback, useEffect, useMemo, useState } from "react";

import { apiErrorMessage } from "@/components/circulation/api-error";
import { ModuleFrame } from "@/components/layout/module-frame";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { fetchApi } from "@/lib/api";
import type { CurrentUser } from "@/lib/auth/types";

const DEPARTMENT_ROLES = new Set(["Department Head", "Librarian"]);
const PAGE_LIMIT = 25;

type StaffAssignment = {
  role_name: string;
  department_id: string | null;
  department_code: string | null;
  department_name: string | null;
};

type StaffUserRow = {
  id: string;
  display_name: string;
  username: string;
  status: string;
  assignments: StaffAssignment[];
};

type StaffRole = {
  id: string;
  name: string;
};

type StaffDepartment = {
  id: string;
  code: string;
  name: string;
};

type StaffUserListResponse = {
  items: StaffUserRow[];
  total: number;
  roles: StaffRole[];
  departments: StaffDepartment[];
};

type RowDraft = {
  roleId: string;
  departmentId: string;
};

type RoleAssignmentProps = {
  me: CurrentUser;
};

function currentRoleLabel(assignments: StaffAssignment[]): string {
  if (assignments.length === 0) {
    return "None";
  }
  const assignment = assignments[0];
  if (assignment.department_name) {
    return `${assignment.role_name} (${assignment.department_name})`;
  }
  return assignment.role_name;
}

function roleIdFromAssignments(
  assignments: StaffAssignment[],
  roles: StaffRole[],
): string {
  if (assignments.length === 0) {
    return "";
  }
  const match = roles.find((role) => role.name === assignments[0].role_name);
  return match?.id ?? "";
}

function departmentIdFromAssignments(assignments: StaffAssignment[]): string {
  return assignments[0]?.department_id ?? "";
}

function needsDepartment(roleId: string, rolesById: Map<string, StaffRole>): boolean {
  const role = rolesById.get(roleId);
  return role !== undefined && DEPARTMENT_ROLES.has(role.name);
}

export function RoleAssignment({ me }: RoleAssignmentProps) {
  void me;
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);
  const [list, setList] = useState<StaffUserListResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [drafts, setDrafts] = useState<Record<string, RowDraft>>({});
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const [savingUserId, setSavingUserId] = useState<string | null>(null);

  const rolesById = useMemo(() => {
    const map = new Map<string, StaffRole>();
    for (const role of list?.roles ?? []) {
      map.set(role.id, role);
    }
    return map;
  }, [list?.roles]);

  const loadUsers = useCallback(async (search: string, pageOffset: number) => {
    setLoading(true);
    setLoadError(null);
    try {
      const params = new URLSearchParams({
        q: search,
        limit: String(PAGE_LIMIT),
        offset: String(pageOffset),
      });
      const data = await fetchApi<StaffUserListResponse>(
        `/staff/users?${params.toString()}`,
      );
      setList(data);
      setDrafts((current) => {
        const next = { ...current };
        for (const item of data.items) {
          if (next[item.id] === undefined) {
            next[item.id] = {
              roleId: roleIdFromAssignments(item.assignments, data.roles),
              departmentId: departmentIdFromAssignments(item.assignments),
            };
          }
        }
        return next;
      });
    } catch (error) {
      setLoadError(apiErrorMessage(error));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const handle = window.setTimeout(() => {
      void loadUsers(query, offset);
    }, 250);
    return () => window.clearTimeout(handle);
  }, [loadUsers, offset, query]);

  const total = list?.total ?? 0;
  const canGoBack = offset > 0;
  const canGoForward = offset + PAGE_LIMIT < total;

  async function saveRow(userId: string) {
    const draft = drafts[userId];
    if (!draft?.roleId) {
      setRowErrors((current) => ({
        ...current,
        [userId]: "Choose a role before saving.",
      }));
      return;
    }
    const departmentId = needsDepartment(draft.roleId, rolesById)
      ? draft.departmentId || null
      : null;

    setSavingUserId(userId);
    setRowErrors((current) => {
      const next = { ...current };
      delete next[userId];
      return next;
    });
    try {
      await fetchApi(`/staff/users/${userId}/role`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          role_id: draft.roleId,
          department_id: departmentId,
        }),
      });
      await loadUsers(query, offset);
    } catch (error) {
      setRowErrors((current) => ({
        ...current,
        [userId]: apiErrorMessage(error),
      }));
    } finally {
      setSavingUserId(null);
    }
  }

  return (
    <>
      <ModuleFrame
        eyebrow="Administration"
        title="Staff & roles"
        description="Role-based access with department scope. Permissions are enforced on every API endpoint."
        hideModuleSentence
      />
      <div className="flex flex-col gap-6 px-4 pb-8 sm:px-6 lg:px-8">
        <div className="max-w-md">
          <Label htmlFor="staff-search">Search staff</Label>
          <Input
            id="staff-search"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setOffset(0);
            }}
            placeholder="Name or username"
            className="mt-1.5"
          />
        </div>

        {loadError ? (
          <p className="text-sm text-destructive" role="alert">
            {loadError}
          </p>
        ) : null}

        {loading && !list ? (
          <p className="text-sm text-muted-foreground">Loading staff…</p>
        ) : null}

        {list ? (
          <ul className="flex flex-col gap-4">
            {list.items.map((user) => {
              const draft = drafts[user.id] ?? { roleId: "", departmentId: "" };
              const showDepartment = needsDepartment(draft.roleId, rolesById);
              return (
                <li
                  key={user.id}
                  className="rounded-xl border border-border bg-card p-4 sm:p-5"
                >
                  <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
                    <div className="min-w-0">
                      <p className="font-medium text-foreground">
                        {user.display_name}
                      </p>
                      <p className="text-sm text-muted-foreground">
                        @{user.username}
                      </p>
                      <p className="mt-2 text-sm text-muted-foreground">
                        Current role: {currentRoleLabel(user.assignments)}
                      </p>
                    </div>

                    <div className="flex w-full flex-col gap-3 sm:max-w-xl">
                      <div>
                        <Label htmlFor={`role-${user.id}`}>Role</Label>
                        <Select
                          value={draft.roleId}
                          onValueChange={(value) => {
                            setDrafts((current) => {
                              const previous = current[user.id] ?? {
                                roleId: "",
                                departmentId: "",
                              };
                              const nextRoleId = value ?? "";
                              const keepDepartment = needsDepartment(
                                nextRoleId,
                                rolesById,
                              );
                              return {
                                ...current,
                                [user.id]: {
                                  roleId: nextRoleId,
                                  departmentId: keepDepartment
                                    ? previous.departmentId
                                    : "",
                                },
                              };
                            });
                          }}
                        >
                          <SelectTrigger id={`role-${user.id}`} className="mt-1.5 w-full">
                            <SelectValue placeholder="Choose a role" />
                          </SelectTrigger>
                          <SelectContent>
                            {list.roles.map((role) => (
                              <SelectItem key={role.id} value={role.id}>
                                {role.name}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      </div>

                      {showDepartment ? (
                        <div>
                          <Label htmlFor={`department-${user.id}`}>
                            Department
                          </Label>
                          <Select
                            value={draft.departmentId}
                            onValueChange={(value) => {
                              setDrafts((current) => ({
                                ...current,
                                [user.id]: {
                                  ...(current[user.id] ?? {
                                    roleId: "",
                                    departmentId: "",
                                  }),
                                  departmentId: value ?? "",
                                },
                              }));
                            }}
                          >
                            <SelectTrigger
                              id={`department-${user.id}`}
                              className="mt-1.5 w-full"
                            >
                              <SelectValue placeholder="Choose a department" />
                            </SelectTrigger>
                            <SelectContent>
                              {list.departments.map((department) => (
                                <SelectItem
                                  key={department.id}
                                  value={department.id}
                                >
                                  {department.name}
                                </SelectItem>
                              ))}
                            </SelectContent>
                          </Select>
                        </div>
                      ) : null}

                      {rowErrors[user.id] ? (
                        <p className="text-sm text-destructive" role="alert">
                          {rowErrors[user.id]}
                        </p>
                      ) : null}

                      <Button
                        type="button"
                        className="self-start"
                        disabled={savingUserId === user.id}
                        onClick={() => void saveRow(user.id)}
                      >
                        Save
                      </Button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        ) : null}

        {list && total > PAGE_LIMIT ? (
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              disabled={!canGoBack || loading}
              onClick={() => setOffset((current) => Math.max(0, current - PAGE_LIMIT))}
            >
              Previous
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={!canGoForward || loading}
              onClick={() => setOffset((current) => current + PAGE_LIMIT)}
            >
              Next
            </Button>
          </div>
        ) : null}
      </div>
    </>
  );
}