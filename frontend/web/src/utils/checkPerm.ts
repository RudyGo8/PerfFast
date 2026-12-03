/**
 * 纯权限检查函数
 *
 * 检查当前登录用户是否拥有指定权限字符串。
 * 供 useAuth().hasAuth 和 renderTableOperationCell 内部共用，
 * 统一管理员全权（admin_privilege）与 prems 的核心检查逻辑。
 * 管理员切到业务身份后 admin_privilege 为 false，按该身份的角色权限收敛。
 *
 * @param perm - 权限标识（如 "module_system:user:create"），空字符串或 undefined 视为有权限
 */
import { useUserStore } from "@stores";

export function checkPerm(perm?: string): boolean {
  if (!perm) return true;
  const userStore = useUserStore();
  return userStore.basicInfo.admin_privilege === true || userStore.prems.includes(perm);
}
