<script setup>
import { computed, onMounted, onBeforeUnmount, ref } from 'vue';
import { useI18n } from 'vue-i18n';

const props = defineProps({ role: { type: String, required: true } });
const emit = defineEmits(['close']);
const { t } = useI18n();
const sections = computed(() => props.role === 'teacher'
  ? ['groups', 'materials', 'results', 'analytics', 'event']
  : ['assignments', 'schedule', 'results', 'notifications', 'event']);
const index = ref(0);
const current = computed(() => sections.value[index.value]);
const label = key => t(key === 'analytics' ? 'analytics.title' : 'workstation.nav.' + key);
const dialog = ref(null);
const next = () => {
  if (index.value === sections.value.length - 1) emit('close');
  else index.value++;
};
onMounted(() => dialog.value.showModal());
onBeforeUnmount(() => dialog.value?.close());
</script>

<template>
  <dialog ref="dialog" class="interface-guide" aria-labelledby="guide-title" @cancel.prevent="emit('close')">
    <header class="guide-header">
      <h2 id="guide-title">{{ t('guide.title') }}</h2>
      <button type="button" class="guide-skip" @click="emit('close')">{{ t('guide.skip') }}</button>
    </header>
    <p class="guide-navigation">{{ t('guide.navigation') }}</p>
    <div class="guide-layout">
      <ol class="guide-sections" aria-hidden="true">
        <li v-for="(section, i) in sections" :key="section" :class="{ 'guide-current': index === i }">
          <span class="guide-number">{{ i + 1 }}</span>
          <span>{{ label(section) }}</span>
        </li>
      </ol>
      <section class="guide-content" aria-live="polite" aria-atomic="true">
        <span class="guide-step">{{ t('guide.step', { current: index + 1, total: sections.length }) }}</span>
        <h3>{{ label(current) }}</h3>
        <p>{{ t('guide.' + role + '.' + current) }}</p>
      </section>
    </div>
    <footer class="guide-actions">
      <button v-if="index > 0" type="button" class="btn btn-outline-secondary" @click="index--">{{ t('guide.previous') }}</button>
      <button type="button" class="btn btn-primary" autofocus @click="next">{{ t(index === sections.length - 1 ? 'guide.finish' : 'guide.next') }}</button>
    </footer>
  </dialog>
</template>

<style scoped>
.interface-guide { width: min(660px, calc(100vw - 32px)); max-width: none; max-height: calc(100dvh - 32px); padding: 24px; border: 1px solid var(--line); border-radius: var(--radius-lg); color: var(--ink); background: var(--surface); }
.interface-guide::backdrop { background: rgb(16 30 52 / 45%); }
.guide-header { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.guide-header h2 { font-size: 24px; font-weight: 600; line-height: 1.25; margin: 0; }
.guide-skip { border: 0; background: none; color: var(--ink-soft); padding: 12px 0; font-size: 14px; flex-shrink: 0; }
.guide-skip:hover { color: var(--brand-blue-strong); text-decoration: underline; }
.guide-navigation { color: var(--ink-soft); margin: 4px 0 20px; font-size: 14px; line-height: 1.5; }
.guide-layout { display: grid; grid-template-columns: minmax(172px, 1fr) minmax(0, 1.6fr); gap: 24px; border: 1px solid var(--line); border-radius: var(--radius-md); overflow: hidden; }
.guide-sections { list-style: none; padding: 12px; margin: 0; background: var(--surface-muted); display: grid; align-content: start; gap: 4px; }
.guide-sections li { display: flex; align-items: center; gap: 8px; padding: 8px; min-height: 44px; border-radius: var(--radius-md); font-size: 13px; color: var(--ink-soft); }
.guide-sections .guide-current { background: var(--nav-active); color: var(--brand-blue-strong); font-weight: 600; box-shadow: inset 3px 0 var(--brand-blue); }
.guide-number { width: 20px; height: 20px; flex: 0 0 20px; display: grid; place-items: center; color: inherit; font-variant-numeric: tabular-nums; }
.guide-content { padding: 24px 24px 24px 0; min-height: 248px; display: flex; flex-direction: column; justify-content: center; }
.guide-step { font-size: 13px; font-variant-numeric: tabular-nums; color: var(--ink-soft); margin-bottom: 8px; }
.guide-content h3 { font-size: 24px; font-weight: 600; line-height: 1.25; margin: 0 0 12px; }
.guide-content p { margin: 0; font-size: 16px; line-height: 1.6; color: var(--ink); }
.guide-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 20px; }
.guide-actions .btn { min-height: 44px; min-width: 92px; }
@media (max-width: 560px) {
  .interface-guide { padding: 20px; }
  .guide-header h2 { font-size: 22px; }
  .guide-layout { display: block; }
  .guide-sections { display: flex; gap: 4px; padding: 12px 16px; }
  .guide-sections li { flex: 1; padding: 0; min-height: 4px; height: 4px; border-radius: 2px; background: var(--line); }
  .guide-sections li > span { display: none; }
  .guide-sections .guide-current { background: var(--brand-blue); box-shadow: none; }
  .guide-content { padding: 20px 16px; min-height: 224px; justify-content: start; }
  .guide-content h3 { font-size: 22px; }
  .guide-actions .btn { flex: 1; }
}
</style>
