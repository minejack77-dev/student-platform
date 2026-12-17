<script setup>
import { ornamentArt } from "@/utils/winter";

defineProps({ sidebar: Boolean });
const colors = ["#d99b36", "#b94d52", "#508b78", "#5b83bc", "#d9a242"];
function bulbStyle(group, bulb, count, span) {
  const t = (bulb - .5) / count;
  return { left: `${t * 100}%`, top: `${Math.sin(Math.PI * t) * span}px`, "--tilt": `${(.5 - t) * 44}deg`, "--bulb": colors[((group - 1) * count + bulb - 1) % colors.length] };
}
</script>

<template>
  <div class="winter-lights-art" :class="sidebar?'lights-sidebar':'lights-header'" aria-hidden="true">
    <template v-if="sidebar">
      <div v-for="group in 2" :key="group" class="lights-arch mini" :style="{left:(group-1)*50+'%',width:'50.12%'}">
        <i v-for="bulb in 4" :key="bulb" class="lights-bulb" :style="bulbStyle(group,bulb,4,15)"></i>
      </div>
      <span v-for="(ornament,i) in [4,0,1]" :key="ornament" class="lights-hanging" :style="{left:[18,48,81][i]+'%','--thread':(i%2===0?9:5)+'px'}">
        <img :src="ornamentArt(ornament)" alt="">
      </span>
    </template>
    <template v-else>
      <div class="lights-wide">
        <div v-for="group in 6" :key="group" class="lights-arch" :style="{left:(group-1)*100/6+'%',width:100/6+.12+'%'}">
          <i v-for="bulb in 6" :key="bulb" class="lights-bulb" :style="bulbStyle(group,bulb,6,14)"></i>
        </div>
      </div>
      <div class="lights-mobile">
        <div v-for="group in 3" :key="group" class="lights-arch mini" :style="{left:(group-1)*100/3+'%',width:100/3+.12+'%'}">
          <i v-for="bulb in 4" :key="bulb" class="lights-bulb" :style="bulbStyle(group,bulb,4,6)"></i>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.winter-lights-art{position:absolute;pointer-events:none;user-select:none;overflow:hidden}
.lights-header{z-index:1;left:22px;right:215px;top:0;height:38px}
.lights-sidebar{z-index:0;bottom:20px;left:13px;right:13px;height:100px}
.lights-arch{position:absolute;top:-17px;height:34px;border-bottom:1.5px solid #6a7564;border-radius:0 0 50% 50%;box-sizing:border-box}
.lights-bulb{width:9px;height:14px;position:absolute;transform:translate(-50%,17px) rotate(var(--tilt));border-radius:44% 44% 52% 52%;background:linear-gradient(125deg,#ffffffa6 2%,var(--bulb) 48%,var(--bulb));border:1px solid #46453b20;box-shadow:0 0 6px 1px color-mix(in srgb,var(--bulb) 45%,transparent)}
.lights-bulb::before{content:"";position:absolute;top:-4px;left:1px;right:1px;height:5px;border-radius:1px;background:#777a68}
.lights-bulb::after{content:"";position:absolute;top:2px;left:1.4px;width:1.6px;height:5px;background:#fff8;border-radius:100%}
.lights-sidebar .lights-bulb{width:6px;height:10px}
.lights-hanging{position:absolute;top:19px;transform:translateX(-50%);display:flex;flex-direction:column;align-items:center}
.lights-hanging::before{content:"";width:1px;height:12px;background:#a88950}
.lights-hanging img{width:44px;height:42px;object-fit:contain;filter:drop-shadow(0 1px 1px #4f473626)}
.lights-mobile{display:none}
@media(max-width:800px){
 .lights-sidebar,.lights-wide{display:none}
 .lights-mobile{display:block}
 .lights-header{left:0;right:0;top:0;height:20px}
 .lights-arch{top:-10px;height:16px}
 .lights-bulb{width:6px;height:8px;transform:translate(-50%,10px) rotate(var(--tilt));box-shadow:0 0 4px 1px color-mix(in srgb,var(--bulb) 37%,transparent)}
 .lights-bulb::before{height:3px;top:-2px;left:1px;right:1px}
 .lights-bulb::after{display:none}
}
</style>
