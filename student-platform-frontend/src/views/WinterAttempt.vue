<script setup>
import { computed, ref, onMounted, onBeforeUnmount } from "vue";
import { useRouter } from "vue-router";
import { useI18n } from "vue-i18n";
import {sanitizeInlineRichText} from "@/utils/richText";
import {winterApi,winterError,lastWinterSuccess} from "@/utils/winter";
const props=defineProps({id:[String,Number]});
const router=useRouter(),{locale}=useI18n();const tr=(ru,en)=>locale.value==="en"?en:ru;
const attempt=ref(null),answers=ref({}),index=ref(0),loading=ref(true),saving=ref(false),error=ref(""),confirming=ref(false);
const current=computed(()=>attempt.value?.questions[index.value]);
const enabled=computed(()=>attempt.value?.phase==="active"&&!attempt.value.finished);
const selected=computed(()=>answers.value[current.value?.id]||[]);
const matched=computed(()=>answers.value[current.value?.id]||{});
let timer,queue=Promise.resolve(),dirty=false;
const answered=q=>q.question_type==="matching"?Object.keys(answers.value[q.id]||{}).length===q.left.length:(answers.value[q.id]||[]).length>0;
const count=computed(()=>attempt.value?.questions.filter(answered).length||0);
function plain(html){const el=document.createElement("template");el.innerHTML=sanitizeInlineRichText(html);return el.content.textContent}
function markDirty(){dirty=true;clearTimeout(timer);timer=setTimeout(()=>save(),500)}
function choose(c){
 if(!enabled.value)return;const q=current.value;
 if(q.question_type==="single_choice")answers.value[q.id]=[c];
 else {const now=new Set(answers.value[q.id]||[]);now.has(c)?now.delete(c):now.add(c);answers.value[q.id]=[...now]}
 markDirty();
}
function match(left,right){
 if(!enabled.value)return;const next={...(answers.value[current.value.id]||{})};
 if(!right)delete next[left];else {for(const k of Object.keys(next))if(next[k]===right)delete next[k];next[left]=right}
 answers.value[current.value.id]=next;markDirty();
}
function save(){
 clearTimeout(timer);
 if(!dirty||!enabled.value)return queue;
 dirty=false;const payload=JSON.parse(JSON.stringify(answers.value));
 queue=queue.catch(()=>{}).then(async()=>{try{await winterApi.patch(`attempts/${props.id}/`,{answers:payload});error.value=""}catch(e){dirty=true;error.value=winterError(e,tr)}});
 return queue;
}
async function move(i){await save();index.value=i}
async function leave(){await save();await router.push({name:"student-event",query:{participant:attempt.value?.participant_id}})}
async function submit(force=false){
 if(!enabled.value||saving.value)return;
 if(count.value<attempt.value.questions.length&&!force){confirming.value=true;return}
 saving.value=true;confirming.value=false;clearTimeout(timer);dirty=false;
 try{
  await queue;
  const result=await winterApi.post(`attempts/${props.id}/submit/`,{answers:answers.value,confirm_unanswered:force});
  attempt.value=result;
  if(result.success){lastWinterSuccess.value={participant:result.participant_id};await router.push({name:"student-event",query:{participant:result.participant_id}})}
 }catch(e){error.value=winterError(e,tr)}finally{saving.value=false}
}
onMounted(async()=>{try{attempt.value=await winterApi.get(`attempts/${props.id}/`);answers.value=attempt.value.answers||{}}catch(e){error.value=winterError(e,tr)}finally{loading.value=false}});
onBeforeUnmount(()=>clearTimeout(timer));
</script>
<template>
 <section class="winter-test">
  <button type="button" class="btn btn-outline-secondary btn-sm" @click="leave">← {{tr("К событию","Back to event")}}</button>
  <h1>{{attempt?.title||tr("Новогодний тест","Winter test")}}</h1>
  <div v-if="loading" role="status">{{tr("Загружаем тест…","Loading test…")}}</div><div v-if="error" class="alert alert-warning" role="alert">{{error}}</div>
  <template v-if="attempt&&!loading">
   <div v-if="attempt.finished" class="winter-test-result"><h2>{{attempt.success?tr("Фрагмент восстановлен!","Piece restored!"):tr("Порог не достигнут","Pass mark not reached")}}</h2><strong>{{attempt.correct}} / {{attempt.questions.length}}</strong><p>{{tr("Проходной балл","Pass mark")}}: {{attempt.passing_threshold}}</p><button class="btn btn-primary" type="button" @click="leave">{{tr("Вернуться к событию","Back to event")}}</button></div>
   <template v-else>
    <div class="winter-test-summary"><span>{{tr("Вопрос","Question")}} {{index+1}} / {{attempt.questions.length}}</span><span>{{tr("Ответов","Answered")}} {{count}} / {{attempt.questions.length}}</span></div>
    <div class="winter-test-card" v-if="current">
      <p v-if="current.instruction" class="winter-test-instruction" v-html="sanitizeInlineRichText(current.instruction)"></p>
      <h2 v-html="sanitizeInlineRichText(current.text)"></h2>
      <div class="winter-test-images"><img v-for="image in current.images" :key="image.id" :src="image.url" :alt="image.name"></div>
      <div v-if="current.question_type==='matching'" class="winter-matching">
        <label v-for="left in current.left" :key="left.id"><span v-html="sanitizeInlineRichText(left.text)"></span><select :value="matched[left.id]||''" :disabled="!enabled||saving" @change="match(left.id,$event.target.value)"><option value="">{{tr("Выберите ответ","Choose an answer")}}</option><option v-for="right in current.right" :key="right.id" :value="right.id" :disabled="Object.values(matched).includes(right.id)&&matched[left.id]!==right.id">{{plain(right.text)}}</option></select></label>
      </div>
      <div v-else class="winter-test-choices">
       <label v-for="choice in current.choices" :key="choice.id" :class="{chosen:selected.includes(choice.id)}"><input :type="current.question_type==='single_choice'?'radio':'checkbox'" :checked="selected.includes(choice.id)" :name="'q-'+current.id" :disabled="!enabled||saving" @change="choose(choice.id)"><span v-html="sanitizeInlineRichText(choice.text)"></span></label>
      </div>
    </div>
    <div class="winter-test-nav"><button type="button" class="btn btn-outline-secondary" :disabled="index===0||saving" @click="move(index-1)">← {{tr("Назад","Previous")}}</button>
      <button v-if="index<attempt.questions.length-1" type="button" class="btn btn-primary" :disabled="saving" @click="move(index+1)">{{tr("Далее","Next")}} →</button>
      <button v-else type="button" class="btn btn-primary" :disabled="!enabled||saving" @click="submit()">{{tr("Завершить тест","Submit test")}}</button></div>
    <div class="winter-question-nav"><button v-for="(q,i) in attempt.questions" :key="q.id" type="button" :class="{current:i===index,answered:answered(q)}" @click="move(i)" :disabled="saving">{{i+1}}</button></div>
    <p v-if="!enabled" class="alert alert-warning">{{tr("Событие завершено. Изменить ответы нельзя.","The event has closed. Answers can no longer be changed.")}}</p>
    <div v-if="confirming" role="alertdialog" class="alert alert-warning"><strong>{{tr("Остались вопросы без ответа. Завершить тест?","Some questions are unanswered. Submit anyway?")}}</strong><div class="d-flex gap-2 mt-2"><button class="btn btn-outline-secondary" @click="confirming=false">{{tr("Продолжить","Continue")}}</button><button class="btn btn-primary" @click="submit(true)">{{tr("Завершить","Submit")}}</button></div></div>
   </template>
  </template>
 </section>
