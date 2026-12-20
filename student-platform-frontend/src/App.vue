<script setup>
import { computed, ref, onMounted, onBeforeUnmount, watch } from "vue";
import { storeToRefs } from "pinia";
import { useRouter, useRoute } from "vue-router";
import { useI18n } from "vue-i18n";

import { localeOptions, setAppLocale } from "@/i18n";
import { useAuthStore } from "@/stores/auth";
import AppSidebar from "@/components/AppSidebar.vue";
import InterfaceGuide from "@/components/InterfaceGuide.vue";
import { Auth } from "@/api.js";
import WinterLights from "@/components/WinterLights.vue";
import { useWorkspaceNavigation } from "@/composables/useWorkspaceNavigation";

// The event branch enables the temporary reskin; production builds can turn it off independently.
const winterSkin=import.meta.env.VITE_WINTER_LIGHTS !== "false";

const router = useRouter();
const { t, locale } = useI18n();
const authStore = useAuthStore();
const { isAuthenticated, role, user } = storeToRefs(authStore);
const { items: navigationItems, activeKey } = useWorkspaceNavigation(role);
const logoutError = ref("");
const route = useRoute();
const guideOpen = ref(false);
const canShowGuide = computed(() => route.meta.requiresAuth &&
  !['attempt-detail', 'winter-attempt', 'student-event'].includes(route.name));
let claimingUser = null;
watch([user, () => route.name], async () => {
  const currentUser = user.value;
  if (!currentUser) { guideOpen.value = false; return; }
  if (currentUser.guide_pending !== true || claimingUser === currentUser ||
      !canShowGuide.value) return;
  claimingUser = currentUser;
  try {
    const { show } = await Auth.claimGuide();
    if (user.value === currentUser) {
      user.value.guide_pending = false;
      guideOpen.value = show;
    }
  } catch {
    // Leave the guide pending so a later visit can retry without blocking study.
  } finally {
    if (claimingUser === currentUser) claimingUser = null;
  }
}, { immediate: true, flush: 'post' });
watch(() => user.value?.id, () => { guideOpen.value = false; });
const accountOpen = ref(false);
const accountMenu = ref(null);
const accountButton = ref(null);
function closeAccount(event) {
  if (event.type === 'keydown' && event.key === 'Escape' && accountOpen.value) {
    accountOpen.value = false;
    accountButton.value?.focus();
  } else if (event.type === 'pointerdown' && !accountMenu.value?.contains(event.target)) {
    accountOpen.value = false;
  }
}
watch(() => route.fullPath, () => { accountOpen.value = false; });
onMounted(() => { document.addEventListener('pointerdown', closeAccount); document.addEventListener('keydown', closeAccount); });
onBeforeUnmount(() => { document.removeEventListener('pointerdown', closeAccount); document.removeEventListener('keydown', closeAccount); });

const roleLabel = computed(() => {
  if (role.value === "student") {
    return t("app.role.student");
  }
  if (role.value === "teacher") {
    return t("app.role.teacher");
  }
  return t("app.role.guest");
});

const languageOptions = computed(() =>
  localeOptions.map((value) => ({
    value,
    label: value === "ru" ? t("language.russian") : t("language.english"),
  })),
);

const handleLanguageChange = (event) => {
  setAppLocale(event.target.value);
};

const handleLogout = async () => {
  logoutError.value = "";
  try {
    const loggedOut = await authStore.logout();
    if (loggedOut) {
      await router.push({ name: "login" });
    }
  } catch (error) {
    logoutError.value =
      error?.response?.data?.detail ||
      t("app.errors.signOut");
  }
};
</script>

<template>
  <InterfaceGuide v-if="guideOpen && isAuthenticated && canShowGuide" :role="role" @close="guideOpen = false" />
  <div class="app-shell" :class="{ 'has-sidebar': isAuthenticated, 'winter-shell': route.name === 'student-event', 'winter-lights':winterSkin }">
    <a class="skip-link" href="#workspace-main">{{ t('workstation.skip') }}</a>
    <AppSidebar v-if="isAuthenticated" :items="navigationItems" :active-key="activeKey" :role-label="roleLabel" :winter-skin="winterSkin" />
    <div class="workspace-body">
    <header class="topbar">
      <WinterLights v-if="winterSkin" />
      <div class="topbar-inner">
        <router-link v-if="!isAuthenticated" class="brand-link" to="/">
          <div class="brand-glyph" aria-hidden="true">{{ t("app.brandMark") }}</div>
          <div>
            <div class="brand-title">{{ t("app.brandTitle") }}</div>
            <div class="brand-subtitle">{{ t("app.brandSubtitle") }}</div>
          </div>
        </router-link>

        <span v-else class="workspace-label">{{ t('app.brandTitle') }}</span>
        <div ref="accountMenu" class="account-menu">
          <button v-if="isAuthenticated" ref="accountButton" class="account-trigger" type="button" :aria-label="t('workstation.account', { name: user?.username })" :aria-expanded="accountOpen" aria-controls="account-controls" @click="accountOpen = !accountOpen">
            <span class="account-avatar" aria-hidden="true">{{ user?.username?.slice(0, 1).toUpperCase() }}</span>
            <span class="account-name">{{ user?.username }}</span>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m7 10 5 5 5-5" /></svg>
          </button>
        <Transition name="reveal">
        <div v-if="!isAuthenticated || accountOpen" id="account-controls" class="nav-wrap" :class="{ 'account-panel': isAuthenticated }" @focusout="event => { if (event.relatedTarget && !accountMenu?.contains(event.relatedTarget)) accountOpen = false; }">
          <span v-if="isAuthenticated" class="nav-user">{{ user?.username }} · {{ roleLabel }}</span>
          <label class="visually-hidden" for="app-language-select">{{ t("language.label") }}</label>
          <select
            id="app-language-select"
            :value="locale"
            class="form-select form-select-sm"
            @change="handleLanguageChange"
          >
            <option
              v-for="option in languageOptions"
              :key="option.value"
              :value="option.value"
            >
              {{ option.label }}
            </option>
          </select>
          <button v-if="isAuthenticated" class="btn btn-outline-secondary btn-sm" type="button" @click="handleLogout">{{ t("app.nav.signOut") }}</button>
        </div>
        </Transition>
        </div>
      </div>
    </header>

    <main id="workspace-main" class="app-main" tabindex="-1">
      <div class="app-container">
        <div v-if="logoutError" class="alert alert-danger" role="alert">{{ logoutError }}</div>
        <router-view v-slot="{ Component, route: activeRoute }">
          <KeepAlive v-if="['group-overview', 'group-details'].includes(activeRoute.name)" :key="String(activeRoute.params.id)" :max="2">
            <component :is="Component" :key="activeRoute.path" />
          </KeepAlive>
          <component v-else :is="Component" :key="['teacher-home', 'student-home'].includes(activeRoute.name) ? activeRoute.path : activeRoute.fullPath" />
        </router-view>
      </div>
    </main>
    </div>
  </div>
</template>

<style scoped src="./App.css"></style>
