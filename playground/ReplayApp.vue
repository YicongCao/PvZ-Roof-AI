<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import Icon from './Icon.vue'
import MatchViewer from './MatchViewer.vue'
import TrackBoard from './TrackBoard.vue'
import { eventText, maxBytes, parsePack, sec, type Pack } from './replay'
import { modeName, download, parseWitness, type Witness } from './hub'
import { demos, experiment, tree } from './generated'
import { useClock } from './controls'

const pack=shallowRef<Pack>()
const uploaded=shallowRef<Pack>()
const eventList=ref<HTMLDivElement>()
const selected=ref('0'), a=ref(0), b=ref(1), lane=ref(-1)
const busy=ref(true), error=ref(''), files=ref<HTMLInputElement>(), dialog=ref<HTMLDialogElement>()
const modal=ref<'results'|'witness'|'new'|'movie'>('results')
const opened=ref(false)
const report=shallowRef<Witness>()
const local=document.documentElement.dataset.local==='true'
const newSeed=ref(1), timeA=ref(10.5), timeB=ref(13)
const runs=computed(()=>pack.value ? [pack.value.runs[a.value],pack.value.runs[b.value]].filter(Boolean) : [])
const {clock,speed,playing,end,events,stop,seek,play,step}=useClock(runs)
const delta=computed(()=>runs.value.length===2 ? runs.value[0].ticks-runs.value[1].ticks : 0)
const currentEvent=computed(()=>{
  let t=-1
  for(const e of events.value) if(e.t<=clock.value) t=e.t
  return t
})
const complete=computed(()=>runs.value.every(r=>r.result==='lost'))
watch([currentEvent,events],()=>{
  const list=eventList.value
  if(!list||list.scrollHeight<=list.clientHeight)return
  const active=list.querySelectorAll<HTMLElement>('.active')
  const first=active[0],last=active[active.length-1]
  if(!first||!last) {list.scrollTop=0;return}
  const top=first.getBoundingClientRect().top-list.getBoundingClientRect().top
  const bottom=last.getBoundingClientRect().bottom-list.getBoundingClientRect().bottom
  if(top<0) list.scrollTop+=top
  else if(bottom>0)list.scrollTop+=bottom
},{flush:'post'})
const actionChoices=computed(()=>pack.value?.runs.map((r,i)=>({label:r.label,i})) ?? [])

