<script setup>
import { computed, ref, onMounted, onBeforeUnmount, watch, nextTick } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute, useRouter } from "vue-router";
import WinterOrnament from "@/components/WinterOrnament.vue";
import WinterTree from "@/components/WinterTree.vue";
import WinterStress from "@/components/WinterStress.vue";
import { winterApi, winterError, treeArt, storyArt, ornamentArt, ornamentStyle, lastWinterSuccess, statusLabel } from "@/utils/winter";
import { taskCount, pieceCount, passStatus } from "@/utils/winterCopy";
import { chapters, noDebtChapter } from "@/utils/winterStory";
import "./WinterEvent.css";
const router=useRouter(),route=useRoute(),{locale}=useI18n();
const tr=(ru,en)=>locale.value==="en"?en:ru;
const data=ref(null),list=ref([]),upcoming=ref([]),id=ref(null),loading=ref(true),busy=ref(false),error=ref("");
const overlay=ref(null),chapter=ref(0),mode=ref("remaining"),selected=ref(null),animate=ref(false);
const dialog=ref(null);let poll,timer,loadSequence=0,previousFocus=null;
const currentChapter=computed(()=>data.value?.debt?Math.min(4,Math.floor(data.value.restored/data.value.debt*4)):4);
const story=computed(()=>data.value?.debt===0?noDebtChapter:chapters[chapter.value]);
const lang=computed(()=>locale.value==="en"?"en":"ru");
const active=computed(()=>data.value?.event.phase==="active");
const showTree=computed(()=>data.value?.remaining===0&&!animate.value);
const pending=computed(()=>data.value?.tasks.filter(t=>!t.restored)||[]);
const nextTask=computed(()=>pending.value.find(t=>t.can_start));
const completeTasks=computed(()=>data.value?.tasks.filter(t=>t.restored)||[]);
const tasks=computed(()=>mode.value==="completed"?completeTasks.value:pending.value);
const countLabel=computed(()=>pieceCount(data.value?.restored, data.value?.debt, lang.value));
const remainingLabel=computed(()=>lang.value==="en"?taskCount(data.value?.remaining,lang.value,true)+" left to pass":"Осталось сдать "+taskCount(data.value?.remaining,lang.value,true));
const courseStatus=computed(()=>passStatus(data.value?.score,data.value?.threshold,data.value?.event.phase,lang.value));
const dateText=d=>new Intl.DateTimeFormat(lang.value==="en"?"en-GB":"ru-RU",{day:"numeric",month:"long",timeZone:"Asia/Yekaterinburg"}).format(new Date(d));
const deadlineText=d=>new Intl.DateTimeFormat(lang.value==="en"?"en-GB":"ru-RU",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",timeZone:data.value?.event.time_zone||"Asia/Yekaterinburg"}).format(new Date(d));
function originalLabel(state){return ({missed:tr("Пропущено","Missed"),failed:tr("Не сдано","Not passed"),incomplete:tr("Не завершено","Unfinished")})[state]||""}
function openOverlay(which){
 previousFocus=document.activeElement;overlay.value=which;nextTick(()=>dialog.value?.focus());
}
function closeOverlay(){overlay.value=null;nextTick(()=>previousFocus?.focus?.({preventScroll:true}));}
function openStory(i=currentChapter.value){chapter.value=Math.min(currentChapter.value,i);openOverlay("story");}
function onKey(e){if(e.key==="Escape"&&overlay.value){closeOverlay();return;}if(e.key==="Tab"&&overlay.value&&dialog.value){
 const elements=Array.from(dialog.value.querySelectorAll('button:not(:disabled),select:not(:disabled),a[href],input:not(:disabled)'));
 if(!elements.length)return;if(e.shiftKey&&document.activeElement===elements[0]){e.preventDefault();elements.at(-1).focus()}else if(!e.shiftKey&&document.activeElement===elements.at(-1)){e.preventDefault();elements[0].focus()}
}}
async function getData(p,{quiet=false}={}){
 const token=++loadSequence;
 if(!quiet){loading.value=true;error.value=""}
 try{
  const fresh=await winterApi.get(`student/${p}/`);
  if(token!==loadSequence)return;
  data.value=fresh;id.value=p;
  if(selected.value!==null&&fresh.tree.some(x=>x.slot===selected.value)){selected.value=null;}
 }catch(e){if(token===loadSequence&&!quiet)error.value=winterError(e,tr)}
 finally{if(token===loadSequence&&!quiet)loading.value=false}
}
async function initial(){
 try{
  const response=await winterApi.get("student/");
  list.value=response.participations;upcoming.value=response.upcoming;
  const wanted=Number(route.query.participant)||lastWinterSuccess.value?.participant;
  const p=list.value.find(p=>p.id===wanted)||list.value.find(p=>p.event.phase==="active")||list.value[0];
  if(p){
   await getData(p.id);
   if(!data.value)return;
   const success=lastWinterSuccess.value;
   lastWinterSuccess.value=null;
   if(success?.participant===p.id&&data.value.restored>0){
    animate.value=true;
    const previous=Math.floor((data.value.restored-1)/Math.max(1,data.value.debt)*4);
    timer=setTimeout(()=>{animate.value=false;if(currentChapter.value>previous)openStory()},matchMedia("(prefers-reduced-motion: reduce)").matches?100:1130);
   }else if(active.value){
    const key="winter-story-seen:"+p.id;
    try{if(!sessionStorage.getItem(key)){sessionStorage.setItem(key,"yes");openStory()}}catch{ /* storage not required */ }
   }
  }
 }catch(e){error.value=winterError(e,tr)}finally{loading.value=false}
}
async function switchParticipant(p){selected.value=null;overlay.value=null;animate.value=false;clearTimeout(timer);await getData(Number(p));}
async function start(task){
 if(!task?.can_start||busy.value)return;
 busy.value=true;error.value="";
 try{
  const a=await winterApi.post(`student/${id.value}/tasks/${task.id}/start/`,{});
  await router.push({name:"winter-attempt",params:{id:a.id},query:{participant:id.value}});
 }catch(e){error.value=winterError(e,tr);await getData(id.value,{quiet:true})}finally{busy.value=false}
}
async function place(){
 if(selected.value===null||busy.value)return;
 busy.value=true;error.value="";
 try{data.value=await winterApi.post(`student/${id.value}/place/`,{slot:selected.value});selected.value=null}
 catch(e){error.value=winterError(e,tr);await getData(id.value,{quiet:true})}
 finally{busy.value=false}
}
onMounted(()=>{initial();document.addEventListener("keydown",onKey);poll=setInterval(()=>{if(id.value&&!busy.value&&!loading.value&&!animate.value)getData(id.value,{quiet:true});else if(!id.value&&!loading.value)initial()},12000)});
onBeforeUnmount(()=>{clearInterval(poll);clearTimeout(timer);document.removeEventListener("keydown",onKey);loadSequence++});
</script>
<template>
  <section class="winter-event" :style="{'--winter-art':`url('${treeArt}')`}">
    <div v-if="loading" class="winter-notice" role="status">{{tr("Загрузка события…","Loading event…")}}</div>
    <p v-if="error" class="winter-error" role="alert">{{error}}</p>
    <template v-if="!loading&&!data">
      <div class="winter-empty"><h1><WinterStress :text="tr('Свет сквозь Мо́рок','Glow Through the Gloom')"/></h1>
        <img :src="storyArt" alt="">
        <template v-if="upcoming.length"><h2>{{tr("Скоро начнётся","Coming soon")}}</h2><p v-for="event in upcoming" :key="event.id">{{event.subject}} · {{dateText(event.starts_at)}}</p></template>
        <p v-else>{{tr("Сейчас нет доступных событий","No events available")}}</p>
      </div>
    </template>
    <template v-if="data">
      <div class="winter-heading"><div>
        <div class="winter-muted">{{data.event.subject}} · {{data.group}}</div>
        <h1><WinterStress :text="tr('Свет сквозь Мо́рок','Glow Through the Gloom')"/></h1>
      </div><div class="winter-date">{{active?tr("До окончания","Ends"):statusLabel(data.event.phase,tr)}}<b>{{deadlineText(data.event.ends_at)}}</b></div></div>
      <label v-if="list.length>1" class="winter-selector">{{tr("Группа и дисциплина","Group and course")}}<select :value="id" @change="switchParticipant($event.target.value)"><option v-for="p in list" :key="p.id" :value="p.id">{{p.event.subject}} · {{p.group}} · {{statusLabel(p.event.phase,tr)}}</option></select></label>
      <div class="winter-grid" :class="{completed:showTree}">
        <WinterTree v-if="showTree" :data="data" :selected="selected" @select="selected=$event"/>
        <div v-else class="winter-workbench">
          <div class="winter-workhead"><h2>{{tr("Моя игрушка","My ornament")}}</h2><b>{{countLabel}}</b></div>
          <div class="winter-stage"><WinterOrnament :ornament="data.ornament" :count="data.debt" :restored="data.restored" :animate="animate" :label="countLabel"/></div>
          <div class="winter-workfoot" role="status"><strong>{{animate?(data.remaining===0?tr("Игрушка собрана","Ornament complete"):tr("Новая деталь","New piece")):active?remainingLabel:tr("Событие завершено","Event closed")}}</strong></div>
        </div>
        <div class="winter-actions">
          <div class="winter-score"><div class="winter-score-top"><div><small>{{tr("Зачтено по дисциплине","Tasks passed")}}</small><strong>{{data.score}} <span>/ {{data.total}}</span></strong></div><b>{{courseStatus}}</b></div>
            <div v-if="!showTree" class="winter-track"><i :style="{width:(data.before/Math.max(1,data.total)*100)+'%'}"></i><i :style="{width:(data.restored/Math.max(1,data.total)*100)+'%'}"></i></div>
            <div class="winter-legend"><span>{{tr("До события","Before")}} {{data.before}}</span><span>{{tr("В событии","During event")}} {{data.restored}}</span><span>{{tr("Для зачёта","To pass")}} {{data.threshold}}</span></div>
          </div>
          <template v-if="showTree">
            <div class="winter-finished"><img :src="ornamentArt(data.ornament)" :style="ornamentStyle(data.ornament)" alt=""><div><h3>{{data.slot!==null?tr("Твоя игрушка на ёлке","Your ornament is on the tree"):tr("Игрушка собрана","Ornament complete")}}</h3><p v-if="data.slot===null">{{active?(selected===null?tr("Выбери место на ёлке","Choose a free spot"):tr("Место выбрано","Spot selected")):tr("Событие завершено","Event closed")}}</p></div></div>
            <button v-if="data.slot===null&&active" type="button" class="winter-primary gold" :disabled="selected===null||busy" @click="place">{{tr("Повесить игрушку","Hang ornament")}}</button>
          </template>
          <template v-else>
            <div class="winter-next" v-if="nextTask"><small>{{tr("Следующее задание","Next task")}}</small><h3 :title="nextTask.title">{{nextTask.title}}</h3><p>{{originalLabel(nextTask.original_state)}}</p></div>
            <p v-else-if="data.remaining>0" class="winter-muted">{{active?tr("Попытки закончились. Обратись к преподавателю.","No attempts left. Contact your teacher."):tr("Событие завершено. Результаты сохранены.","The event is closed. Results are saved.")}}</p>
            <button v-if="nextTask&&active" type="button" class="winter-primary" :disabled="busy||animate" @click="start(nextTask)">{{tr("Начать тест","Start test")}} <span aria-hidden="true">→</span></button>
          </template>
          <div class="winter-quick">
            <button type="button" :disabled="animate" @click="openStory()"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h6a2 2 0 0 1 2 2v14a3 3 0 0 0-3-3H4V5Zm16 0h-6a2 2 0 0 0-2 2v14a3 3 0 0 1 3-3h5V5Z"/></svg>{{tr("История","Story")}}</button>
            <button type="button" :disabled="animate" @click="mode=showTree?'completed':'remaining';openOverlay('tasks')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5H5v16h14V5h-4M9 3h6v4H9V3ZM8 12h8M8 16h5"/></svg>{{tr("Задания","Tasks")}}{{data.remaining?' · '+data.remaining:''}}</button>
            <button type="button" :disabled="animate" @click="openOverlay('tree')"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2l-5 7h3l-5 6h4l-4 5h14l-4-5h4l-5-6h3l-5-7ZM12 20v2"/></svg>{{showTree?tr("Ёлка целиком","Full tree"):tr("Ёлка","Tree")}}</button>
          </div>
        </div>
      </div>
      <Teleport to="body">
        <div v-if="overlay" class="winter-backdrop" @click.self="closeOverlay">
          <section ref="dialog" class="winter-dialog" role="dialog" aria-modal="true" tabindex="-1" :aria-label="overlay==='story'?tr('История','Story'):overlay==='tasks'?tr('Задания','Tasks'):tr('Ёлка группы','Group tree')">
            <button class="winter-close" type="button" :aria-label="tr('Закрыть','Close')" @click="closeOverlay">×</button>
            <template v-if="overlay==='story'">
              <div class="winter-story-art" :style="{backgroundImage:`linear-gradient(0deg,#263a3270,transparent 55%),url('${chapter===4?treeArt:storyArt}')` }">{{data.debt===0?tr("Свет сквозь Мо́рок","Glow Through the Gloom"):tr("Глава ","Chapter ")+(chapter+1)+" / 5"}}</div>
              <div class="winter-dialog-body"><h2><WinterStress :text="story.title[lang]"/></h2><p v-for="(paragraph,i) in story.body[lang].split('\n')" :key="i"><WinterStress :text="paragraph"/></p>
                <div v-if="data.debt" class="winter-chapters"><button v-for="(c,i) in chapters" :key="i" type="button" :disabled="i>currentChapter" :class="{current:i===chapter}" @click="chapter=i" :aria-label="tr('Глава ','Chapter ')+(i+1)">{{i+1}}</button></div>
                <button class="winter-primary" type="button" @click="closeOverlay">{{tr("Продолжить","Continue")}} →</button></div>
            </template>
            <div v-else-if="overlay==='tasks'" class="winter-dialog-body">
              <h2>{{tr("Мои задания","My tasks")}}</h2><div class="winter-filters"><button type="button" :class="{current:mode==='remaining'}" @click="mode='remaining'">{{tr("Осталось","Remaining")}} · {{pending.length}}</button><button type="button" :class="{current:mode==='completed'}" @click="mode='completed'">{{tr("Выполнено","Completed")}} · {{completeTasks.length}}</button></div>
              <div v-if="!tasks.length" class="winter-notice">{{tr("Нет заданий","No tasks")}}</div>
              <article v-for="task in tasks" :key="task.id" class="winter-task-row"><div><b>{{task.title}}</b><small>{{dateText(task.date)}} · {{task.restored?tr("Сдано","Passed"):originalLabel(task.original_state)}}</small><small>{{tr("Попытки","Attempts")}}: {{task.attempts}} / {{task.attempt_limit??"∞"}}</small></div><button v-if="task.can_start&&!task.restored" class="winter-primary" type="button" :disabled="busy" @click="start(task)">{{tr("Начать","Start")}}</button></article>
            </div>
            <div v-else class="winter-dialog-body"><h2>{{tr("Ёлка группы","Group tree")}}</h2><WinterTree :data="data" :selected="selected" full @select="selected=$event"/><button v-if="showTree&&active&&data.slot===null" class="winter-primary gold" type="button" :disabled="selected===null||busy" @click="place();closeOverlay()">{{tr("Повесить игрушку","Hang ornament")}}</button></div>
          </section>
        </div>
      </Teleport>
    </template>
  </section>
</template>