</template>
<style scoped>
.winter-test{max-width:780px;margin:auto;color:var(--ink)}.winter-test h1{font-size:28px;margin:15px 0}.winter-test-summary{display:flex;justify-content:space-between;color:var(--ink-soft);font-size:14px;margin-bottom:10px}.winter-test-card{padding:20px;background:var(--surface);border:1px solid var(--line);border-radius:12px}.winter-test-card h2{font-size:21px;line-height:1.45}.winter-test-instruction{color:var(--ink-soft);font-size:14px}.winter-test-images img{display:block;max-width:100%;max-height:300px;object-fit:contain;margin:10px auto}.winter-test-choices{display:grid;gap:9px;margin-top:18px}.winter-test-choices label{display:flex;align-items:start;gap:12px;padding:12px;border:1px solid var(--line);border-radius:9px;cursor:pointer;line-height:1.45}.winter-test-choices label.chosen{background:#e9f0e7;border-color:#648972}.winter-test-choices input{margin-top:4px}.winter-matching label{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px;align-items:center;margin:10px 0}.winter-matching select{min-width:0;padding:9px;border:1px solid var(--line);border-radius:7px;background:#fff}.winter-test-nav{display:flex;justify-content:space-between;margin-top:14px}.winter-question-nav{display:flex;gap:5px;flex-wrap:wrap;margin-top:15px}.winter-question-nav button{min-width:33px;height:33px;border:1px solid var(--line);background:white;color:var(--ink);border-radius:8px}.winter-question-nav button.answered{background:#e7f0e6}.winter-question-nav button.current{border:2px solid #2a6249}.winter-test-result{background:#f4eee2;border:1px solid #e3d9c3;padding:25px;text-align:center;border-radius:14px}.winter-test-result strong{font-size:32px;color:#2b5743}@media(max-width:800px){.winter-test h1{font-size:23px}.winter-test-card{padding:13px}.winter-test-card h2{font-size:18px}.winter-test-choices label{padding:10px}}
</style>
