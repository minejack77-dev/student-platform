<script setup>
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { treeArt, ornamentArt, ornamentStyle, slotCoordinates } from "@/utils/winter";
const props = defineProps({ data: Object, selected: {type:Number,default:null}, full: Boolean });
const emit=defineEmits(["select"]);
const {locale}=useI18n();
const tr=(ru,en)=>locale.value==="en"?en:ru;
const slots=computed(()=>slotCoordinates(props.data.slot_count));
const occupied=computed(()=>new Map(props.data.tree.map(p=>[p.slot,p])));
const allowed=computed(()=>props.data.event.phase==="active"&&props.data.remaining===0&&props.data.slot===null);
const free=computed(()=>slots.value.map((_,i)=>i).filter(i=>!occupied.value.has(i)));
const size=computed(()=>Math.max(17,Math.min(35, 170/Math.sqrt(Math.max(1,props.data.slot_count)))));
</script>
<template>
  <section class="winter-tree" :class="{full}" :style="{'--tree':`url('${treeArt}')`,'--slot-size':size+'px'}" :aria-label="tr('Ёлка группы','Group tree')">
    <div class="winter-tree-hud"><span v-if="!full">{{tr("Ёлка группы","Group tree")}}</span><b :aria-label="tr('Игрушек на ёлке: ','Ornaments on the tree: ')+data.tree.length+' / '+data.slot_count">{{data.tree.length}} / {{data.slot_count}}</b></div>
    <template v-for="(point,i) in slots" :key="i">
      <div v-if="occupied.has(i)" class="winter-tree-slot filled" :class="{mine:occupied.get(i).mine}" :style="{left:point.x+'%',top:point.y+'%'}" :aria-label="occupied.get(i).mine?tr('Моя игрушка','My ornament'):tr('Игрушка','Ornament')" role="img">
        <img :src="ornamentArt(occupied.get(i).ornament)" :style="ornamentStyle(occupied.get(i).ornament)" alt="">
      </div>
      <button v-else-if="allowed" type="button" class="winter-tree-slot empty" :class="{selected:selected===i}" :style="{left:point.x+'%',top:point.y+'%'}" :aria-label="tr('Свободное место ','Free spot ')+(i+1)" :aria-pressed="selected===i" @click="emit('select',i)">
        <img v-if="selected===i" :src="ornamentArt(data.ornament)" :style="ornamentStyle(data.ornament)" alt=""><span v-else aria-hidden="true">+</span>
      </button>
    </template>
    <span v-if="full" class="winter-tree-hint">{{data.slot!==null?tr("Твоя игрушка на ёлке","Your ornament is on the tree"):selected!==null?tr("Место выбрано","Spot selected"):allowed?tr("Выбери свободное место","Choose a free spot"):data.event.phase==="closed"?tr("Событие завершено","Event closed"):tr("Собери игрушку, чтобы выбрать место","Complete your ornament to choose a spot")}}</span>
    <label v-if="allowed&&data.slot_count>35" class="winter-slot-picker">{{tr("Свободные места","Free spots")}} <select :value="selected ?? ''" @change="emit('select',Number($event.target.value))"><option disabled value="">—</option><option v-for="i in free" :key="i" :value="i">{{i+1}}</option></select></label>
  </section>
</template>
<style scoped>
.winter-tree{position:relative;isolation:isolate;width:100%;height:clamp(390px,calc(100dvh - 225px),570px);background:#b3a4ab var(--tree) center/100% 100% no-repeat;border-radius:16px;overflow:hidden;box-shadow:inset 0 -36px 35px -25px #273d3077}
.winter-tree-hud{position:absolute;left:10px;right:10px;top:10px;z-index:3;display:flex;justify-content:space-between;pointer-events:none}
.winter-tree-hud>*{font-size:12px;padding:4px 8px;border-radius:8px;background:#fdf7e8ed;color:#24493a;font-weight:600}.winter-tree-hud>b{margin-left:auto;font-variant-numeric:tabular-nums}
.winter-tree-slot{position:absolute;transform:translate(-50%,-50%);width:var(--slot-size);height:var(--slot-size);display:grid;place-items:center;z-index:2;border-radius:50%;padding:0;line-height:1}
.winter-tree-slot img{height:100%;width:100%;object-fit:contain;filter:drop-shadow(0 1px 2px #3a34294d)}
.winter-tree-slot.filled.mine{outline:2px solid #fbdf9a;outline-offset:2px;box-shadow:0 0 10px #f7d783b3}
.winter-tree-slot.empty{background:#344b3b99;border:1.5px dashed #f3d9a5;color:#fce4b1;font-size:18px;cursor:pointer}
.winter-tree-slot.empty:hover,.winter-tree-slot.selected{background:#f3dba34d;border:2px solid #fff1bf;box-shadow:0 0 8px #ffd88370}.winter-tree-slot:focus-visible{outline:2px solid #fff;outline-offset:2px}
.winter-tree-hint{position:absolute;bottom:8px;left:50%;transform:translateX(-50%);width:max-content;max-width:94%;font-size:12px;padding:4px 8px;background:#244a38e5;color:#fff0ce;border-radius:8px;text-align:center}
.winter-slot-picker{position:absolute;z-index:4;bottom:34px;right:6px;background:#fff8eb;color:#274e3d;padding:3px 7px;border-radius:7px;font-size:11px}
@media(max-width:800px){.winter-tree{height:clamp(230px,calc(100dvh - 438px),385px);border-radius:13px}.winter-tree.full{height:clamp(260px,calc(100dvh - 300px),480px)}.winter-tree-slot{width:min(var(--slot-size),29px);height:min(var(--slot-size),29px)}}
@media(max-width:800px) and (max-height:700px){.winter-tree{height:clamp(170px,calc(100dvh - 448px),252px)}.winter-tree-hud{top:6px;left:6px;right:6px}.winter-tree-hud>*{font-size:11px;padding:4px 8px}}
</style>
