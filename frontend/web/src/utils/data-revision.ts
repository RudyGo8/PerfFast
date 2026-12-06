/**
 * 数据修订号：任何成功的写请求都会 +1，读缓存据此判断是否需要失效。
 *
 * 只作为进程内信号使用，不持久化、不跨标签页；页面可以记录自己加载时的修订号，
 * 在重新激活时比较，避免“别处改了数据，工作台还显示 60s 内的旧快照”。
 */
let revision = 0;

export function getDataRevision(): number {
  return revision;
}

export function bumpDataRevision(): void {
  revision += 1;
}
