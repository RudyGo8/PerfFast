<template>
  <section class="ai-rules" :class="{ compact }">
    <div
      v-if="!compact && items.length"
      class="rule-filters"
      role="group"
      :aria-label="t(base + 'filter')"
    >
      <label
        v-for="status in order"
        :key="status"
        :class="['filter', status, { active: selected === status }]"
      >
        <input type="radio" :name="group" :value="status" v-model="selected" />
        <span>{{ t(base + status) }}</span>
        <strong>{{ counts[status] }}</strong>
      </label>
    </div>
    <div v-if="!visible.length" class="no-rules">{{ t(base + "empty") }}</div>
    <article
      v-for="{ item, index } in visible"
      :key="item.code + '-' + index"
      :class="['insight-rule', item.status]"
      :data-status="item.status"
      :data-code="item.code"
    >
      <header>
        <ElTag size="small" :type="ruleTagType(item.status)">{{ t(base + item.status) }}</ElTag>
        <strong>{{ item.name }}</strong>
        <span v-if="item.object" class="subject">{{ item.object }}</span>
        <ElTag v-if="item.blocking && item.status === 'fail'" type="danger" size="small">{{
          t(base + "blocking")
        }}</ElTag>
        <ElTag v-if="item.parameter_source === 'auxiliary'" type="info" size="small">{{
          t(base + "auxiliary")
        }}</ElTag>
        <slot name="action" :item="item" />
      </header>
      <div v-if="item.facts.length" class="line">
        <span>{{ t(base + "fact") }}</span>
        <div class="facts">
          <div>{{ item.facts[0] }}</div>
          <details v-if="item.facts.length > 1">
            <summary>{{ t(base + "more", { count: item.facts.length - 1 }) }}</summary>
            <ul>
              <li v-for="(fact, i) in item.facts.slice(1)" :key="i">{{ fact }}</li>
            </ul>
          </details>
        </div>
      </div>
      <div v-if="item.suggestion" class="line advice">
        <span>{{ t(base + "action") }}</span>
        <div>{{ item.suggestion }}</div>
      </div>
      <footer v-if="item.location || item.code">
        <span v-if="item.location">{{ item.location }}</span>
        <details v-if="item.code">
          <summary>{{ t(base + "code") }}</summary>
          <code>{{ item.code }}</code>
        </details>
      </footer>
    </article>
  </section>
</template>

<script
  setup
  lang="ts"
  generic="
    T extends Pick<ContractAiRule, 'name' | 'code' | 'facts' | 'status'> &
      Partial<ContractAiRule> & { parameter_source?: string }
  "
>
import { computed, ref, useId, watch } from "vue";
import { useI18n } from "vue-i18n";
import type { ContractAiRule } from "@/api/module_perf/contract-ai";
import { ruleTagType } from "./insight-ai";

const props = defineProps<{ items: T[]; compact?: boolean }>();
const { t } = useI18n();
const base = "module_perf.insightAi.risk.";
const group = useId();
const order = ["all", "fail", "warn", "unassessed", "pass"] as const;
const selected = ref<(typeof order)[number]>("all");
watch(
  () => props.items,
  () => {
    selected.value = "all";
  }
);
const counts = computed(() => {
  const result = { all: props.items.length, fail: 0, warn: 0, unassessed: 0, pass: 0 };
  for (const item of props.items) result[item.status]++;
  return result;
});
const visible = computed(() =>
  props.items
    .map((item, index) => ({ item, index }))
    .filter(({ item }) => selected.value === "all" || item.status === selected.value)
    .sort(
      (a, b) =>
        order.indexOf(a.item.status) - order.indexOf(b.item.status) ||
        Number(!!b.item.blocking) - Number(!!a.item.blocking)
    )
);
</script>

<style scoped>
.ai-rules {
  --accent: var(--el-color-primary);

  display: grid;
  gap: 10px;
  min-width: 0;
  container-type: inline-size;
  font-size: var(--font-size-data);
  line-height: 1.6;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.fail {
  --accent: var(--el-color-danger);
}

.warn {
  --accent: var(--el-color-warning);
}

.unassessed {
  --accent: var(--el-color-info);
}

.pass {
  --accent: var(--el-color-success);
}

.rule-filters {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  margin-bottom: 4px;
}

.filter,
.insight-rule {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.filter {
  position: relative;
  display: flex;
  gap: 4px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  cursor: pointer;
}

.filter input {
  position: absolute;
  width: 1px;
  height: 1px;
  opacity: 0;
}

.filter:focus-within {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}

.filter:hover,
.filter.active {
  background: color-mix(in srgb, var(--accent) 7%, var(--el-bg-color));
  border-color: color-mix(in srgb, var(--accent) 55%, var(--el-border-color));
}

.filter strong {
  font-size: var(--font-size-h2);
  font-variant-numeric: tabular-nums;
  color: color-mix(in srgb, var(--accent) 72%, var(--el-text-color-primary));
}

.insight-rule {
  min-width: 0;
  padding: 13px 16px 10px;
  border-inline-start: 3px solid var(--accent);
}

header,
footer {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 10px;
  align-items: center;
}

header strong {
  font-size: var(--font-size-body);
}

.subject,
footer,
.no-rules {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.line {
  display: grid;
  grid-template-columns: 4em minmax(0, 1fr);
  margin-top: 7px;
}

.line > span {
  color: var(--el-text-color-regular);
}

.advice {
  padding: 6px 10px;
  background: var(--el-fill-color-light);
  border-radius: 6px;
}

footer {
  align-items: start;
  margin-top: 6px;
}

footer details {
  margin-inline-start: auto;
  text-align: end;
}

summary {
  cursor: pointer;
}

.facts summary {
  margin-top: 4px;
  font-size: var(--font-size-caption);
  color: var(--el-color-primary);
}

.facts ul {
  padding-left: 1.2em;
  margin: 4px 0;
  list-style: disc;
}

.facts li + li {
  margin-top: 4px;
}

.compact .insight-rule {
  padding: 8px 10px;
}

.no-rules {
  padding: 18px;
  text-align: center;
}
@container (width < 560px) {
  .filter {
    flex-direction: column;
    padding: 6px 0;
    font-size: var(--font-size-caption);
  }

  .rule-filters {
    gap: 4px;
  }

  .insight-rule {
    padding: 10px;
  }

  .line {
    grid-template-columns: 1fr;
  }
}
</style>
