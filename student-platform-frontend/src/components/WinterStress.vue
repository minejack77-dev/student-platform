<script setup>
import {computed} from "vue";
const props=defineProps({text:{type:String,default:""}});
const parts=computed(()=>props.text.split(/([оО]\u0301)/g));
</script>
<template><template v-for="(part,i) in parts" :key="i"><span v-if="/^[оО]\u0301$/.test(part)" class="winter-stress">{{part[0]}}<span class="winter-combining">{{part[1]}}</span></span><template v-else>{{part}}</template></template></template>
<style scoped>
.winter-stress{position:relative;display:inline;white-space:nowrap}
.winter-combining{display:inline;font-size:0;line-height:0;letter-spacing:0;color:transparent}
.winter-stress::after{content:"";position:absolute;left:50%;top:.09em;width:.25em;height:.065em;min-height:1px;background:currentColor;transform:translateX(-50%) rotate(-43deg);border-radius:1px;pointer-events:none}
</style>
