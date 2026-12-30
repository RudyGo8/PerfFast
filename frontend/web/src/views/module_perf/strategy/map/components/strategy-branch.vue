<template>
  <section class="branch">
    <button class="company" type="button" @click="emit('detail', 'company')">
      <FaSvgIcon icon="ri:building-4-line" />
      <strong>{{ companyName() }}</strong>
      <span>{{ period }}</span>
      <FaSvgIcon icon="ri:arrow-right-s-line" />
    </button>
    <div class="columns" ref="columnsRef">
      <section v-for="(lane, index) in lanes" :key="lane.level" :class="['lane', lane.level]">
        <header>
          <i />{{ lane.title }}<b>{{ lane.rows.length }}</b>
          <FaSvgIcon v-if="index < 2" icon="ri:arrow-right-line" />
        </header>
        <div :key="lane.parent" class="rows">
          <article
            v-for="item in lane.rows"
            :key="item.id"
            :data-node="item.id"
            :class="{ 'is-current': item.id === lane.active, 'is-found': matched.has(item.id) }"
          >
            <button
              type="button"
              class="choose"
              :aria-pressed="item.id === lane.active"
              @click="choose(item)"
            >
              <strong>{{ item.name }}</strong>
              <span class="meta">
                <span
                  >{{
                    item.level === "level2"
                      ? t("module_perf.strategy.map.dept")
                      : t("module_perf.strategy.management.colOwner")
                  }}
                  · {{ (item.level === "level2" ? item.deptName : item.ownerName) || "—" }}</span
                >
                <template v-if="!annual && item.level !== 'level2'">
                  <b v-if="item.progressPercent != null">{{ item.progressPercent }}%</b>
                  <StrategyRiskBadge
                    v-if="item.level === 'level1' && item.state"
                    :state="item.state"
                    :label="
                      item.state === 'not_reported'
                        ? t('module_perf.strategy.dashboard.not_reported')
                        : t('module_perf.strategy.risk.' + item.state)
                    "
                  />
                </template>
              </span>
              <span v-if="!annual && item.level === 'strategy'" class="bar"
                ><i :style="{ width: Math.min(100, Math.max(0, item.progressPercent ?? 0)) + '%' }"
              /></span>
            </button>
            <button
              class="detail"
              type="button"
              :title="t('module_perf.strategy.map.detailTitle')"
              :aria-label="t('module_perf.strategy.map.detailTitle') + ' ' + item.name"
              @click="emit('detail', item.id)"
            >
              <FaSvgIcon icon="ri:information-line" />
            </button>
          </article>
          <ElEmpty
            v-if="!lane.rows.length"
            :image-size="60"
            :description="t('module_perf.strategy.map.empty')"
          />
        </div>
      </section>
    </div>
  </section>
