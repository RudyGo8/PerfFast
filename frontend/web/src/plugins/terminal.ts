import type { App } from "vue";
import { createTerminal } from "vue-web-terminal";

const terminal = createTerminal();

/** 首次访问任务控制台时初始化终端。 */
export function initTerminal(app: App<Element>): void {
  app.use(terminal);
}
