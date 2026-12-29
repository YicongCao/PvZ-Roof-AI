<script setup lang="ts">
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {parseWitness, download} from './hub'
import {wasm} from './generated'
import {plantName} from './replay'
import Icon from './Icon.vue'

const props=defineProps<{open:boolean}>()
const record=parseWitness(wasm)
const film=wasm.film
const video=ref<HTMLVideoElement>()
const picker=ref<HTMLInputElement>()
const attached=document.documentElement.dataset.film
const url=ref(attached==='true'?'/match.mp4':attached==='preview'?'./match.mp4':'')
const time=ref(0), message=ref(''), ready=ref(false)
const playing=ref(false), speed=ref(5), panel=ref<HTMLElement>()
const canExpand=!!document.fullscreenEnabled
const entries=record.rows.filter((p,i,rows)=>!i || p.flags!==rows[i-1].flags)
const flags=entries.at(-1)!.flags
const list=ref<HTMLElement>()
const current=computed(()=>{
  const rows=record.rows
  for(let i=rows.length-1;i>0;i--) if(rows[i].ms<=time.value*5000)return rows[i]
  return rows[0]
})
const chapter=computed(()=>current.value.flags)
const checkpoint=computed(()=>wasm.details[chapter.value-1])
type Move=typeof wasm.moves[number] & {staticX?:number}
const moves:Move[]=wasm.moves
const highlights=(()=>{
  const first=moves.find(a=>a.kind==='fire')
  if(!first||flags<8)return []
  const points=[{ms:0,label:'开局选卡'},{ms:first.ack,label:'首次开炮'}]
  const guns=moves.filter(a=>a.kind==='plant'&&a.type===47).slice(0,10)
  if(new Set(guns.map(g=>g.r*9+g.c)).size===10)
    points.push({ms:guns[9].ack,label:'建造第 10 门炮'})
  // Keep the later example for tied shifts. Use recorded times rather
  // than a fixed clip list so another film can be indexed as well.
  let largest=0, sample:Move|undefined
  for(const a of moves){
    if(a.kind!=='fire'||a.staticX==null)continue
    const shift=Math.abs(a.x-a.staticX)
    if(shift&&shift>=largest){largest=shift;sample=a}
  }
  if(sample)points.push({ms:sample.ack,label:'预判调整 '+largest+' 像素'})
  const peak=Math.max(...wasm.details.map(p=>p.cannons))
  const dip=wasm.details.slice(Math.floor(flags/2),-1).reverse().find(p=>p.cannons<=peak-2)
  if(dip)points.push({ms:dip.wallMs,label:dip.flags+' 旗 · 剩 '+dip.cannons+' 门炮'})
  const last=record.rows.find(p=>p.stage===film.decks-1&&p.wave===0)
  if(last)points.push({ms:last.ms,label:'最后一次换卡'})
  points.push({ms:entries[flags].ms,label:flags+' 旗结算'})
  return points.sort((a,b)=>a.ms-b.ms)
})()
const focus=ref(attached&&highlights.length?'highlights':'flags')
const groups=[
  {id:'lead',label:'预判改变瞄准点',moves:moves.filter(a=>a.kind==='fire'&&a.staticX!=null&&a.staticX!==a.x)},
  {id:'tree',label:'决策树投放',moves:moves.filter(a=>a.why==='timing tree')},
  {id:'shots',label:'预判开炮',moves:moves.filter(a=>a.why==='predicted impact')},
  {id:'rescue',label:'紧急防守',moves:moves.filter(a=>[2,17,20,27,35].includes(a.type)&&a.why!=='timing tree')},
  {id:'board',label:'阵型调整',moves:moves.filter(a=>a.kind==='shovel'||a.kind==='plant'&&![2,17,20,27,35].includes(a.type))},
].filter(g=>g.moves.length)
const filtered=computed(()=>groups.find(g=>g.id===focus.value)?.moves??[])
const active=computed(()=>{
  if(focus.value==='flags')return chapter.value
  if(focus.value==='highlights'){
    for(let i=highlights.length-1;i>0;i--)if(highlights[i].ms<=time.value*5000)return i
    return 0
  }
  const list=filtered.value, wall=time.value*5000
  let lo=0,hi=list.length
  while(lo<hi) {
    const mid=(lo+hi)>>>1
    if(list[mid].ack<=wall)lo=mid+1
    else hi=mid
  }
  return lo-1
})
const describe=(a:Move)=>focus.value==='lead'?(a.target+1)+' 路 · '+a.staticX+' → '+a.x:
  a.kind==='fire'?'瞄准第 '+(a.target+1)+' 路 · x '+a.x:
  (a.kind==='shovel'?'铲除':plantName(a.type))+' · '+(a.r+1)+' 路 '+(a.c+1)+' 列'
