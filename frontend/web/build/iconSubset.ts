import { readFileSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import type { Plugin } from "vite";
import type { IconifyJSON } from "@iconify/vue";

const require = createRequire(import.meta.url);
const virtualId = "virtual:perffast-icons";
const resolvedId = "\0" + virtualId;

/** 扫描已声明的 UI 和菜单图标；自定义菜单仍可按需加载本地全集。 */
export function iconSubsetPlugin(root: string): Plugin {
  return {
    name: "perffast-local-icon-subset",
    resolveId(id) {
      if (id === virtualId) return resolvedId;
    },
    load(id) {
      if (id !== resolvedId) return;
      const sources: string[] = [];
      function scan(directory: string) {
        for (const entry of readdirSync(directory, { withFileTypes: true })) {
          if (entry.name.startsWith(".") || entry.name === "__tests__") continue;
          const filename = path.join(directory, entry.name);
          if (entry.isDirectory()) scan(filename);
          else if (/\.(vue|ts|py|json)$/.test(entry.name))
            sources.push(readFileSync(filename, "utf8"));
        }
      }
      scan(path.join(root, "src"));
      scan(path.resolve(root, "../../backend/sql"));
      const requested = new Map<string, Set<string>>();
      for (const source of sources) {
        for (const [, prefix, name] of source.matchAll(
          /\b(ri|ep|svg-spinners|line-md):([a-z0-9-]+)/g
        )) {
          const names = requested.get(prefix!) ?? new Set<string>();
          names.add(name!);
          requested.set(prefix!, names);
        }
      }
      const subsets: IconifyJSON[] = [];
      for (const [prefix, names] of requested) {
        const collection: IconifyJSON = require(`@iconify-json/${prefix}/icons.json`);
        const subset: IconifyJSON = {
          prefix,
          width: collection.width,
          height: collection.height,
          icons: {},
          aliases: {},
        };
        function include(name: string) {
          if (subset.icons[name] || subset.aliases![name]) return;
          if (collection.icons[name]) subset.icons[name] = collection.icons[name]!;
          else if (collection.aliases?.[name]) {
            subset.aliases![name] = collection.aliases[name]!;
            include(collection.aliases[name]!.parent);
          }
        }
        for (const name of names) include(name);
        subsets.push(subset);
      }
      return `export default ${JSON.stringify(subsets)};`;
    },
  };
}
