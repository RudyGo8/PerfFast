import type { UserInfo } from "@/api/module_system/user";

/** 待确认指标库维护角色：总裁办运营（管理员身份另由 admin_privilege 判定）。 */
export const PENDING_MANAGER_ROLE = "president_office_ops";

type IdentityLike = Pick<UserInfo, "admin_privilege" | "roles">;

/**
 * 是否可维护待确认指标（新增/编辑/删除/收录）。
 *
 * 与后端 `PendingIndexService._assert_manager` 保持一致：管理员全权（当前身份为管理员）
 * 或当前生效身份是总裁办运营。账号有管理员资格但切到业务身份时不再放行。
 */
export function canManagePendingCandidates(info: IdentityLike | undefined | null): boolean {
  if (!info) return false;
  if (info.admin_privilege) return true;
  return (info.roles ?? []).some((role) => role?.code === PENDING_MANAGER_ROLE);
}