</template>
<script setup lang="ts">
import { companyName, type MapGraph, type MapNodeData } from "../graph";
import StrategyRiskBadge from "../../components/strategy-risk-badge.vue";
defineOptions({ name: "PerfStrategyBranch" });
const props = defineProps<{
  graph: MapGraph;
  annual: boolean;
  period: string;
  matched: Set<string>;
  visible: Set<string> | null;
}>();
const emit = defineEmits<{ detail: [id: string]; navigate: [] }>();
const { t } = useI18n();
const columnsRef = ref<HTMLElement>();
const theme = ref("");
const first = ref("");
const leaf = ref("");
function children(id: string) {
  return (props.graph.childrenMap.get(id) ?? [])
    .filter((key) => !props.visible || props.visible.has(key))
    .map((key) => props.graph.nodeMap.get(key)!.data);
}
function pick(rows: MapNodeData[], id: string) {
  return (
    rows.find((item) => item.id === id) ??
    rows.find((item) => item.reported && item.childrenCount) ??
    rows.find((item) => item.childrenCount) ??
    rows[0]
  );
}
const lanes = computed(() => {
  const themes = children("company");
  const current = pick(themes, theme.value);
  const l1 = children(current?.id ?? "");
  const active = pick(l1, first.value);
  return [
    {
      title: t("module_perf.strategy.map.statsStrategy"),
      level: "strategy",
      parent: "company",
      rows: themes,
      active: current?.id,
    },
    {
      title: t("module_perf.strategy.map.statsL1"),
      level: "level1",
      parent: current?.id,
      rows: l1,
      active: active?.id,
    },
    {
      title: t("module_perf.strategy.map.statsL2"),
      level: "level2",
      parent: active?.id,
      rows: children(active?.id ?? ""),
      active: leaf.value,
    },
  ];
});
function choose(item: MapNodeData) {
  if (item.level !== "level2") emit("navigate");
  leaf.value = "";
  if (item.level === "strategy") {
    theme.value = item.id;
    first.value = "";
  }
  if (item.level === "level1") first.value = item.id;
  if (item.level === "level2") {
    leaf.value = item.id;
    emit("detail", item.id);
  }
}
async function locate(id: string) {
  let node = props.graph.nodeMap.get(id)?.data;
  theme.value = "";
  first.value = "";
  leaf.value = "";
  while (node) {
    if (node.level === "strategy") theme.value = node.id;
    if (node.level === "level1") first.value = node.id;
    if (node.level === "level2") leaf.value = node.id;
    node = node.parentId ? props.graph.nodeMap.get(node.parentId)?.data : undefined;
  }
  await nextTick();
  columnsRef.value
    ?.querySelectorAll<HTMLElement>(".is-current")
    .forEach((el) => el.scrollIntoView({ block: "nearest", inline: "nearest" }));
}
defineExpose({ locate });
</script>
<style scoped>
.branch,
.lane {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}

.branch {
  flex: 1;
}

.company {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 13px 18px;
  font-size: var(--font-size-h3);
  color: white;
  text-align: left;
  cursor: pointer;
  background: var(--brand-blue);
  border-radius: 8px;
}

.company span {
  margin-left: auto;
  font-size: var(--font-size-data);
  color: var(--vi-deep-muted);
}

.columns {
  display: grid;
  flex: 1;
  grid-template-columns: repeat(3, minmax(240px, 1fr));
  gap: 18px;
  min-height: 0;
  overflow-x: auto;
}

.lane {
  --accent: var(--brand-blue-ink);

  gap: 0;
}

.level1 {
  --accent: var(--vi-brand-teal);
}

.level2 {
  --accent: var(--brand-green-ink);
}

header {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 4px 12px;
  font-size: var(--font-size-body);
  font-weight: 600;
}

header i {
  width: 8px;
  height: 8px;
  background: var(--accent);
  border-radius: 50%;
}

header b {
  padding: 1px 7px;
  font-size: var(--font-size-caption);
  background: var(--el-fill-color);
  border-radius: 12px;
}

header :last-child:not(b) {
  margin-left: auto;
  color: var(--el-text-color-secondary);
}

.rows {
  min-height: 0;
  padding: 1px 4px 12px 1px;
  overflow-y: auto;
}

article {
  position: relative;
  margin-bottom: 9px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 8px;
}

article:hover,
.is-found {
  border-color: var(--accent);
}

.is-current {
  background: color-mix(in srgb, var(--accent) 6%, var(--el-bg-color));
  border-color: var(--accent);
  box-shadow: inset 3px 0 var(--accent);
}

button {
  cursor: pointer;
}

.choose {
  display: block;
  width: 100%;
  padding: 12px 14px;
  text-align: left;
}

.choose strong {
  display: block;
  padding-right: 24px;
  font-size: var(--font-size-body);
  font-weight: 600;
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.meta {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-top: 7px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.meta span:first-child {
  margin-right: auto;
}

.meta b {
  font-size: var(--font-size-data);
  color: var(--el-text-color-primary);
}

.bar,
.bar i {
  display: block;
  height: 4px;
  background: var(--el-fill-color-dark);
  border-radius: 4px;
}

.bar {
  margin-top: 9px;
}

.bar i {
  background: var(--accent);
}

.detail {
  position: absolute;
  top: 7px;
  right: 6px;
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  font-size: var(--font-size-h3);
  color: var(--el-text-color-secondary);
}

.detail:hover {
  color: var(--el-color-primary);
}
</style>
