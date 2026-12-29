import { computed, ref, watch, onBeforeUnmount, type Ref } from 'vue'
import { adjacent, viewEvents, type Run } from './replay'

export function useClock(runs:Ref<Run[]>) {
  const clock=ref(0), speed=ref(1), playing=ref(false)
  const end=computed(()=>Math.max(...runs.value.map(r=>r.ticks),0))
  const timeline=computed(()=>Array.from(new Set(runs.value.flatMap(r=>r.frames.map(f=>f.t)))).sort((a,b)=>a-b))
  const events=computed(()=>runs.value.flatMap((run,side)=>viewEvents(run).map(e=>({
    ...e,side:side?'B':'A',
  }))).sort((a,b)=>a.t-b.t))
  const markers=computed(()=>[0,...events.value.map(e=>e.t)])
  let task=0, last=0, start=0
  function stop() {
    playing.value=false
    cancelAnimationFrame(task)
    task=0
  }
  function seek(t:number) {
    stop()
    clock.value=Math.round(Math.max(0,Math.min(end.value,t)))
  }
  function advance(time:number) {
    if (!playing.value) return
    clock.value=Math.min(end.value,start+Math.floor(Math.max(0,time-last)*speed.value/10))
    if (clock.value>=end.value) stop()
    else task=requestAnimationFrame(advance)
  }
  function play() {
    if (playing.value) return stop()
    if (clock.value>=end.value) clock.value=0
    if (!end.value) return
    start=clock.value
    last=performance.now()
    playing.value=true
    task=requestAnimationFrame(advance)
  }
  function step(direction:number, byEvent=false) {
    seek(adjacent(byEvent?markers.value:timeline.value,clock.value,direction))
  }
  watch(speed,()=>{start=clock.value; last=performance.now()})
  onBeforeUnmount(stop)
  return {clock,speed,playing,end,events,markers,stop,seek,play,step}
}