const fmt=(s:number)=>{
  const sec=Math.round(s)
  const h=Math.floor(sec/3600)
  const part=(n:number)=>String(n).padStart(2,'0')
  return (h?h+':':'')+part(Math.floor(sec/60)%60)+':'+part(sec%60)
}
function seek(target:number,offset=0.04) {
  time.value=target===0 ? 0 : Math.min(film.duration, target+offset)
  if(video.value && ready.value) video.value.currentTime=time.value
}
function finalFrame() {
  video.value?.pause()
  focus.value='flags'
  seek(Math.max(entries[flags].ms/5000,film.duration-.28),0)
}
async function toggle() {
  const v=video.value
  if(!v||!ready.value)return
  if(!v.paused){v.pause();return}
  // The verified stream is silent. Embedded viewers can still require
  // the muted flag before allowing play(), even without an audio track.
  v.muted=true
  try {await v.play();message.value=''}
  catch(e) {
    if(!(e instanceof DOMException&&e.name==='AbortError'))message.value='未能播放，请用本机播放器打开。'
  }
}
async function expand() {
  try {
    if(document.fullscreenElement)await document.exitFullscreen()
    else await panel.value?.requestFullscreen()
  } catch {message.value='当前窗口无法全屏。'}
}
function setSpeed(){
  if(video.value)video.value.playbackRate=speed.value/film.speed
}
watch(speed,setSpeed)
function onLoaded() {
  if(!video.value)return
  if(Math.abs(video.value.duration-film.duration)>0.12) {
    message.value='视频时长和记录不匹配。'
    release()
    url.value=''
    return
  }
  ready.value=true
  setSpeed()
  video.value.currentTime=time.value
}
function release(){
  if(url.value.startsWith('blob:')) URL.revokeObjectURL(url.value)
}
function select(file?:File) {
  if(!file)return
  if(picker.value) picker.value.value=''
  if(file.size!==film.bytes) {
    message.value='请选择本次对局的 '+film.name
    return
  }
  release()
  message.value=''
  ready.value=false
  url.value=URL.createObjectURL(file)
}
function update(){
  if(ready.value&&video.value)time.value=video.value.currentTime
}
watch(()=>props.open, open=>{if(!open)video.value?.pause()})
watch([active,focus],()=>{
  const root=list.value, row=root?.querySelector<HTMLElement>('[aria-current="step"]')
  if(!root)return
  if(!row){root.scrollTop=0;return}
  const d=row.getBoundingClientRect().top-root.getBoundingClientRect().top
  if(d<0 || d+row.offsetHeight>root.clientHeight) root.scrollTop+=d-root.clientHeight/2
},{flush:'post'})
onBeforeUnmount(release)
</script>
<template>
  <section class="match">
    <h2>屋顶无尽 · {{flags}} 旗</h2>
    <div class="run-info"><span>Garden Hub WASM</span><span>{{film.decks}} 轮 · {{film.waves}} 波</span>
      <span>{{fmt(film.elapsedMs/1000)}} → {{fmt(film.duration)}}（5×）</span></div>
    <div class="player-grid" :class="{attached:!!url}">
      <div class="film-left" ref="panel">
        <video v-if="url" ref="video" muted playsinline preload="auto" :src="url" aria-label="5 倍速实机录屏"
          @click="toggle" @play="playing=true" @pause="playing=false" @ended="playing=false"
          @loadedmetadata="onLoaded" @timeupdate="update" @seeked="update"
          @error="message='浏览器无法播放该视频，请尝试用本机播放器打开。'"></video>
        <div v-else class="pick-film">
          <button class="primary" type="button" @click="picker?.click()">选择本机录像</button>
          <small>{{film.name}}</small>
        </div>
        <input type="file" ref="picker" hidden accept=".mp4,video/mp4" aria-label="选择本机录像" @change="select(($event.target as HTMLInputElement).files?.[0])"/>
        <p v-if="message" role="alert">{{message}}</p>
        <div class="movie-timing">
          <button type="button" v-if="url" class="primary start" :disabled="!ready" @click="toggle"
            :aria-label="playing?'暂停录像':'播放录像'"><Icon :name="playing?'pause':'play'"/></button>
          <strong>第 {{current.stage+1}} 轮 · {{current.wave?'第 '+current.wave+' 波':'选卡'}}</strong>
          <time>{{fmt(time)}} / {{fmt(film.duration)}}</time>
          <select v-if="url" v-model.number="speed" aria-label="相对实机速度">
            <option v-for="v in [1,2.5,5,10]" :key="v" :value="v">{{v}}×</option>
          </select>
          <button v-if="url && canExpand" class="expand" type="button" aria-label="切换录像全屏" @click="expand">
            <Icon name="expand"/>
          </button>
        </div>
        <input type="range" aria-label="录像事件时间" min="0" step=".01" :max="film.duration" :value="time"
          @input="seek(Number(($event.target as HTMLInputElement).value),0)">
        <div class="run-actions">
          <button type="button" @click="seek(entries[chapter-1].ms/5000)" :disabled="chapter<=0">上一旗</button>
          <b>{{chapter}} / {{flags}} 旗</b>
          <button type="button" @click="seek(entries[chapter+1].ms/5000)" :disabled="chapter>=flags">下一旗</button>
        </div>
        <div v-if="checkpoint" class="at-flag" :title="'取自结算前 '+checkpoint.sampleLagMs+' 毫秒的观察'">
          <strong>第 {{chapter}} 旗结算前</strong>
          <span>阳光 <b>{{checkpoint.sun}}</b></span>
          <span>冰瓜 <b>{{checkpoint.iceMelons}}</b></span>
          <span>加农炮 <b>{{checkpoint.cannons}}</b></span>
          <span>清理车 <b>{{checkpoint.mowers}}</b></span>
          <span>本旗开炮 <b>{{checkpoint.fired}}</b> 次</span>
        </div>
      </div>
      <div class="film-right">
        <select v-model="focus" aria-label="定位旗数或策略动作">
          <option v-if="highlights.length" value="highlights">关键时刻</option>
          <option value="flags">逐旗章节</option>
          <option v-for="g in groups" :key="g.id" :value="g.id">{{g.label}} · {{g.moves.length}}</option>
        </select>
        <div v-if="focus==='lead'" class="aim-key">横坐标　静止假设 → 实际瞄准</div>
        <div class="chapters" ref="list" aria-label="对局章节">
          <template v-if="focus==='highlights'">
            <button v-for="(p,i) in highlights" type="button" :key="p.label" :aria-current="active===i?'step':undefined"
              @click="seek(p.ms/5000)">
              <span>{{p.label}}</span><time>{{fmt(p.ms/5000)}}</time>
            </button>
          </template>
          <template v-else-if="focus==='flags'">
            <button v-for="(row,i) in entries" type="button" :key="row.ms" :aria-current="chapter===row.flags?'step':undefined"
              @click="seek(i?row.ms/5000:0)">
              <span>{{i?'完成 '+row.flags+' 旗':'开局选卡'}}</span><time>{{fmt(i?row.ms/5000:0)}}</time>
            </button>
          </template>
          <template v-else>
            <button v-for="(a,i) in filtered" type="button" :key="a.ms" :aria-current="active===i?'step':undefined"
              @click="seek(a.ack/5000,0.005)">
              <span>{{describe(a)}}</span><time>{{fmt(a.ack/5000)}}</time>
            </button>
          </template>
        </div>
        <div class="film-actions">
          <button type="button" class="outline" @click="finalFrame">看结算</button>
          <button type="button" class="outline" @click="download(record,'roof-'+flags+'-checkpoints.json')">导出逐波记录</button>
        </div>
      </div>
    </div>
  </section>
