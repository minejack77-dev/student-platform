<script setup>
import {computed,ref,onMounted,onBeforeUnmount,watch,nextTick} from "vue";
import {useI18n} from "vue-i18n";
import {winterApi,winterError,statusLabel} from "@/utils/winter";
import { taskCount, passStatus } from "@/utils/winterCopy";
import WinterStress from "@/components/WinterStress.vue";
const {locale}=useI18n(),tr=(ru,en)=>locale.value==="en"?en:ru;
const options=ref({subjects:[],time_zone:"Asia/Yekaterinburg"}),events=ref([]),detail=ref(null),student=ref(null),selectedGroup=ref(null),showForm=ref(false),loading=ref(true),busy=ref(false),error=ref(""),preview=ref(null),confirmLaunch=ref(false);
const form=ref({subject_id:"",history_from:"2026-09-01",history_to:"2026-12-17",starts_at:"",ends_at:"",attempt_limit:null,groups:[]});
const subject=computed(()=>options.value.subjects.find(s=>s.id===Number(form.value.subject_id)));
const group=computed(()=>detail.value?.groups.find(g=>g.id===selectedGroup.value)||detail.value?.groups[0]);
const hasIssues=computed(()=>preview.value?.groups.some(g=>g.issues.length));
const valid=computed(()=>form.value.subject_id&&form.value.history_from&&form.value.history_to&&form.value.starts_at&&form.value.ends_at&&form.value.groups.length&&form.value.groups.every(g=>Number.isInteger(Number(g.threshold))&&Number(g.threshold)>=1)&&(form.value.attempt_limit===null||form.value.attempt_limit===""||(Number.isInteger(Number(form.value.attempt_limit))&&Number(form.value.attempt_limit)>=1)));
const studentPanel=ref(null),extraTarget=ref(""),extraCount=ref(1),granting=ref(false),grantError=ref(""),grantMessage=ref("");
const outstanding=computed(()=>student.value?.tasks.filter(t=>t.original_state!=="passed"&&!t.restored)||[]);
const completed=computed(()=>student.value?.tasks.filter(t=>t.original_state==="passed"||t.restored)||[]);
const exhausted=t=>t.attempt_limit!==null&&t.attempts.length>=t.attempt_limit&&t.attempts.every(a=>a.finished_at);
const canGrant=computed(()=>detail.value?.phase==="active"&&detail.value.attempt_limit!==null&&outstanding.value.length>0);
const validGrant=computed(()=>canGrant.value&&outstanding.value.some(t=>String(t.id)===String(extraTarget.value)||extraTarget.value==="all")&&Number.isInteger(Number(extraCount.value))&&Number(extraCount.value)>=1&&Number(extraCount.value)<=100);
const editingDeadline=ref(false),newDeadline=ref(""),savingDeadline=ref(false),deadlineError=ref(""),deadlineMessage=ref("");
let poll,studentRequest=0,detailRequest=0;
function resetDeadline(){
 editingDeadline.value=false;newDeadline.value="";deadlineError.value="";deadlineMessage.value="";
}
function deadlineInput(value){
 const parts=new Intl.DateTimeFormat("en-GB",{timeZone:options.value.time_zone,year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).formatToParts(new Date(value));
 const p=Object.fromEntries(parts.map(({type,value})=>[type,value]));
 return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
}
function openDeadline(){
 newDeadline.value=deadlineInput(detail.value.ends_at);
 deadlineError.value="";deadlineMessage.value="";editingDeadline.value=true;
}
async function saveDeadline(){
 if(!newDeadline.value||savingDeadline.value)return;
 const eventId=detail.value.id;
 savingDeadline.value=true;deadlineError.value="";deadlineMessage.value="";
 // Ignore any outstanding background refresh from before the mutation.
 ++detailRequest;
 try{
  const result=await winterApi.patch(`teacher/${eventId}/`,{ends_at:newDeadline.value});
  if(detail.value?.id!==eventId)return;
  detail.value={...detail.value,...result};
  events.value=events.value.map(e=>e.id===eventId?{...e,...result}:e);
  editingDeadline.value=false;deadlineMessage.value=tr("Срок события изменён.","Event deadline updated.");
  await loadDetail(eventId,true);
 }catch(e){deadlineError.value=winterError(e,tr)}
 finally{savingDeadline.value=false}
}
function resetGrant(){extraCount.value=1;extraTarget.value="";grantMessage.value="";grantError.value=""}
function closeStudent(){studentRequest++;student.value=null;resetGrant()}
function chooseDefaultTask(){extraTarget.value=String((outstanding.value.find(exhausted)||outstanding.value[0])?.id??"")}

watch(form,()=>{preview.value=null;confirmLaunch.value=false},{deep:true});
function chooseGroup(id,enabled){if(enabled)form.value.groups.push({group_id:id,threshold:""});else form.value.groups=form.value.groups.filter(g=>g.group_id!==id)}
function payload(){return {...form.value,subject_id:Number(form.value.subject_id),attempt_limit:form.value.attempt_limit===""||form.value.attempt_limit===null?null:Number(form.value.attempt_limit),groups:form.value.groups.map(g=>({group_id:g.group_id,threshold:Number(g.threshold)}))}}
async function load(){loading.value=true;error.value="";try{[options.value,events.value]=await Promise.all([winterApi.get("options/"),winterApi.get("teacher/")]);form.value.starts_at=options.value.starts_at;form.value.ends_at=options.value.ends_at;if(events.value.length)await loadDetail(events.value[0].id);else showForm.value=true}catch(e){error.value=winterError(e,tr)}finally{loading.value=false}}
async function loadDetail(id,quiet=false){
 const token=quiet?detailRequest:++detailRequest;
 if(!quiet){closeStudent();resetDeadline()}
 try{
  const result=await winterApi.get(`teacher/${id}/`);
  if(token!==detailRequest||(quiet&&detail.value?.id!==id))return;
  detail.value=result;
  events.value=events.value.map(e=>e.id===result.id?{...e,phase:result.phase,ends_at:result.ends_at}:e);
  if(!result.groups.some(g=>g.id===selectedGroup.value))selectedGroup.value=result.groups[0]?.id;
 }catch(e){if(!quiet&&token===detailRequest)error.value=winterError(e,tr)}
}
async function runPreview(){if(!valid.value||busy.value)return;busy.value=true;error.value="";try{preview.value=await winterApi.post("teacher/preview/",payload())}catch(e){error.value=winterError(e,tr)}finally{busy.value=false}}
async function launch(){if(!preview.value||hasIssues.value||!confirmLaunch.value||busy.value)return;busy.value=true;error.value="";try{const e=await winterApi.post("teacher/",payload());events.value=await winterApi.get("teacher/");showForm.value=false;preview.value=null;confirmLaunch.value=false;await loadDetail(e.id)}catch(e){error.value=winterError(e,tr)}finally{busy.value=false}}
async function openStudent(id){
 const eventId=detail.value.id;
 const token=++studentRequest;
 resetGrant();
 student.value=null;
 try{
  const result=await winterApi.get(`teacher/${eventId}/participants/${id}/`);
  if(token!==studentRequest||detail.value?.id!==eventId)return;
  student.value=result;chooseDefaultTask();
  await nextTick();studentPanel.value?.scrollIntoView({block:"start"});
 }catch(e){if(token===studentRequest)error.value=winterError(e,tr)}
}
async function grantAttempts(){
 if(!validGrant.value||granting.value||!student.value)return;
 const eventId=detail.value.id,participantId=student.value.id,token=studentRequest;
 const count=Number(extraCount.value),target=extraTarget.value==="all"?null:Number(extraTarget.value);
 granting.value=true;grantError.value="";grantMessage.value="";
 try{
  const result=await winterApi.post(`teacher/${eventId}/participants/${participantId}/extra-attempts/`,{outcome_id:target,count});
  if(token!==studentRequest||detail.value?.id!==eventId||student.value?.id!==participantId)return;
  student.value=result.participant;
  if(target!==null&&!outstanding.value.some(t=>t.id===target))chooseDefaultTask();
  grantMessage.value=tr("Дополнительные попытки добавлены.","Extra attempts granted.");
 }catch(e){if(token===studentRequest)grantError.value=winterError(e,tr)}
 finally{granting.value=false}
}
function issueLabel(issue){return ({no_students:tr("В группе нет активных студентов","No active students in this group"),impossible_threshold:tr("Для зачёта указано больше заданий, чем назначено (","Pass requirement exceeds assigned tasks (")+issue.total+")",insufficient_questions:tr("Недостаточно вопросов: ","Insufficient questions: ")+issue.title+" ("+issue.available+"/"+issue.required+")"})[issue.code]||tr("Проверьте настройки группы","Check group settings")}
const displayDate=value=>new Intl.DateTimeFormat(locale.value==="en"?"en-GB":"ru-RU",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",timeZone:options.value.time_zone}).format(new Date(value));
const taskStatus=state=>({passed:tr("Сдано","Passed"),missed:tr("Пропущено","Missed"),failed:tr("Не сдано","Failed"),incomplete:tr("Не завершено","Unfinished")})[state]||state;
onMounted(()=>{load();poll=setInterval(()=>{if(detail.value&&!showForm.value&&!savingDeadline.value)loadDetail(detail.value.id,true)},15000)});onBeforeUnmount(()=>clearInterval(poll));
</script>
<template>
 <section class="winter-teacher">
  <header class="winter-teacher-heading"><div><h1><WinterStress :text="tr('Свет сквозь Мо́рок','Glow Through the Gloom')"/></h1><p>{{tr("Пересдачи за семестр","End-of-term retakes")}}</p></div><button v-if="!showForm" class="btn btn-primary" type="button" @click="showForm=true;closeStudent();resetDeadline()" :disabled="savingDeadline">{{tr("Создать событие","Create event")}}</button><button v-else-if="events.length" class="btn btn-outline-secondary" type="button" @click="showForm=false">{{tr("К событиям","Back to events")}}</button></header>
  <div v-if="loading" role="status">{{tr("Загрузка…","Loading…")}}</div><p v-if="error" class="alert alert-warning" role="alert">{{error}}</p>
  <template v-if="!loading&&showForm">
   <div class="winter-teacher-grid">
    <div class="winter-teacher-card">
     <h2>{{tr("Настройки события","Event settings")}}</h2>
     <label>{{tr("Дисциплина","Course")}}<select v-model="form.subject_id" @change="form.groups=[]"><option disabled value="">{{tr("Выберите дисциплину","Choose a course")}}</option><option v-for="s in options.subjects" :key="s.id" :value="s.id">{{s.name}}</option></select></label>
     <fieldset class="winter-form-section"><legend>{{tr("Какие задания включить","Assignment period")}}</legend>
       <div class="winter-form-grid"><label>{{tr("Назначены с","Assigned from")}}<input type="date" v-model="form.history_from"></label><label>{{tr("По","Through")}}<input type="date" v-model="form.history_to"></label></div>
     </fieldset>
     <fieldset class="winter-form-section"><legend>{{tr("Когда проходит событие","Event dates")}}</legend>
       <div class="winter-form-grid"><label>{{tr("Начало","Opens")}}<input type="datetime-local" v-model="form.starts_at"></label><label>{{tr("Окончание","Closes")}}<input type="datetime-local" v-model="form.ends_at"></label></div>
     </fieldset>
     <p class="winter-teacher-muted">{{tr("Часовой пояс","Time zone")}}: {{options.time_zone}}</p>
     <label>{{tr("Число попыток на тест","Attempts per test")}}<input type="number" min="1" max="100" v-model="form.attempt_limit" :placeholder="tr('Без ограничения','Unlimited')"></label>
     <h2 class="mt-3">{{tr("Группы и условия зачёта","Groups and pass requirements")}}</h2>
     <p class="winter-teacher-muted">{{tr("Укажите число заданий, которое студент должен сдать за выбранный период с учётом пересдач.","Enter how many assigned tasks a student must pass for the period, including retakes.")}}</p>
     <div v-if="!subject" class="winter-teacher-muted">{{tr("Выберите дисциплину выше","Choose a course above")}}</div>
     <div v-for="g in subject?.groups||[]" :key="g.id" class="winter-group-setting"><label><input type="checkbox" :checked="form.groups.some(x=>x.group_id===g.id)" @change="chooseGroup(g.id,$event.target.checked)">{{g.name}}</label><label v-if="form.groups.some(x=>x.group_id===g.id)" class="winter-group-threshold">{{tr("Для зачёта","To pass")}} <input v-model="form.groups.find(x=>x.group_id===g.id).threshold" :aria-label="tr('Число заданий для зачёта в группе ','Tasks required to pass in group ')+g.name" type="number" min="1" step="1"></label></div>
     <button class="btn btn-primary mt-3" type="button" :disabled="!valid||busy" @click="runPreview">{{tr("Проверить настройки","Check settings")}}</button>
    </div>
    <div class="winter-teacher-card">
     <h2>{{tr("Проверка перед запуском","Review before launch")}}</h2>
     <p v-if="!preview" class="winter-teacher-muted">{{tr("Выберите дисциплину и группы, задайте даты и условия зачёта.","Choose the course, groups, dates and pass requirements.")}}</p>
     <template v-else>
      <article v-for="g in preview.groups" :key="g.group_id" class="winter-preview-group"><h3>{{g.name}}</h3><div class="winter-preview-metrics"><span><b>{{g.participants}}</b>{{tr("Студентов","Students")}}</span><span><b>{{g.assignments}}</b>{{tr("Заданий","Tasks")}}</span><span><b>{{g.debts}}</b>{{tr("Несданных заданий","Outstanding tasks")}}</span></div><p>{{tr("Для зачёта","To pass")}}: {{taskCount(g.threshold,locale)}}</p><ul v-if="g.issues.length" class="winter-preview-issues"><li v-for="(issue,i) in g.issues" :key="i">{{issueLabel(issue)}}</li></ul></article>
      <p>{{tr("В день начала события система зафиксирует список заданий и исходные результаты. Пересдачи не изменят прежние попытки.","When the event opens, the system records the assignments and existing results. Retakes do not overwrite earlier attempts.")}}</p>
      <label v-if="!hasIssues" class="winter-confirm"><input type="checkbox" v-model="confirmLaunch">{{tr("Подтверждаю даты, группы и условия зачёта","I confirm the dates, groups and pass requirements")}}</label>
      <button class="btn btn-primary" type="button" :disabled="hasIssues||!confirmLaunch||busy" @click="launch">{{tr("Создать событие","Create event")}}</button>
     </template>
    </div>
   </div>
  </template>
  <template v-if="!loading&&!showForm&&detail">
   <div class="winter-teacher-card mb-3"><label>{{tr("Событие","Event")}}<select :value="detail.id" :disabled="savingDeadline" @change="loadDetail(Number($event.target.value))"><option v-for="event in events" :key="event.id" :value="event.id">{{event.subject}} · {{displayDate(event.starts_at)}} · {{statusLabel(event.phase,tr)}}</option></select></label><div class="winter-teacher-detail-head"><span>{{displayDate(detail.starts_at)}} — {{displayDate(detail.ends_at)}}</span><b>{{statusLabel(detail.phase,tr)}}</b><button v-if="!editingDeadline" type="button" class="btn btn-outline-secondary btn-sm" @click="openDeadline">{{tr("Изменить срок","Change deadline")}}</button></div>
    <form v-if="editingDeadline" class="winter-deadline-form" @submit.prevent="saveDeadline">
     <label>{{tr("Новое окончание события","New event deadline")}}<input v-model="newDeadline" type="datetime-local" required :disabled="savingDeadline"></label>
     <p class="winter-teacher-muted">{{tr("Часовой пояс","Time zone")}}: {{options.time_zone}} · {{tr("Для всех групп события","For all groups in the event")}}</p>
     <p v-if="detail.phase==='closed'" class="winter-teacher-muted">{{tr("После сохранения событие снова откроется. Результаты останутся прежними.","Saving will reopen the event. Existing results will be preserved.")}}</p>
     <div class="winter-deadline-actions"><button type="submit" class="btn btn-primary" :disabled="!newDeadline||savingDeadline">{{tr("Сохранить срок","Save deadline")}}</button><button type="button" class="btn btn-outline-secondary" :disabled="savingDeadline" @click="resetDeadline">{{tr("Отмена","Cancel")}}</button></div>
     <p v-if="deadlineError" class="alert alert-warning mt-2" role="alert">{{deadlineError}}</p>
    </form>
    <p v-if="deadlineMessage" class="alert alert-success mt-2 mb-0" role="status">{{deadlineMessage}}</p>
    <p v-if="detail.phase==='pending'" class="alert alert-warning">{{tr("Событие ещё не началось. Если время начала уже прошло, проверьте доступ к группам и банк вопросов.","The event has not opened. If its start time has passed, check group access and question banks.")}}</p><p v-else-if="detail.phase==='scheduled'" class="winter-teacher-muted">{{tr("В начале события система определит участников и их несданные задания.","The system will determine participants and outstanding tasks when the event opens.")}}</p></div>
   <div class="winter-teacher-card" v-if="group">
    <div class="winter-teacher-detail-head"><div><h2>{{tr("Результаты группы","Group results")}}</h2><p class="winter-teacher-muted">{{tr("Для зачёта","To pass")}}: {{taskCount(group.threshold,locale)}} · {{tr("Всего","Total")}}: {{group.assignments}}</p></div><select v-model="selectedGroup" :aria-label="tr('Группа','Group')" @change="closeStudent"><option v-for="g in detail.groups" :key="g.id" :value="g.id">{{g.name}}</option></select><a class="btn btn-outline-secondary btn-sm" :href="'/api/winter/teacher/'+detail.id+'/export/'">{{tr("Скачать ведомость","Download results")}}</a></div>
    <div class="winter-results-scroll"><table class="table"><thead><tr><th>{{tr("Студент","Student")}}</th><th>{{tr("До события","Before")}}</th><th>{{tr("В событии","Restored")}}</th><th>{{tr("Итого","Total")}}</th><th>{{detail.phase==="closed"?tr("Итог","Outcome"):tr("Зачёт (предварительно)","Provisional result")}}</th></tr></thead><tbody><tr v-for="row in group.rows" :key="row.id"><td><button type="button" class="winter-student-link" @click="openStudent(row.id)">{{row.name}}</button></td><td>{{row.before}}</td><td>{{row.restored}}</td><td>{{row.score}} / {{row.total}}</td><td><span :class="row.passed?'winter-pass':'winter-notyet'">{{passStatus(row.score,group.threshold,detail.phase,locale)}}</span></td></tr></tbody></table></div>
    <p v-if="!group.rows.length" class="winter-teacher-muted">{{tr("Пока нет результатов","No results yet")}}</p>
   </div>
   <div v-if="student" ref="studentPanel" class="winter-teacher-card mt-3 winter-student-panel" :aria-label="tr('Результаты студента','Student results')">
    <div class="winter-teacher-detail-head">
     <div><h2>{{student.name}}</h2><p class="winter-teacher-muted">{{tr("Зачтено","Passed")}}: {{student.score}} / {{student.total}} · {{tr("Осталось","Remaining")}}: {{student.remaining}}</p></div>
     <button type="button" class="btn btn-outline-secondary btn-sm" @click="closeStudent">{{tr("Закрыть","Close")}}</button>
    </div>
    <form v-if="canGrant" class="winter-grant" @submit.prevent="grantAttempts">
     <h3>{{tr("Дополнительные попытки","Extra attempts")}}</h3>
     <div class="winter-grant-fields">
      <label>{{tr("Задание","Task")}}<select v-model="extraTarget" :disabled="granting">
       <option v-for="task in outstanding" :key="task.id" :value="String(task.id)">{{task.title}} · {{task.date}}{{exhausted(task)?tr(" (попытки закончились)"," (no attempts left)"):""}}</option>
       <option v-if="outstanding.length>1" value="all">{{tr("Все несданные задания","All outstanding tasks")}}</option>
      </select></label>
      <label>{{tr("Добавить попыток","Attempts to add")}}<input v-model.number="extraCount" type="number" min="1" max="100" step="1" required :disabled="granting"></label>
      <button type="submit" class="btn btn-primary" :disabled="!validGrant||granting">{{tr("Добавить попытки","Grant attempts")}}</button>
     </div>
     <p v-if="extraTarget==='all'" class="winter-teacher-muted">{{tr("Указанное число попыток будет добавлено к каждому несданному заданию.","The number entered will be added to each outstanding task.")}}</p>
    </form>
    <p v-if="grantError" class="alert alert-warning mt-2" role="alert">{{grantError}}</p>
    <p v-if="grantMessage" class="alert alert-success mt-2" role="status">{{grantMessage}}</p>
    <h3 v-if="outstanding.length" class="winter-task-section">{{tr("Несданные задания","Outstanding tasks")}} · {{outstanding.length}}</h3>
    <article v-for="task in outstanding" :key="task.id" class="winter-preview-group">
     <b>{{task.title}} · {{task.date}}</b>
     <p>{{tr("До события","Before event")}}: {{taskStatus(task.original_state)}}<span v-if="task.original_correct!==null"> ({{task.original_correct}})</span></p>
     <p>{{tr("Попытки","Attempts")}}: {{task.attempts.length}} / {{task.attempt_limit??"∞"}}<span v-if="task.extra_attempts"> · {{tr("Дополнительно","Extra")}}: +{{task.extra_attempts}}</span><span v-if="exhausted(task)" class="winter-limit-reached"> · {{tr("Попытки закончились","No attempts left")}}</span></p>
     <p v-for="a in task.attempts" :key="a.id">{{a.finished_at?displayDate(a.finished_at):tr("Не завершено","Unfinished")}} · {{a.correct??"—"}} / {{a.total}} · {{a.success===true?tr("Сдано","Passed"):a.success===false?tr("Не сдано","Not passed"):"—"}}</p>
    </article>
    <details v-if="completed.length" class="winter-completed">
     <summary>{{tr("Сданные задания","Passed tasks")}} · {{completed.length}}</summary>
     <article v-for="task in completed" :key="task.id" class="winter-preview-group">
      <b>{{task.title}} · {{task.date}}</b>
      <p>{{tr("До события","Before event")}}: {{taskStatus(task.original_state)}}<span v-if="task.original_correct!==null"> ({{task.original_correct}})</span></p>
      <p v-for="a in task.attempts" :key="a.id">{{a.finished_at?displayDate(a.finished_at):tr("Не завершено","Unfinished")}} · {{a.correct??"—"}} / {{a.total}} · {{a.success===true?tr("Сдано","Passed"):a.success===false?tr("Не сдано","Not passed"):"—"}}</p>
     </article>
    </details>
   </div>
  </template>
 </section>
</template>
<style scoped>
.winter-teacher{max-width:1150px;margin:auto;color:var(--ink)}.winter-teacher-heading{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:18px}.winter-teacher-heading h1{font:400 31px Georgia,serif;color:#264e3e;margin:0}.winter-teacher-heading p,.winter-teacher-muted{font-size:13px;color:var(--ink-soft);margin:4px 0}.winter-teacher-grid{display:grid;grid-template-columns:1.1fr 1fr;gap:16px;align-items:start}.winter-teacher-card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:18px;min-width:0}.winter-teacher-card h2{font-size:18px;margin:0 0 12px}.winter-teacher-card label:not(.winter-confirm){display:flex;flex-direction:column;gap:4px;font-size:13px;font-weight:600;margin-bottom:10px}.winter-teacher-card fieldset{min-width:0}.winter-form-section{border:0;padding:0;margin:12px 0}.winter-form-section legend{font-size:14px;font-weight:600;margin:0 0 8px}.winter-teacher-card input:not([type=checkbox]),.winter-teacher-card select{width:100%;min-width:0;padding:8px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);font-size:14px}.winter-form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.winter-group-setting{display:flex;align-items:center;justify-content:space-between;gap:10px;border-top:1px solid var(--line);padding:9px 0}.winter-group-setting label{flex-direction:row!important;align-items:center;gap:8px!important;margin:0!important}.winter-group-setting .winter-group-threshold{flex-direction:column!important;align-items:start;gap:4px!important;font-size:12px}.winter-group-setting input[type=number]{width:96px}.winter-preview-group{padding:9px 0;border-top:1px solid var(--line)}.winter-preview-group h3{font-size:15px}.winter-preview-group p{font-size:13px;margin:4px 0}.winter-preview-metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.winter-preview-metrics span{display:flex;flex-direction:column;color:var(--ink-soft);font-size:12px}.winter-preview-metrics b{font-size:22px;color:#315943}.winter-preview-issues{font-size:13px;color:#934323;margin:5px 0}.winter-confirm{display:flex;align-items:center;gap:8px;font-size:13px;margin:12px 0}.winter-teacher-detail-head{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}.winter-teacher-detail-head select{max-width:180px}.winter-teacher-detail-head h2{margin:0}.winter-results-scroll{overflow-x:auto;margin-top:10px}.winter-results-scroll th,.winter-results-scroll td{white-space:nowrap;font-size:13px;font-variant-numeric:tabular-nums}.winter-pass{color:#387650;background:#e7f1e6;border-radius:6px;padding:4px 8px}.winter-notyet{color:#8c6739;background:#f8eedf;border-radius:6px;padding:4px 8px}.winter-student-link{background:none;border:0;color:#315943;font-weight:600;padding:0;text-align:left;text-decoration:underline;cursor:pointer}@media(max-width:800px){.winter-teacher-grid{grid-template-columns:1fr}.winter-teacher-heading h1{font-size:24px}.winter-teacher-card{padding:12px}.winter-form-grid{gap:8px}.winter-teacher-heading{flex-wrap:wrap}.winter-teacher-card input:not([type=checkbox]),.winter-teacher-card select{min-height:40px;font-size:14px}.winter-teacher-card .winter-form-grid{grid-template-columns:1fr 1fr}}
@media(max-width:520px){.winter-teacher-card .winter-form-section:nth-of-type(2) .winter-form-grid{grid-template-columns:minmax(0,1fr)}.winter-teacher-card .winter-form-grid>label{min-width:0}.winter-teacher-card input{max-width:100%;box-sizing:border-box}}
 .winter-student-panel{scroll-margin-top:80px}
.winter-grant{padding:12px;margin-top:12px;border:1px solid var(--line);border-radius:10px;background:var(--surface)}
.winter-grant h3,.winter-task-section{font-size:15px;font-weight:600;margin:0 0 10px}
.winter-task-section{margin-top:16px}
.winter-grant-fields{display:grid;grid-template-columns:minmax(0,1fr) minmax(100px,130px) auto;align-items:end;gap:10px}
.winter-grant .winter-grant-fields label{margin:0}
.winter-grant-fields button{min-height:38px}
.winter-limit-reached{color:#934323;font-weight:600}
.winter-completed{margin-top:14px;border-top:1px solid var(--line);padding-top:12px}
.winter-completed summary{cursor:pointer;font-weight:600;font-size:14px}
@media(max-width:720px){.winter-grant-fields{grid-template-columns:minmax(0,1fr)}}
.winter-deadline-form{margin-top:12px;padding:12px;border:1px solid var(--line);border-radius:10px}
.winter-deadline-form label{max-width:320px}
.winter-deadline-actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
</style>
