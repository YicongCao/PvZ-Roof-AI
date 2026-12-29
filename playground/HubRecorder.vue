<script setup lang="ts">
import { onBeforeUnmount, reactive, ref } from 'vue'
import type { PvzModule } from '../lib/assets-loader'
import { append, download, sample, witness, type Checkpoint } from './hub'

const props=defineProps<{bridge:PvzModule|null}>()
const active=ref(false), status=ref('')
const rows=reactive<Checkpoint[]>([])
let started=0, timer:number|undefined
function stop() {
  window.clearInterval(timer)
  active.value=false
}
function poll() {
  const p=sample(props.bridge,Math.floor(performance.now()-started))
  if (!p || !append(rows,p)) {
    stop()
    status.value='采集已结束'
  } else status.value=p.flags+' 旗'
}
function toggle() {
  if (active.value) { stop(); return }
  const p=sample(props.bridge,0)
  if (!p) { status.value='请先进入屋顶无尽'; return }
  rows.length=0
  rows.push(p)
  started=performance.now()
  status.value=p.flags+' 旗'
  active.value=true
  timer=window.setInterval(poll,200)
}
function save() {
  download(witness(rows),'garden-roof-checkpoints.json')
  status.value=''
  rows.length=0
}
onBeforeUnmount(stop)
</script>
<template>
  <button v-if="!active && rows.length" type="button" class="pvz-btn-slate sm" @click="save">导出旗数</button>
  <button v-else type="button" class="pvz-btn-slate sm" @click="toggle">{{ active ? '停止记录' : '记录旗数' }}</button>
  <small v-if="status" role="status">{{ status }}</small>
</template>
