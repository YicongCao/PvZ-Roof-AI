<script setup lang="ts">
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {parseWitness, download} from './hub'
import {wasm} from './generated'

const props=defineProps<{open:boolean}>()
const record=parseWitness(wasm)
const film=wasm.film
const video=ref<HTMLVideoElement>()
const picker=ref<HTMLInputElement>()
const available=document.documentElement.dataset.film==='true'
const url=ref(available?'/match.mp4':'')
const time=ref(0), message=ref(''), ready=ref(false)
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
const fmt=(s:number)=>{
  const sec=Math.floor(s)
  const h=Math.floor(sec/3600)
  const part=(n:number)=>String(n).padStart(2,'0')
  return (h?h+':':'')+part(Math.floor(sec/60)%60)+':'+part(sec%60)
}
function seek(target:number) {
  time.value=target===0 ? 0 : Math.min(film.duration, target+0.04)
  if(video.value && ready.value) video.value.currentTime=time.value
}
function onLoaded() {
  if(!video.value)return
  if(Math.abs(video.value.duration-film.duration)>0.12) {
    message.value='视频时长和记录不匹配。'
    release()
    url.value=''
    return
  }
  ready.value=true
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
watch(chapter,()=>{
  const root=list.value, row=root?.querySelector<HTMLElement>('[aria-current="step"]')
  if(!root || !row)return
  const d=row.getBoundingClientRect().top-root.getBoundingClientRect().top
  if(d<0 || d+row.offsetHeight>root.clientHeight) root.scrollTop+=d-root.clientHeight/2
},{flush:'post'})
onBeforeUnmount(release)
</script>
<template>
  <section class="match">
    <h2>屋顶无尽 · {{flags}} 旗</h2>
    <div class="run-info">Garden Hub WASM　{{film.decks}} 轮 · {{film.waves}} 波　{{fmt(film.elapsedMs/1000)}} → {{fmt(film.duration)}}（5×）</div>
    <div class="player-grid" :class="{attached:!!url}">
      <div class="film-left">
        <video v-if="url" ref="video" playsinline controls preload="metadata" :src="url" aria-label="5 倍速实机录屏"
          @loadedmetadata="onLoaded" @timeupdate="update" @seeked="update"
          @error="message='浏览器无法播放该视频，请尝试用本机播放器打开。'"></video>
        <div v-else class="pick-film">
          <button class="primary" type="button" @click="picker?.click()">选择本机录像</button>
          <small>{{film.name}}</small>
        </div>
        <input type="file" ref="picker" hidden accept=".mp4,video/mp4" aria-label="选择本机录像" @change="select(($event.target as HTMLInputElement).files?.[0])"/>
        <p v-if="message" role="alert">{{message}}</p>
        <div class="movie-timing">
          <strong>第 {{current.stage+1}} 轮 · {{current.wave?'第 '+current.wave+' 波':'选卡'}}</strong>
          <time>{{fmt(time)}} / {{fmt(film.duration)}}</time>
        </div>
        <input type="range" aria-label="录像事件时间" min="0" step=".01" :max="film.duration" :value="time"
          @input="seek(Number(($event.target as HTMLInputElement).value))">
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
        <div class="chapters" ref="list" aria-label="对局章节">
          <button v-for="(row,i) in entries" type="button" :key="row.ms" :aria-current="chapter===row.flags?'step':undefined"
            @click="seek(i?row.ms/5000:0)">
            <span>{{i?'完成 '+row.flags+' 旗':'开局选卡'}}</span><time>{{fmt(i?row.ms/5000:0)}}</time>
          </button>
        </div>
        <button type="button" class="outline save-log" @click="download(record,'roof-'+flags+'-checkpoints.json')">导出逐波记录</button>
      </div>
    </div>
  </section>
</template>
<style scoped>
.run-info{margin:8px 0 18px;color:#557069;font-size:13px;line-height:1.65}
.player-grid{display:grid;grid-template-columns:minmax(0,1fr) 198px;gap:20px}
.film-left,.film-right{min-width:0}
video{background:#122830;border-radius:9px;width:100%;display:block;max-height:58vh;aspect-ratio:1280/1020}
.pick-film{display:grid;place-content:center;text-align:center;border:1px dashed #adcbc1;background:#f4f9f7;border-radius:9px;min-height:152px;padding:14px}
.pick-film small{font:12px ui-monospace,monospace;margin-top:12px;color:#637777;word-break:break-all}
.movie-timing,.run-actions,.chapters button{display:flex;justify-content:space-between;align-items:center;gap:10px}
.movie-timing,.run-actions{margin:14px 0 9px;font-size:13px;flex-wrap:wrap}
.movie-timing time,.chapters time{font-variant-numeric:tabular-nums;color:#526969}
.run-actions button,.save-log{font-size:13px;height:34px;padding:0 11px}
.run-actions button{background:#edf5f2}
.at-flag{display:flex;flex-wrap:wrap;gap:6px 15px;font-size:12px;color:#42635d;padding-top:10px;border-top:1px solid var(--line);font-variant-numeric:tabular-nums}
.at-flag strong,.at-flag b{color:#173d38}
input[type=range]{display:block;cursor:pointer;width:100%;margin:0;accent-color:#097260}
.film-right{display:flex;flex-direction:column;gap:14px}
.chapters{overflow:auto;max-height:min(36vh,230px);padding:4px;background:#f3f7f6;border-radius:10px}
.attached .chapters{max-height:58vh}
.chapters button{width:100%;padding:10px 11px;font-size:13px;font-weight:500}
.chapters button[aria-current=step]{background:#d6f4e9;color:#045542;font-weight:650}
[role=alert]{color:#ad481d}
@media(max-width:690px){
  .player-grid{grid-template-columns:minmax(0,1fr);gap:8px}
  .chapters,.attached .chapters{max-height:27vh}
  .movie-timing{font-size:12px}
}
</style>
