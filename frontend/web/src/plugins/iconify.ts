/** 常用图标随代码提供，动态菜单的其他图标按需读取本地集合。 */
import { addCollection, getIcon, type IconifyJSON } from "@iconify/vue";
import subsets from "virtual:perffast-icons";

for (const collection of subsets) addCollection(collection);

const loaders: Record<string, () => Promise<{ default: IconifyJSON }>> = {
  ri: () => import("@iconify-json/ri/icons.json"),
  ep: () => import("@iconify-json/ep/icons.json"),
  "svg-spinners": () => import("@iconify-json/svg-spinners/icons.json"),
  "line-md": () => import("@iconify-json/line-md/icons.json"),
};
const pending = new Map<string, Promise<void>>();

export function getLocalIcon(name: string) {
  return getIcon(name) ?? undefined;
}

export function hasLocalIconCollection(name: string) {
  return Object.hasOwn(loaders, name.split(":")[0] ?? "");
}

export async function loadLocalIcon(name: string) {
  const existing = getLocalIcon(name);
  if (existing) return existing;
  const prefix = name.split(":")[0] ?? "";
  const loader = hasLocalIconCollection(name) ? loaders[prefix] : undefined;
  if (!loader) return;
  let task = pending.get(prefix);
  if (!task) {
    task = loader().then(({ default: collection }) => {
      addCollection(collection);
    });
    pending.set(prefix, task);
  }
  try {
    await task;
    return getLocalIcon(name);
  } catch {
    // 保留重试机会；只从本站构建产物读取，不回退外部图标 API。
    pending.delete(prefix);
    return undefined;
  }
}
