<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount } from 'vue'
import { endLabel, enemyName, plantName, frameAt, sec, type Run, type Enemy, type Plant } from './replay'
const props=defineProps<{run:Run; time:number; side:'A'|'B'; lane:number}>()
const emit=defineEmits<{filter:[number]}>()
const el=ref<SVGSVGElement>(), width=ref(740)
const frame=computed(()=>frameAt(props.run,props.time))
const isOver=computed(()=>props.time>=props.run.ticks)
const selected=ref<{id:number;kind:'p'|'e'}|null>(null)
let observer:ResizeObserver
onMounted(()=>{
  observer=new ResizeObserver(([entry])=>{width.value=Math.max(200,Math.round(entry.contentRect.width))})
  observer.observe(el.value!)
})
onBeforeUnmount(()=>observer?.disconnect())
const x=(pos:number)=>29+(width.value-66)*(Math.min(901,Math.max(-191,pos))+200)/1110
const y=(r:number)=>17+r*33
const plantX=(p:Plant)=>x(40+80*p[3])
const enemies=computed(()=>frame.value.enemies)
const front=computed(()=>{
  let leader:Enemy|undefined
  for(const e of enemies.value) if ((props.lane===-1 || e[2]===props.lane) && (!leader || e[3]<leader[3])) leader=e
  return leader
})
const counts=computed(()=>{
  const n=[0,0,0,0,0]
  enemies.value.forEach(e=>n[e[2]]++)
  return n
})
const enemyY=(e:Enemy)=>y(e[2])+((e[0]%5)-2)*4
const rDot=(e:Enemy)=> (width.value<490?2.8:3.6)+(e[4]>1500?1.7:e[6]+e[7]>0?0.65:0)
const plantInfo=(p:Plant)=>plantName(p[1])+' · 第 '+(p[2]+1)+' 路 '+(p[3]+1)+' 列 · '+p[4]+'/'+p[5]+' HP'
const foeInfo=(e:Enemy)=>enemyName(e[1])+' #'+e[0]+' · 第 '+(e[2]+1)+' 路 · X '+e[3]+' · '+e[4]+' HP'+(e[6]+e[7]?' + '+(e[6]+e[7])+' 护甲':'')
const inspected=computed(()=>{
  if (selected.value?.kind==='p') {
    const p=frame.value.plants.find(p=>p[0]===selected.value?.id)
    if(p) return plantInfo(p)
  } else if (selected.value) {
    const e=enemies.value.find(e=>e[0]===selected.value?.id)
    if(e) return foeInfo(e)
  }
  return front.value ? '最前 · '+foeInfo(front.value) : '暂无在场敌人'
})
function filterLane(i:number) {
  selected.value=null
  emit('filter',props.lane===i?-1:i)
}
</script>

<template>
  <section class="track" :class="['side-'+side, {finished:isOver}]" :aria-label="side+' 组 '+run.label">
    <div class="track-head">
      <div class="policy-label">
        <span class="badge">{{ side }}</span><slot/>
      </div>
      <div class="live-stats">
        <span>{{ frame.wave ? '第 '+frame.wave+' 波' : '准备中' }}</span>
        <span>阳光 <b>{{ frame.sun }}</b></span>
        <span>在场 <b>{{ enemies.length }}</b></span>
      </div>
      <div class="end-readout" :class="{ended:isOver}">{{ sec(run.ticks) }} s · {{ endLabel[run.result] }}</div>
    </div>
    <svg ref="el" class="tracks" :viewBox="'0 0 '+width+' 166'" role="img"
         :aria-label="run.label+'，五路在场数量 '+counts.join('，')+'。'+inspected"
         @mouseleave="selected=null">
      <g v-for="(_,r) in counts" :key="r" class="lane" :class="{dim:lane!==-1&&r!==lane}" @click="filterLane(r)">
        <rect :x="22" :y="y(r)-15.25" :width="width-52" height="30.5" rx="4"
              :fill="lane===r?'#284851':r%2===0?'#1d303c':'#1a2c37'"/>
        <text x="10" :y="y(r)+4" class="lane-id">{{ r+1 }}</text>
        <text :x="width-12" :y="y(r)+4" class="lane-count">{{ counts[r] }}</text>
      </g>
      <g pointer-events="none">
        <line v-for="c in 10" :key="c" :x1="x(80*(c-1))" :x2="x(80*(c-1))" y1="1" y2="164"
              stroke="#84a9bf" stroke-opacity=".105" stroke-dasharray="2 3"/>
        <line :x1="x(0)" :x2="x(0)" y1="1" y2="164" stroke="#fa9079" stroke-opacity=".4" stroke-dasharray="3 4"/>
      </g>
      <g v-for="p in frame.plants" :key="'p'+p[0]" class="unit" :class="{dim:lane!==-1&&lane!==p[2]}"
        @mouseenter="selected={kind:'p',id:p[0]}" @click="selected={kind:'p',id:p[0]}">
        <rect v-if="p[1]===33" :x="plantX(p)-6" :y="y(p[2])-6" width="12" height="12" rx="2"
              fill="transparent" stroke="#738b9c" stroke-width="1.2"/>
        <path v-else-if="p[1]===2 || p[1]===20" :transform="'translate('+plantX(p)+' '+y(p[2])+')'"
              d="M-7 0H7M0 -7V7" stroke="#fbce59" stroke-linecap="round" stroke-width="4.3"/>
        <rect v-else :x="plantX(p)-5" :y="y(p[2])-5" width="10" height="10" rx="2"
              :opacity=".4+.6*Math.min(1,p[4]/p[5])" fill="#57dfc7"/>
      </g>
      <g pointer-events="none">
        <rect v-for="(b,i) in frame.shots" :key="i" :x="x(b[2])-3.5" :y="y(b[1])-12" width="7" height="2.3"
              rx="1.1" fill="#9dbfff" :class="{dim:lane!==-1&&lane!==b[1]}"/>
      </g>
      <g v-for="e in enemies" :key="e[0]" class="unit" :class="{dim:lane!==-1&&lane!==e[2]}"
        @mouseenter="selected={kind:'e',id:e[0]}" @click="selected={kind:'e',id:e[0]}">
        <circle :cx="x(e[3])" :cy="enemyY(e)" :r="rDot(e)" fill="#efaf65"
                :opacity="e[0]===front?.[0]?0:.85"/>
      </g>
      <g v-if="front" class="unit" :transform="'translate('+x(front[3])+' '+enemyY(front)+')'"
         @mouseenter="selected={kind:'e',id:front[0]}" @click="selected={kind:'e',id:front[0]}">
        <path d="M-7 0 0 -7 7 0 0 7Z" fill="#ff6e79" stroke="#1d2935" stroke-width="1"/>
      </g>
    </svg>
    <div class="track-note"><span>{{ inspected }}</span><span v-if="isOver">停在终局</span>
      <span v-else>樱桃{{ frame.cd[0] ? '冷却 '+sec(frame.cd[0])+' s' : '无冷却' }}</span>
    </div>
  </section>
</template>
