<script setup>
import { ref, computed, watch } from "vue";
import { ornamentArt, ornamentStyle } from "@/utils/winter";
const props = defineProps({ ornament: Number, count: Number, restored: Number, animate: Boolean, label: String });
const art = computed(() => ornamentArt(props.ornament));
const fragments = ref([]);
const aspect = ref("3/4");
const dist = (a,b) => (a[0]-b[0])**2+(a[1]-b[1])**2;
function clip(poly,a,b) {
  const vx=b[0]-a[0],vy=b[1]-a[1], c=(b[0]**2+b[1]**2-a[0]**2-a[1]**2)/2;
  const f=p=>vx*p[0]+vy*p[1]-c, out=[];
  for(let i=0;i<poly.length;i++){
    const A=poly[i],B=poly[(i+1)%poly.length],fa=f(A),fb=f(B),inside=fa<=1e-9;
    if(inside)out.push(A);
    if(inside!==(fb<=1e-9)){const t=fa/(fa-fb);out.push([A[0]+(B[0]-A[0])*t,A[1]+(B[1]-A[1])*t]);}
  }
  return out;
}
function calculate(samples,n) {
  if(!n)return [];
  // The common case uses real silhouette-aware Voronoi shards. For a very
  // large debt list, use equal-height stripes (still one unlock per task).
  if(n>100||samples.length<n) return Array.from({length:n},(_,i)=>({poly:`0% ${100-(i+1)*100/n}%,100% ${100-(i+1)*100/n}%,100% ${100-i*100/n}%,0% ${100-i*100/n}%`}));
  let seeds=[samples.reduce((best,a)=>dist(a,[.5,.7])<dist(best,[.5,.7])?a:best,samples[0])];
  const distances=samples.map(a=>dist(a,seeds[0]));
  while(seeds.length<n){
    let best=0;for(let i=1;i<distances.length;i++)if(distances[i]>distances[best])best=i;
    const next=samples[best];seeds.push(next);samples.forEach((p,i)=>distances[i]=Math.min(distances[i],dist(p,next)));
  }
  // A few Lloyd steps make the fragments roughly equal in ink area.
  for(let step=0;step<4;step++){
    const buckets=seeds.map(()=>[]);
    for(const p of samples){let b=0;for(let j=1;j<seeds.length;j++)if(dist(p,seeds[j])<dist(p,seeds[b]))b=j;buckets[b].push(p);}
    seeds=seeds.map((s,i)=>buckets[i].length?[buckets[i].reduce((v,p)=>v+p[0],0)/buckets[i].length,buckets[i].reduce((v,p)=>v+p[1],0)/buckets[i].length]:s);
  }
  const order=seeds.map((_,i)=>i).sort((a,b)=>seeds[b][1]-seeds[a][1]);
  return order.map(i=>{
    let poly=[[0,0],[1,0],[1,1],[0,1]];
    seeds.forEach((b,j)=>{if(j!==i&&poly.length)poly=clip(poly,seeds[i],b)});
    return {poly:poly.map(p=>`${p[0]*100}% ${p[1]*100}%`).join(",")};
  });
}
let request=0;
watch([art,()=>props.count], async () => {
  const token=++request, image=new Image();
  image.src=art.value;
  try{
    await image.decode();
    if(token!==request)return;
    aspect.value=`${image.naturalWidth}/${image.naturalHeight}`;
    const canvas=document.createElement("canvas");canvas.width=40;canvas.height=40;
    const ctx=canvas.getContext("2d",{willReadFrequently:true});ctx.drawImage(image,0,0,40,40);
    const pixels=ctx.getImageData(0,0,40,40).data,samples=[];
    for(let y=0;y<40;y++)for(let x=0;x<40;x++)if(pixels[(y*40+x)*4+3]>180)samples.push([(x+.5)/40,(y+.5)/40]);
    fragments.value=calculate(samples,props.count);
  }catch{fragments.value=calculate([],props.count);}
},{immediate:true});
</script>
<template>
  <div class="winter-ornament" role="img" :aria-label="label" :style="{aspectRatio:aspect, '--ornament':`url('${art}')`, ...ornamentStyle(ornament)}">
    <div class="winter-ghost"></div>
    <div v-for="(piece,index) in fragments.slice(0,restored)" :key="index" class="winter-piece" :class="{fresh:animate&&index===restored-1}" :style="{clipPath:`polygon(${piece.poly})`}"></div>
    <div v-if="restored===count&&!animate" class="winter-piece"></div>
    <div v-if="animate" class="winter-sparks" aria-hidden="true"><i v-for="i in 8" :key="i" :style="{'--i':i}">✦</i></div>
  </div>
</template>
<style scoped>
.winter-ornament{position:relative;height:100%;max-width:85%;max-height:310px;isolation:isolate}
.winter-ghost,.winter-piece{position:absolute;inset:0;background:var(--ornament) center/100% 100% no-repeat}
.winter-ghost{filter:grayscale(1) brightness(1.75);opacity:.23}
.winter-piece.fresh{animation:piece-in 1.05s ease-out both}
.winter-sparks{position:absolute;inset:0;display:grid;place-items:center;pointer-events:none}
.winter-sparks i{position:absolute;font-style:normal;color:#ffe5a4;text-shadow:0 0 12px #ffcb70;animation:spark 1.1s ease-out both;transform:rotate(calc(var(--i)*45deg))}
@keyframes piece-in{0%{opacity:0;filter:brightness(2.7) drop-shadow(0 0 20px #ffd482);transform:scale(.96)}40%{opacity:1;filter:brightness(1.5) drop-shadow(0 0 12px #ffd482)}100%{opacity:1;transform:scale(1);filter:none}}
@keyframes spark{0%{opacity:0;transform:rotate(calc(var(--i)*45deg)) translateY(0)}25%{opacity:1}100%{opacity:0;transform:rotate(calc(var(--i)*45deg)) translateY(-100px)}}
@media(prefers-reduced-motion:reduce){.winter-piece.fresh,.winter-sparks i{animation:none}}
</style>
