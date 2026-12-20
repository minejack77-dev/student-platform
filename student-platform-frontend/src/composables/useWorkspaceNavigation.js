import { computed, toValue, ref, watch, onMounted, onBeforeUnmount } from "vue";
import { useRoute } from "vue-router";
import { useI18n } from "vue-i18n";
import { winterApi } from "@/utils/winter";

const sections = {
  teacher: ["groups", "materials", "results", "analytics"],
  student: ["assignments", "schedule", "results", "notifications"],
};

export function getWorkspaceSection(role, value) {
  const available = sections[role] || [];
  return available.includes(value) && value !== "analytics" ? value : available[0];
}

export function useWorkspaceNavigation(role) {
  const route = useRoute();
  const { t } = useI18n();
  const eventVisible = ref(false);
  let timer, sequence = 0;
  async function refreshEvent() {
    const token = ++sequence;
    if (!toValue(role)) { eventVisible.value = false; return; }
    try {
      const data = await winterApi.get("availability/");
      if (token === sequence) eventVisible.value = data.visible;
    } catch { if (token === sequence) eventVisible.value = false; }
  }
  watch(() => toValue(role), refreshEvent, { immediate: true });
  onMounted(() => { timer = setInterval(refreshEvent, 30000); });
  onBeforeUnmount(() => { clearInterval(timer); sequence++; });
  const items = computed(() => {
    const currentRole = toValue(role);
    const result = (sections[currentRole] || []).map((key) => ({
      key, label: t(key === "analytics" ? "analytics.title" : `workstation.nav.${key}`),
      to: key === "analytics" ? { name: "teacher-analytics" } : { name: `${currentRole}-home`, query: { view: key } },
    }));
    if (eventVisible.value || ["student-event", "teacher-event", "winter-attempt"].includes(route.name)) {
      result.push({ key: "event", label: t("workstation.nav.event"), to: { name: `${currentRole}-event` } });
    }
    return result;
  });
  const activeKey = computed(() => {
    const currentRole = toValue(role);
    if (["student-event", "teacher-event", "winter-attempt"].includes(route.name)) return "event";
    if (route.name === `${currentRole}-home`) {
      return getWorkspaceSection(currentRole, route.query.view);
    }
    if (currentRole === "teacher") {
      if (route.name === "teacher-analytics") return "analytics";
      if (["subject-detail", "topic-detail", "task-create", "task-workspace"].includes(route.name)) return "materials";
      if (route.name === "attempt-detail" || route.query.tab === "results") return "results";
      if (["group-overview", "group-details"].includes(route.name)) return "groups";
    }
    // An attempt can be active or completed; avoid guessing its state from its URL.
    return null;
  });
  return { items, activeKey };
}
