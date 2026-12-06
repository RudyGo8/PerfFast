<template>
  <div class="flex flex-col">
    <WelcomeBanner class="mb-5" :compact="!canViewStatistics" />
    <template v-if="canViewStatistics">
      <DataStatistics />
      <LoginStatistics />
      <OperationStatistics />
    </template>
    <BusinessPortal v-else />
  </div>
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent } from "vue";
import { checkPerm } from "@/utils/checkPerm";
import WelcomeBanner from "./modules/welcome-banner.vue";
import "./workbench.scss";

defineOptions({ name: "Home", inheritAttrs: false });

const BusinessPortal = defineAsyncComponent(() => import("./modules/BusinessPortal.vue"));
const DataStatistics = defineAsyncComponent(() => import("./modules/data-statistics.vue"));
const LoginStatistics = defineAsyncComponent(() => import("./modules/login-statistics.vue"));
const OperationStatistics = defineAsyncComponent(
  () => import("./modules/operation-statistics.vue")
);

const canViewStatistics = computed(() => checkPerm("module_monitor:dashboard:query"));
</script>
