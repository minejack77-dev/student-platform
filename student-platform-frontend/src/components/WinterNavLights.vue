<script setup>
import { ref, onMounted, onBeforeUnmount, watch, nextTick } from "vue";

const props=defineProps({items:Array,activeKey:String});
const canvas=ref(null);
let observer;
 // Matched pairs: the front-facing arcs of a coil entering and leaving opposite faces.
 // The differing offsets make each button's one loop look individually wrapped.
 const arcs=[
   [[[-.02,.43],[.35,.52],[.65,.37],[.76,-.025]],[[.72,1.025],[.78,.78],[.88,.57],[1.02,.48]]],
   [[[-.02,.24],[.18,.29],[.32,.18],[.33,-.025]],[[.20,1.025],[.61,1.015],[.91,.88],[1.02,.69]]],
   [[[.24,-.025],[.28,.20],[.65,.36],[1.02,.49]],[[-.02,.80],[.13,.83],[.22,.93],[.24,1.025]]],
   [[[-.02,.27],[-.015,.81],[.40,.94],[.95,1.025]],[[.76,-.025],[.76,.17],[.87,.31],[1.02,.38]]],
   [[[-.02,.43],[.25,.45],[.48,.17],[.57,-.025]],[[.70,1.025],[.73,.86],[.85,.76],[1.02,.69]]]
 ];
 const palette=['#d49b3d','#be5b5c','#5a977e','#7498be','#d19a41','#b35a55','#51866e','#6995bf'];
 const bez=(p,t)=>{const u=1-t;return [u*u*u*p[0][0]+3*u*u*t*p[1][0]+3*u*t*t*p[2][0]+t*t*t*p[3][0],u*u*u*p[0][1]+3*u*u*t*p[1][1]+3*u*t*t*p[2][1]+t*t*t*p[3][1]]};
 function draw(){
  const cv=canvas.value;
  const nav=cv?.parentElement;
  if(!nav||!window.matchMedia("(max-width:800px)").matches)return;
  const r=nav.getBoundingClientRect(),W=r.width,H=r.height,dpr=Math.min(3,window.devicePixelRatio||2);
  if(!W||!H)return;
  cv.width=Math.round(W*dpr);cv.height=Math.round(H*dpr);
  const ctx=cv.getContext("2d"); if(!ctx)return; ctx.scale(dpr,dpr);
  let sequence=0;
  const bulbs=[];
  const labels=[...nav.querySelectorAll('.sidebar-link span')].flatMap(el=>{
   const range=document.createRange();range.selectNodeContents(el);
   return [...range.getClientRects()].map(a=>({x:a.x-r.x,y:a.y-r.y,w:a.width,h:a.height}));
  });
  const intersectsLabel=(x,y)=>labels.some(a=>x+2.7>a.x&&x-2.7<a.x+a.w&&y+2.7>a.y&&y-2.7<a.y+a.h);
  function lamp(x,y,nx,ny,col){
   const scale=W<350?.77:.90;
   ctx.save();ctx.translate(x,y);ctx.rotate(Math.atan2(-nx,ny));ctx.scale(scale,scale);
   // Tiny opaque socket, glossy painted glass with a restrained warm glow.
   ctx.fillStyle='#526752';ctx.beginPath();ctx.roundRect(-1.1,-.6,2.2,2.4,.35);ctx.fill();
   ctx.shadowColor=col+'88';ctx.shadowBlur=3.5;
   const g=ctx.createLinearGradient(-2.5,1,2.5,6);g.addColorStop(0,'#fff3d4');g.addColorStop(.28,col);g.addColorStop(1,col);
   ctx.fillStyle=g;ctx.beginPath();ctx.moveTo(-1.45,1.1);
   ctx.bezierCurveTo(-2.7,2.2,-2.45,6.8,0,7.0);
   ctx.bezierCurveTo(2.45,6.8,2.7,2.2,1.45,1.1);ctx.closePath();ctx.fill();
   ctx.shadowBlur=0;ctx.strokeStyle='#fff9';ctx.lineWidth=.55;
   ctx.beginPath();ctx.moveTo(-1.15,2.3);ctx.quadraticCurveTo(-1.8,3.5,-.9,4.65);ctx.stroke();
   ctx.restore();
  }
  function trace(points){
   if(points.length<2)return;
   const cumulative=[0];for(let j=1;j<points.length;j++)cumulative.push(cumulative[j-1]+Math.hypot(points[j][0]-points[j-1][0],points[j][1]-points[j-1][1]));
   const L=cumulative.at(-1);if(L<7)return;
   ctx.lineJoin='round';ctx.lineCap='round';
   ctx.beginPath();ctx.moveTo(...points[0]);for(const p of points.slice(1))ctx.lineTo(...p);
   ctx.strokeStyle='#53644faa';ctx.lineWidth=.95;ctx.stroke();
   // Even physical spacing along curve; the wire itself is always above the UI.
   const n=Math.max(1,Math.round(L/23)),spacing=L/n;
   for(let i=0;i<n;i++){
    const d=spacing*(i+.52);
    let j=1;while(j<cumulative.length-1&&cumulative[j]<d)j++;
    const A=points[j-1],B=points[j],diff=cumulative[j]-cumulative[j-1];if(diff<.001)continue;
    const t=(d-cumulative[j-1])/diff,dx=(B[0]-A[0])/diff,dy=(B[1]-A[1])/diff;
    const x=A[0]+(B[0]-A[0])*t,y=A[1]+(B[1]-A[1])*t;
    if(bulbs.some(q=>Math.hypot(q.x-x,q.y-y)<11))continue;
    let side=(sequence%2===0?1:-1);
    // Only protect screen edges, not the icons or labels.
    let nx=-dy*side,ny=dx*side;
    const suitable=(a,b)=>x+a*5>=3&&x+a*5<=W-3&&y+b*5>=3&&y+b*5<=H-3&&!intersectsLabel(x+a*4.8,y+b*4.8);
    if(!suitable(nx,ny)&&suitable(-nx,-ny)){nx=-nx;ny=-ny;}
    if(!suitable(nx,ny))continue;
    if(x<2||x>W-2||y<2||y>H-2)continue;
    bulbs.push({x,y,nx,ny,col:palette[sequence++%palette.length]});
   }
  }
  [...nav.querySelectorAll('.sidebar-link')].forEach((btn,i)=>{
   const a=btn.getBoundingClientRect(),l=a.left-r.left,t=a.top-r.top,w=a.width,h=a.height;
   for(const q of arcs[i%5]){
    const p=q.map(([x,y])=>[l+x*w,t+y*h]);
    trace(Array.from({length:81},(_,j)=>bez(p,j/80)));
   }
  });
  for(const b of bulbs)lamp(b.x,b.y,b.nx,b.ny,b.col);
 }

onMounted(()=>{
  draw();
  observer=new ResizeObserver(draw);
  observer.observe(canvas.value.parentElement);
});
watch(()=>[props.items,props.activeKey],()=>nextTick(draw));
onBeforeUnmount(()=>observer?.disconnect());
</script>

<template><canvas ref="canvas" class="winter-nav-lights" aria-hidden="true"></canvas></template>

<style scoped>
.winter-nav-lights{display:none}
@media(max-width:800px){
 .winter-nav-lights{display:block;position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:4}
}
</style>