async function decompress(data:string) {
  const bytes=Uint8Array.from(atob(data),c=>c.charCodeAt(0))
  const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))
  return JSON.parse(await new Response(stream).text())
}
function replacePack(value:unknown, key:string) {
  const verified=parsePack(value)
  stop()
  pack.value=verified
  if(key==='file')uploaded.value=verified
  a.value=0
  b.value=verified.runs.length>1 ? 1 : -1
  lane.value=-1
  selected.value=key
  const action=events.value.find(e=>e.kind==='plant'||e.kind==='reject')
  seek(key==='0'?1650:runs.value[0]?.decision?.t ?? action?.t ?? 0)
}
function message(e:unknown) {
  return e instanceof Error && !(e instanceof SyntaxError || e instanceof TypeError) ?
    e.message : '文件无法读取，请检查格式和内容。'
}
async function loadDemo(key:string) {
  if(busy.value&&pack.value) return
  stop()
  busy.value=true
  error.value=''
  try {replacePack(key==='file'?uploaded.value:await decompress(demos[Number(key)].data),key)}
  catch(e) {error.value=message(e)}
  finally {busy.value=false}
}
function show(name:typeof modal.value) {
  stop()
  modal.value=name
  opened.value=true
  dialog.value?.showModal()
}
async function importFile(file?:File) {
  if(!file||busy.value) return
  stop()
  error.value=''
  busy.value=true
  try {
    if(file.size>maxBytes) throw Error('单份回放上限为 16 MiB，请拆分策略或降低采样率。')
    const value=JSON.parse(await file.text())
    if(value?.format==='garden-roof-checkpoints') {
      report.value=parseWitness(value)
      show('witness')
    } else replacePack(value,'file')
  } catch(e) {error.value=message(e)}
  finally {busy.value=false; if(files.value) files.value.value=''}
}
function switchRun(i:number,index:number) {
  const saved=clock.value
  if(i===0) {
    if(index===b.value) b.value=a.value
    a.value=index
  } else {
    if(index===a.value) a.value=b.value
    b.value=index
  }
  seek(saved)
}
function setLane(r:number) {lane.value=r}
async function runPair() {
  if(!local || busy.value) return
  error.value=''
  busy.value=true
  try {
    const res=await fetch('/api/paired',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({seed:newSeed.value, ticks:[timeA.value,timeB.value].map(t=>Math.round(t*100))})})
    if(!res.ok) throw Error('本机模拟失败，请检查随机种子和两个投放时刻。')
    replacePack(await res.json(),'file')
    dialog.value?.close()
  } catch(e) {error.value=message(e)}
  finally {busy.value=false}
}
function keydown(e:KeyboardEvent) {
  if(e.metaKey||e.ctrlKey||e.altKey||dialog.value?.open||busy.value||!pack.value ||
    (e.target instanceof HTMLElement && e.target.closest('input,select,button,textarea,a'))) return
  if(e.key===' ') {e.preventDefault(); play()}
  else if(e.key==='ArrowLeft'||e.key==='ArrowRight') {e.preventDefault();step(e.key==='ArrowLeft'?-1:1,e.shiftKey)}
}
function visibility(){if(document.hidden)stop()}
onMounted(()=>{
  loadDemo('0')
  if(location.hash==='#movie'||document.documentElement.dataset.film==='preview')show('movie')
  window.addEventListener('keydown',keydown)
  document.addEventListener('visibilitychange',visibility)
})
onBeforeUnmount(()=>{
  window.removeEventListener('keydown',keydown)
  document.removeEventListener('visibilitychange',visibility)
})
</script>
<template>
  <div class="workspace" @dragover.prevent @drop.prevent="importFile($event.dataTransfer?.files[0])">
    <header class="top"><div class="limit top-inner">
      <div class="brand">
        <svg width="31" height="31" viewBox="0 0 32 32" aria-hidden="true">
          <rect height="32" width="32" rx="9" fill="#173b37"/>
          <path d="M8 10H17M16 16H24M8 22H19" stroke="#77ead0" stroke-width="2.5" stroke-linecap="round"/>
          <circle cx="23" cy="10" r="2.1" fill="#f6af66"/><circle cx="9" cy="16" r="2.1" fill="#eefff9"/>
        </svg>
        <strong>Garden Hub</strong><span class="divider">/</span><span>策略回放</span>
      </div>
      <div class="actions">
        <button type="button" class="ghost" :disabled="!pack" @click="pack && download(pack,'roof-'+pack.seed+'.json')"><Icon name="save"/>导出</button>
        <button type="button" class="outline" :disabled="busy" @click="stop();files?.click()"><Icon name="upload"/>导入记录</button>
        <input ref="files" type="file" accept=".json,application/json" aria-label="选择回放或旗数记录" hidden
          @change="importFile(($event.target as HTMLInputElement).files?.[0])"/>
      </div>
    </div></header>
    <main class="limit">
      <section class="titleline">
        <div><h1>{{ modeName }}</h1><div class="source">PvZ-Emulator <code>198b2155</code><i/>预设阵型<i/>{{ pack ? 100/pack.stride : 10 }} Hz</div></div>
        <div class="actions inputs">
          <label class="seed">
            <span>对局</span>
            <select :value="selected" aria-label="选择对局" :disabled="busy" @change="loadDemo(($event.target as HTMLSelectElement).value)">
              <option v-for="(d,i) of demos" :key="d.seed" :value="String(i)">种子 {{ d.seed }} · {{ d.name }}</option>
              <option v-if="uploaded" value="file">种子 {{uploaded.seed}} · 本地记录</option>
            </select>
          </label>
          <button v-if="local" class="primary" type="button" @click="show('new')"><Icon name="add"/>新对照</button>
          <button class="outline" type="button" @click="show('results')"><Icon name="result"/>选时实验</button>
          <button class="outline" type="button" @click="show('movie')"><Icon name="play"/>实机录像</button>
          <button v-if="report" class="outline" type="button" @click="show('witness')">Hub 旗数</button>
        </div>
      </section>
      <div class="error" v-if="error" role="alert">{{error}}<button type="button" aria-label="关闭错误" @click="error=''"><Icon name="close"/></button></div>
      <p v-if="busy && !pack" role="status">正在校验回放…</p>
      <div v-if="pack" class="layout">
        <section class="stage">
          <div class="stage-header">
            <div class="legend">
              <span><i class="square"></i>植物</span><span><i class="pot"></i>花盆</span>
              <span><i class="circle"></i>敌人</span><span><i class="diamond"></i>最前敌人</span>
              <span><i class="dash"></i>飞行物</span><span><b>+</b>爆炸物</span>
            </div>
            <select class="lane-picker" v-model.number="lane" aria-label="突出显示路线"><option :value="-1">全部路线</option>
              <option v-for="i of 5" :key="i" :value="i-1">第 {{ i }} 路</option>
            </select>
          </div>
          <TrackBoard v-for="(run,i) of runs" :key="run.id+'-'+i+'-'+pack.seed" :run="run"
            :lane="lane" :time="clock" :side="i===0?'A':'B'" @filter="setLane">
            <select :value="i===0?a:b" :aria-label="(i===0?'A':'B')+' 组策略'"
                 @change="switchRun(i,Number(($event.target as HTMLSelectElement).value))">
              <option v-for="x of actionChoices" :key="x.i" :value="x.i">{{ x.label }}</option>
            </select>
          </TrackBoard>
          <div class="transport">
            <div class="clockline">
              <div class="buttons">
                <button class="play" type="button" :aria-label="playing?'暂停':clock>=end?'重新播放':'播放'" @click="play">
                  <Icon :name="playing?'pause':'play'"/>
                </button>
                <button type="button" title="上一个事件" aria-label="上一个事件" :disabled="clock===0" @click="step(-1,true)"><Icon name="back"/></button>
                <button type="button" title="上一帧" aria-label="上一帧" :disabled="clock===0" @click="step(-1)"><Icon name="previous"/></button>
                <button type="button" title="下一帧" aria-label="下一帧" :disabled="clock===end" @click="step(1)"><Icon name="next"/></button>
                <button type="button" title="下一个事件" aria-label="下一个事件" :disabled="clock===end" @click="step(1,true)"><Icon name="forward"/></button>
              </div>
              <div class="time"><b>{{ sec(clock) }}</b> / {{ sec(end) }} s</div>
              <select aria-label="播放速度" v-model.number="speed" class="speed">
                <option v-for="v in [0.25,0.5,1,2,4]" :key="v" :value="v">{{v}}×</option>
              </select>
            </div>
            <div class="scrub">
              <div class="rails" aria-hidden="true">
                <div v-for="(r,i) in runs" :key="r.id" class="rail" :class="i?'side-B':'side-A'">
                  <span class="duration" :style="{width:r.ticks/end*100+'%'}"/>
                  <span class="elapsed" :style="{width:Math.min(r.ticks,clock)/end*100+'%'}"/>
                  <i v-for="(e,k) in r.events" :key="k" :class="e.kind" :style="{left:e.t/end*100+'%'}"/>
                  <i v-if="r.decision" class="decision" :style="{left:r.decision.t/end*100+'%'}"/>
                </div>
                <span class="cursor" :style="{left:clock/end*100+'%'}"></span>
              </div>
              <input aria-label="对局时间" type="range" min="0" :max="end" step="1" :value="clock"
                :aria-valuetext="sec(clock)+' 秒'" @input="seek(Number(($event.target as HTMLInputElement).value))">
            </div>
            <div class="ruler"><span v-for="k in 5" :key="k">{{ (end*(k-1)/400).toFixed(1) }} s</span></div>
          </div>
        </section>
        <aside>
          <section class="summary paper">
            <div class="metric-label">{{ runs.length===1?'记录时长':complete?'生存时间差':'记录时长差' }}</div>
            <div class="difference">
              <strong v-if="runs.length===2">{{delta===0?'持平':(delta>0?'A':'B')+' 多 '+sec(Math.abs(delta))+' s'}}</strong>
              <strong v-else>{{ sec(runs[0].ticks) }} s</strong>
            </div>
            <div v-for="(r,i) in runs" :key="r.id" class="comparison" :class="i?'side-B':'side-A'">
              <b>{{i?'B':'A'}}</b><div><span :style="{width:r.ticks/end*100+'%'}"/></div>
              <span>{{sec(r.ticks)}} s</span>
            </div>
          </section>
          <section class="events paper">
            <h2>对局事件 <span>{{ events.length }}</span></h2>
            <div ref="eventList" class="event-list">
              <button v-for="(e,i) in events" :key="i" type="button" class="event" :aria-current="e.t===currentEvent?'step':undefined"
                :class="['side-'+e.side,{active:e.t===currentEvent,failed:e.kind==='reject'}]" @click="seek(e.t)">
                <time>{{ sec(e.t) }}</time><span class="badge">{{e.side}}</span>
                <span class="event-name">{{ eventText(e)[0] }}<small v-if="eventText(e)[1]">{{eventText(e)[1]}}</small></span>
              </button>
            </div>
          </section>
        </aside>
      </div>
    </main>
    <dialog ref="dialog" :class="{cinema:modal==='movie'}" @close="opened=false" @click.self="dialog?.close()">
      <div class="sheet">
        <button aria-label="关闭" class="close" type="button" @click="dialog?.close()"><Icon name="close"/></button>
        <MatchViewer v-if="modal==='movie'" :open="opened" />
        <template v-else-if="modal==='results'">
          <h2>固定投放时点实验</h2>
          <p>预设阵型 · 64 个种子选时 · 64 个独立种子测试</p>
          <table><thead><tr><th>测试策略</th><th>平均存活</th><th>中位数</th><th>被拒</th></tr></thead>
            <tbody><tr v-for="row in experiment.test" :key="row.tick" :class="{highlight:row.tick===experiment.selected}">
              <td>{{ row.tick<0?'不投放':row.tick/100+' 秒' }}{{ row.tick===experiment.selected?' ◀':'' }}</td>
              <td>{{ row.mean.toFixed(3) }} s</td><td>{{ row.median.toFixed(3) }} s</td><td>{{row.reject}}</td>
            </tr></tbody>
          </table>
          <p>训练集选出 10.5 秒。在独立测试中，与 13 秒相比，12 局更久、42 局持平、10 局更短。两者平均差约 0.011 秒。</p>
          <h3>第 9 秒决策树</h3>
          <p>另用 256 个种子训练，再用 128 个种子测试。决策树平均存活 {{ tree.seconds.tree.toFixed(3) }} 秒，同批训练的固定策略（{{tree.fixedTick/100}} 秒）为 {{ tree.seconds.fixed.toFixed(3) }} 秒。决策树 {{tree.treeVsFixed.wins}} 胜、{{tree.treeVsFixed.ties}} 平、{{tree.treeVsFixed.losses}} 负。</p>
          <p>两次模拟实验只测试固定位置的一次投放。完整的 WASM 对局见「实机录像」。</p>
        </template>
        <template v-else-if="modal==='witness' && report">
          <h2>Garden Hub 访客局 · 屋顶</h2>
          <p>最后观测 {{report.rows.at(-1)?.flags}} 旗 · 从开始记录起计时 · 独立于模拟器回放</p>
          <div class="scroll"><table><thead><tr><th>经过时间</th><th>轮次索引</th><th>波次索引</th><th>已完成旗数</th></tr></thead>
            <tbody><tr v-for="(r,i) in report.rows" :key="i"><td>{{(r.ms/1000).toFixed(2)}} s</td><td>{{r.stage}}</td><td>{{r.wave}}</td><td>{{r.flags}}</td></tr></tbody>
          </table></div>
        </template>
        <template v-else-if="modal==='new'&&local">
          <h2>新建对照</h2>
          <p>同一预设阵型 · 第 3 路第 7 列 · 樱桃炸弹</p>
          <form @submit.prevent="runPair">
            <label>随机种子<input type="number" required min="0" max="4294967295" step="1" v-model.number="newSeed"></label>
            <label>A 组投放秒数<input type="number" required min="0" max="119.99" step="0.01" v-model.number="timeA"></label>
            <label>B 组投放秒数<input type="number" required min="0" max="119.99" step="0.01" v-model.number="timeB"></label>
            <p role="alert" v-if="error">{{error}}</p>
            <button class="primary" type="submit" :disabled="busy">{{busy?'正在模拟…':'运行并回放'}}</button>
          </form>
        </template>
      </div>
    </dialog>
  </div>
</template>