</template>
<style scoped>
.run-info{margin:8px 0 18px;display:flex;flex-wrap:wrap;gap:0 16px;color:#557069;font-size:13px;line-height:1.65}
.player-grid{display:grid;grid-template-columns:minmax(0,1fr) 224px;gap:20px}
.film-left,.film-right{min-width:0}
video{background:#122830;border-radius:9px;width:100%;display:block;max-height:clamp(265px,90vh - 300px,56vh);aspect-ratio:1280/1020;cursor:pointer}
.film-left:fullscreen{padding:12px;background:#fff;display:flex;flex-direction:column}
.film-left:fullscreen video{flex:1;min-height:0;max-height:none}
.pick-film{display:grid;place-content:center;text-align:center;border:1px dashed #adcbc1;background:#f4f9f7;border-radius:9px;min-height:152px;padding:14px}
.pick-film small{font:12px ui-monospace,monospace;margin-top:12px;color:#637777;word-break:break-all}
.movie-timing,.run-actions,.chapters button{display:flex;justify-content:space-between;align-items:center;gap:10px}
.movie-timing,.run-actions{margin:14px 0 9px;font-size:13px;flex-wrap:wrap}
.movie-timing time,.chapters time{font-variant-numeric:tabular-nums;color:#526969}
.movie-timing time{margin-left:auto}
.movie-timing select{padding:6px 0 6px 7px;background:#edf5f2}
.movie-timing button{height:32px;width:36px;padding:0}
.movie-timing .expand{width:26px}
.film-actions{display:flex;gap:8px}
.film-actions button{flex:auto}
.run-actions button,.film-actions button{font-size:13px;height:34px;padding:0 11px;white-space:nowrap}
.run-actions button{background:#edf5f2}
.at-flag{display:flex;flex-wrap:wrap;gap:6px 15px;font-size:12px;color:#42635d;padding-top:10px;border-top:1px solid var(--line);font-variant-numeric:tabular-nums}
.at-flag strong,.at-flag b{color:#173d38}
input[type=range]{display:block;cursor:pointer;width:100%;margin:0;accent-color:#097260}
.film-right{display:flex;flex-direction:column;gap:10px}
.aim-key{font-size:12px;color:#47655e;padding-inline:6px}
.film-right select{width:100%;background-color:#fff;color:#173d38;border:1px solid var(--line);border-radius:8px;padding:8px 10px;font:inherit;font-size:13px}
.chapters{overflow:auto;max-height:min(36vh,230px);padding:4px;background:#f3f7f6;border-radius:10px}
.attached .chapters{max-height:clamp(215px,90vh - 345px,56vh - 45px)}
.chapters button{width:100%;padding:10px 9px;font-size:13px;font-weight:500;text-align:left;line-height:1.45}
.chapters time{font-size:12px;flex:none}
.chapters button[aria-current=step]{background:#d6f4e9;color:#045542;font-weight:650}
[role=alert]{color:#ad481d}
@media(max-width:690px){
  .player-grid{grid-template-columns:minmax(0,1fr);gap:8px}
  .chapters,.attached .chapters{max-height:27vh}
  .movie-timing{font-size:12px;gap:6px}
  .attached .movie-timing strong{order:5;width:100%}
  .attached .movie-timing time{margin-left:0;margin-right:auto}
  .film-actions{order:-1}
}
</style>
