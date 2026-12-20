<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { useI18n } from 'vue-i18n';
import { Analytics } from '@/api';
import { apiError } from '@/utils/apiError';
const { t, locale } = useI18n();
const route = useRoute();
const a = (key, data) => t('analytics.' + key, data || {});
const stringParam = key => typeof route.query[key] === 'string' ? route.query[key] : '';
const filters = ref({ group: stringParam('group'), subject: stringParam('subject'), task: stringParam('task'), date_from: stringParam('date_from'), date_to: stringParam('date_to') });
const combinations = ref([]), report = ref(null), applied = ref(null), loading = ref(true), optionsLoading = ref(true);
const error = ref(''), optionsError = ref('');
const tab = ref('overview'), search = ref(''), flagged = ref(false), page = ref(1), expanded = ref(null);
const filtersOpen = ref(false);
let request = 0, refreshTimer;
const tabs = ['overview', 'topics', 'tasks', 'questions', 'students', 'dates'];
const size = 12;
function options(rows, key, label) {
  return [...new Map(rows.filter(r => r[key] != null).map(r => [String(r[key]), { value: String(r[key]), label: label(r) }])).values()]
    .sort((a,b) => a.label.localeCompare(b.label, locale.value, {numeric:true}));
}
const groups = computed(() => options(combinations.value, 'group', r => r.group_name));
const groupRows = computed(() => combinations.value.filter(r => !filters.value.group || String(r.group) === filters.value.group));
const subjects = computed(() => options(groupRows.value, 'subject', r => r.subject_name));
const taskRows = computed(() => groupRows.value.filter(r => !filters.value.subject || String(r.subject) === filters.value.subject));
const tasks = computed(() => options(taskRows.value, 'task', r => a('groupTask', {name:r.task_name,topic:r.topic_name})));
function reconcile() {
  if (filters.value.subject && !subjects.value.some(o => o.value === filters.value.subject)) filters.value.subject = '';
  if (filters.value.task && !tasks.value.some(o => o.value === filters.value.task)) filters.value.task = '';
}
const invalidDate = computed(() => filters.value.date_from && filters.value.date_to && filters.value.date_from > filters.value.date_to);
const dirty = computed(() => JSON.stringify(filters.value) !== JSON.stringify(applied.value));
async function fetchReport() {
  if (invalidDate.value) return;
  const token = ++request;
  const snapshot = {...filters.value};
  loading.value = true; error.value = ''; report.value = null; applied.value = snapshot; filtersOpen.value = false; expanded.value = null; page.value = 1;
  try {
    const data = await Analytics.report(Object.fromEntries(Object.entries(snapshot).filter(([,v])=>v)));
    if (token === request) report.value = data;
  } catch (e) { if (token === request) error.value = apiError(e); }
  finally { if (token === request) loading.value = false; }
}
async function init() {
  optionsLoading.value = true; optionsError.value = '';
  try {
    combinations.value = (await Analytics.options()).combinations;
    // Invalid deep links remain filtered (empty result), never broaden silently.
  } catch (e) { optionsError.value = a('optionsError'); }
  finally { optionsLoading.value = false; }
  await fetchReport();
}
function reset() { filters.value = {group:'',subject:'',task:'',date_from:'',date_to:''}; fetchReport(); }
function chooseTab(key, only=false) { tab.value=key; search.value=''; flagged.value=only; page.value=1; expanded.value=null; }
watch([search,flagged],()=>{ page.value=1; expanded.value=null; });
const rows = computed(() => {
  const source=report.value?.[tab.value] || [];
  const query=search.value.trim().toLocaleLowerCase();
  return source.filter(r=>(!flagged.value || r.attention) && (!query || [r.name,r.text,r.group_name,r.subject_name,r.topic_name,r.task_name,r.date].some(v=>String(v||'').toLocaleLowerCase().includes(query))));
});
const pages = computed(() => Math.max(1,Math.ceil(rows.value.length/size)));
const visible = computed(() => rows.value.slice((page.value-1)*size,page.value*size));
const attentionTopics = computed(() => (report.value?.topics || []).filter(r=>r.attention));
const attentionQuestions = computed(() => (report.value?.questions || []).filter(r=>r.attention));
const attentionStudents = computed(() => (report.value?.students || []).filter(r=>r.attention));
const format = n => new Intl.NumberFormat(locale.value).format(n);
const rate = n => n == null ? a('noRate') : a('rateLabel',{n:format(n)});
const date = v => v ? new Intl.DateTimeFormat(locale.value+'-'+(locale.value==='ru'?'RU':'US'),{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}).format(new Date(v.substring(0,10)+'T00:00:00Z')) : '—';
const range = computed(() => {
  const from = applied.value?.date_from || report.value?.scope.start, to=applied.value?.date_to || report.value?.scope.end;
  return from && to ? (from===to ? date(from) : date(from)+' — '+date(to)) : from ? a('from',{date:date(from)}) : to ? a('to',{date:date(to)}) : a('allDates');
});
const keyOf = r => r.key || [r.group,r.subject,r.id,r.date,r.topic_name].join(':');
const toggle = r => expanded.value = expanded.value === keyOf(r) ? null : keyOf(r);
const historyStatus = h => h.status === 'completed' ? h.passed === true ? a('passed') : h.passed === false ? a('failed') : a('unknown') : a('inProgress');
const print = () => window.print();
const scopeLabels = computed(() => {
  const f=applied.value || filters.value;
  return ['group','subject','task'].map(key=>f[key] ? combinations.value.find(r=>String(r[key])===f[key])?.[key+'_name'] || '—' : a({group:'allGroups',subject:'allSubjects',task:'allTasks'}[key])).join(' · ');
});
const updated = computed(() => report.value?.scope.as_of ? new Intl.DateTimeFormat(locale.value,{hour:'2-digit',minute:'2-digit'}).format(new Date(report.value.scope.as_of)) : '');
async function refreshReport() {
  if (!report.value || loading.value || dirty.value || document.visibilityState !== 'visible') return;
  const token=++request;
  try {
    const data=await Analytics.report(Object.fromEntries(Object.entries(applied.value).filter(([,v])=>v)));
    if(token===request) { report.value=data; page.value=Math.min(page.value,pages.value); }
  } catch { /* Keep the last valid report; its timestamp remains unchanged. */ }
}
onMounted(()=>{init();refreshTimer=window.setInterval(refreshReport,60000);});
onUnmounted(()=>{window.clearInterval(refreshTimer);request++;});
</script>
<template>
  <section class="analytics-view">
    <header class="workspace-heading"><div><h1>{{ a('title') }}</h1><p class="text-muted">{{ a('subtitle') }}</p></div><button v-if="report?.summary.scheduled" class="btn btn-outline-secondary print-button" @click="print">{{ a('export') }}</button></header>
    <form class="surface-card analytics-filters" @submit.prevent="fetchReport">
      <button class="filter-toggle" type="button" @click="filtersOpen=!filtersOpen" :aria-expanded="filtersOpen"><div><b>{{a('filters')}}</b><small>{{scopeLabels}}</small></div><span aria-hidden="true">{{filtersOpen?'−':'+'}}</span></button>
      <div class="filter-body" :class="{open:filtersOpen}">
      <p>{{ a('description') }}</p>
      <div v-if="optionsError" class="alert alert-danger" role="alert">{{ optionsError }} <button type="button" class="btn btn-link" @click="init">{{ a('retry') }}</button></div>
      <div class="filter-grid">
        <label>{{ a('group') }}<select v-model="filters.group" class="form-select" :disabled="optionsLoading" @change="reconcile"><option value="">{{a('allGroups')}}</option><option v-if="filters.group && !groups.some(o=>o.value===filters.group)" :value="filters.group">—</option><option v-for="o in groups" :key="o.value" :value="o.value">{{o.label}}</option></select></label>
        <label>{{ a('subject') }}<select v-model="filters.subject" class="form-select" :disabled="optionsLoading" @change="reconcile"><option value="">{{a('allSubjects')}}</option><option v-if="filters.subject && !subjects.some(o=>o.value===filters.subject)" :value="filters.subject">—</option><option v-for="o in subjects" :key="o.value" :value="o.value">{{o.label}}</option></select></label>
        <label>{{ a('task') }}<select v-model="filters.task" class="form-select" :disabled="optionsLoading"><option value="">{{a('allTasks')}}</option><option v-if="filters.task && !tasks.some(o=>o.value===filters.task)" :value="filters.task">—</option><option v-for="o in tasks" :key="o.value" :value="o.value">{{o.label}}</option></select></label>
        <div class="date-fields"><label>{{a('dateFrom')}}<input v-model="filters.date_from" class="form-control" type="date" :max="filters.date_to||undefined"></label><label>{{a('dateTo')}}<input v-model="filters.date_to" class="form-control" type="date" :min="filters.date_from||undefined"></label></div>
      </div>
      <div class="filter-footer"><small :class="{'text-danger':invalidDate}">{{ invalidDate ? a('invalidDate') : a('datesHint') }}</small><div><button type="button" class="btn btn-outline-secondary" :disabled="loading" @click="reset">{{a('reset')}}</button><button class="btn btn-primary" :disabled="invalidDate||loading||optionsLoading">{{a('filter')}}</button></div></div>
      <small v-if="dirty && !loading" role="status" class="filter-pending">{{a('pending')}}</small>
      </div>
    </form>
    <p v-if="loading" class="surface-card state-card" role="status">{{a('loading')}}</p>
    <div v-else-if="error" class="alert alert-danger" role="alert">{{error}} <button class="btn btn-link" @click="fetchReport">{{a('retry')}}</button></div>
    <template v-else-if="report">
      <div class="report-context"><div class="report-dates"><strong>{{a('scope',{range})}}</strong><small>{{a('updated',{time:updated})}}</small></div><small class="print-scope">{{scopeLabels}}</small><small>{{a('caution')}}</small></div>
      <div v-if="!report.summary.scheduled" class="surface-card state-card"><h2>{{a('empty')}}</h2><p>{{a('emptyHint')}}</p></div>
      <template v-else>
        <div class="summary-grid">
          <div class="surface-card metric"><small>{{a('scheduled')}}</small><strong>{{format(report.summary.scheduled)}}</strong><span>{{a('taskCountHint')}}</span></div>
          <div class="surface-card metric"><small>{{a('completed')}}</small><strong>{{format(report.summary.completed)}}</strong><div class="metric-detail"><span class="green">{{a('passed')}} {{format(report.summary.passed)}}</span><span class="red">{{a('failed')}} {{format(report.summary.failed)}}</span></div><span v-if="report.summary.completed_unknown">{{a('unknown')}}: {{report.summary.completed_unknown}}</span></div>
          <div class="surface-card metric"><small>{{a('accuracy')}}</small><strong>{{rate(report.summary.accuracy)}}</strong><div class="bar"><i :style="{width:(report.summary.accuracy||0)+'%'}"></i></div><span>{{format(report.summary.correct)}} / {{format(report.summary.answered)}} {{a('answered').toLowerCase()}}</span></div>
          <div class="surface-card metric"><small>{{a('noAttempt')}}</small><strong>{{format(report.summary.estimated_no_attempt)}}</strong><span>{{a('inProgress')}}: {{format(report.summary.in_progress+report.summary.abandoned)}}</span><span>{{a('estimates')}}</span></div>
        </div>
        <div class="report-note"><strong>{{a('noAttempt')}}.</strong> {{a('noAttemptHint')}} <span v-if="report.summary.legacy_completed">{{a('legacyHint',{n:report.summary.legacy_completed})}}</span></div>
        <nav class="analysis-tabs" :aria-label="a('title')"><button v-for="k in tabs" :key="k" :class="{active:tab===k}" :aria-current="tab===k?'page':undefined" @click="chooseTab(k)">{{a(k)}}</button></nav>
        <section v-if="tab==='overview'" class="overview-grid">
          <article class="surface-card report-panel"><header><h2>{{a('attentionTitle')}}</h2><p>{{a('attentionRule')}}</p></header>
            <div v-if="!attentionTopics.length&&!attentionQuestions.length" class="state-row">{{a('noAttention')}}</div>
            <template v-if="attentionTopics.length"><h3>{{a('lowTopics')}}</h3><div v-for="r in attentionTopics.slice(0,3)" :key="keyOf(r)" class="overview-row"><div><b>{{r.name}}</b><small>{{r.group_name}} · {{r.subject_name}} · {{a('verifiedTopic',{n:r.verified_answers})}}</small></div><strong class="red">{{rate(r.verified_accuracy)}}</strong></div><button class="text-link" @click="chooseTab('topics',true)">{{a('viewAll')}} ({{attentionTopics.length}})</button></template>
            <template v-if="attentionQuestions.length"><h3>{{a('lowQuestions')}}</h3><div v-for="r in attentionQuestions.slice(0,3)" :key="r.key" class="overview-row"><div><b>{{r.text||a('noText')}}</b><small>{{r.group_name}} · {{r.task_name}} · {{a('sample',{n:r.answered,students:r.students_answered})}}</small></div><strong class="red">{{rate(r.accuracy)}}</strong></div><button class="text-link" @click="chooseTab('questions',true)">{{a('viewAll')}} ({{attentionQuestions.length}})</button></template>
          </article>
          <article class="surface-card report-panel"><header><h2>{{a('studentsToCheck')}}</h2><p>{{a('studentRule')}}</p></header><div v-if="!attentionStudents.length" class="state-row">{{a('noRows')}}</div><div v-for="r in attentionStudents.slice(0,5)" :key="keyOf(r)" class="overview-row"><div><b>{{r.name}}</b><small>{{r.group_name}} · {{r.subject_name}}</small><small>{{a('failed')}}: {{r.failed}} · {{a('noAttempt')}}: {{r.estimated_no_attempt}}</small></div></div><button v-if="attentionStudents.length" class="text-link" @click="chooseTab('students',true)">{{a('viewAll')}} ({{attentionStudents.length}})</button></article>
          <article class="surface-card report-panel wide"><header><h2>{{a('topics')}}</h2></header><div v-if="!report.summary.answered" class="state-row">{{a('noAnswers')}}</div><div v-for="r in report.topics.slice(0,6)" :key="keyOf(r)" class="topic-line"><div><b>{{r.name}}</b><small>{{r.group_name}} · {{r.subject_name}} · {{a('sample',{n:r.answered,students:r.students_answered})}}</small></div><div class="topic-progress"><span>{{rate(r.accuracy)}}</span><div class="bar"><i :class="{warn:r.attention}" :style="{width:(r.accuracy||0)+'%'}"></i></div></div></div><button class="text-link" @click="chooseTab('topics')">{{a('viewAll')}}</button></article>
        </section>
        <section v-else class="surface-card report-panel detail-panel">
          <header class="detail-header"><div><h2>{{a(tab)}}</h2><p>{{tab==='questions'||tab==='topics'? a('attentionRule'): tab==='students'?a('studentRule'):a('datesHint')}}</p></div><div class="detail-controls"><input v-model="search" class="form-control" type="search" :aria-label="a('search')" :placeholder="a('search')"><label v-if="['topics','questions','students'].includes(tab)" class="check"><input v-model="flagged" type="checkbox">{{a('attentionOnly')}}</label></div></header>
          <div v-if="!visible.length" class="state-row">{{a('noRows')}}</div>
          <div v-for="r in visible" :key="keyOf(r)" class="detail-row">
            <div class="row-main"><div class="row-name"><strong>{{tab==='dates'?date(r.date):tab==='questions'?(r.text||a('noText')):r.name}}</strong><small v-if="tab!=='dates'">{{r.group_name}} · {{r.subject_name}}<template v-if="r.topic_name"> · {{r.topic_name}}</template><template v-if="tab==='questions'"> · {{r.task_name}}</template></small>
              <div v-if="r.attention" class="status-chip">{{a('attention')}}</div><small v-else-if="tab==='questions'&&!r.enough_data">{{a('notEnough')}}</small>
              <small v-if="tab==='questions'">{{a(r.verified?'verified':'reconstructed')}}</small><small v-if="tab==='topics'">{{r.verified_answers?a('verifiedTopic',{n:r.verified_answers})+' · '+a('verifiedRate',{rate:rate(r.verified_accuracy)}):a('noVerified')}}</small>
            </div>
            <div class="row-stats"><div v-if="['tasks','students','dates'].includes(tab)" class="stat-cell"><b>{{r.completed}}</b><small>{{a('completed')}}</small></div><div v-if="['tasks','students','dates'].includes(tab)" class="stat-cell"><b>{{r.passed}} / {{r.failed}}</b><small>{{a('passed')}} / {{a('failed')}}</small></div><div v-if="['tasks','students'].includes(tab)" class="stat-cell"><b>{{r.estimated_no_attempt}}</b><small>{{a('noAttempt')}}</small></div><div class="stat-cell"><b :class="{red:r.attention&&tab==='questions'}">{{rate(r.accuracy)}}</b><small>{{r.correct}} / {{r.answered}} {{a('answered').toLowerCase()}}</small></div><div v-if="['topics','questions'].includes(tab)" class="stat-cell"><b>{{r.unanswered}}</b><small>{{a('unanswered')}}</small></div><div v-if="['topics','questions'].includes(tab)" class="stat-cell"><b>{{r.students_answered}}</b><small>{{a('learners')}}</small></div></div>
            <button v-if="['questions','students'].includes(tab)" type="button" class="btn btn-outline-secondary btn-sm detail-toggle" @click="toggle(r)" :aria-expanded="expanded===keyOf(r)">{{a(expanded===keyOf(r)?'hideDetails':'showDetails')}}</button></div>
            <div v-if="expanded===keyOf(r)&&tab==='questions'" class="expanded-detail"><p v-if="r.instruction">{{r.instruction}}</p><p v-if="r.image_count">{{a('image',{n:r.image_count})}}</p><p>{{a('present')}}: {{r.presented}} · {{a('correct')}}: {{r.correct}} · {{a('incorrect')}}: {{r.incorrect}} · {{a('unanswered')}}: {{r.unanswered}} · {{a('ungraded')}}: {{r.ungraded}}</p>
              <h3>{{a(r.type==='matching'?'pairs':'options')}}</h3><div v-if="r.type==='matching'"><div v-for="p in r.pairs" :key="p.id" class="choice-line"><span>{{p.left}} — {{p.right}}</span><strong>{{p.correct}} / {{p.selected}}</strong></div></div>
              <div v-else><div v-for="c in r.choices" :key="c.id" class="choice-line"><span :class="{green:c.correct}">{{c.correct?'✓ ':''}}{{c.text}}<small v-if="c.correct">{{a('correctOption')}}</small></span><div class="choice-result"><div class="bar"><i :class="{correct:c.correct}" :style="{width:(r.presented?Math.min(100,c.selected/r.presented*100):0)+'%'}"></i></div><b>{{c.selected}}</b></div></div><p v-if="!r.choices.length">{{a('noChoices')}}</p><small>{{a('multiHint')}}</small></div>
            </div>
            <div v-if="expanded===keyOf(r)&&tab==='students'" class="expanded-detail"><h3>{{a('attemptHistory')}}</h3><div v-if="!r.attempt_ids.length">{{a('noRows')}}</div><div v-for="h in r.attempt_ids" :key="h.id" class="choice-line"><div><strong>{{h.task}}</strong><small>{{date(h.date)}} · {{historyStatus(h)}}</small></div><router-link :to="{name:'attempt-detail',params:{id:h.id}}">{{a('openAttempt')}}</router-link></div></div>
          </div>
          <div v-if="rows.length>size" class="paging"><small>{{a('viewing',{n:Math.min(page*size,rows.length),total:rows.length})}}</small><div><button class="btn btn-outline-secondary btn-sm" :disabled="page===1" @click="page--;expanded=null">{{a('prev')}}</button><span>{{a('page',{n:page,total:pages})}}</span><button class="btn btn-outline-secondary btn-sm" :disabled="page===pages" @click="page++;expanded=null">{{a('next')}}</button></div></div>
        </section>
        <section class="print-summary">
          <h2>{{a('printed')}}</h2><p>{{scopeLabels}}</p><h3>{{a('topics')}}</h3><table><thead><tr><th>{{a('topics')}}</th><th>{{a('group')}}</th><th>{{a('answered')}}</th><th>{{a('accuracy')}}</th></tr></thead><tbody><tr v-for="r in report.topics" :key="keyOf(r)"><td>{{r.name}}</td><td>{{r.group_name}}</td><td>{{r.answered}}</td><td>{{rate(r.accuracy)}}</td></tr></tbody></table>
          <h3>{{a('lowQuestions')}}</h3><table><thead><tr><th>{{a('questions')}}</th><th>{{a('group')}}</th><th>{{a('answered')}}</th><th>{{a('accuracy')}}</th></tr></thead><tbody><tr v-for="r in attentionQuestions" :key="r.key"><td>{{r.text||a('noText')}}</td><td>{{r.group_name}}</td><td>{{r.answered}}</td><td>{{rate(r.accuracy)}}</td></tr></tbody></table>
          <h3>{{a('studentsToCheck')}}</h3><table><thead><tr><th>{{a('students')}}</th><th>{{a('group')}}</th><th>{{a('failed')}}</th><th>{{a('noAttempt')}}</th></tr></thead><tbody><tr v-for="r in attentionStudents" :key="keyOf(r)"><td>{{r.name}}</td><td>{{r.group_name}}</td><td>{{r.failed}}</td><td>{{r.estimated_no_attempt}}</td></tr></tbody></table>
        </section>
      </template>
    </template>
  </section>
</template>
<style scoped src="./TeacherAnalytics.css"></style>
