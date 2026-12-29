import type { PvzModule } from '../lib/assets-loader'
import { SURVIVAL_ENDLESS_MODES, formatModeLabel } from '../lib/i18n'

const mode = SURVIVAL_ENDLESS_MODES.find(x=>x.key==='survival_roof')
if (!mode || mode.gameModeId!==15 || mode.unit!=='flags') throw new Error('Garden Hub 屋顶模式标识已变化')
export const modeName=formatModeLabel('zh',mode.key)
export const hubMode=mode.gameModeId
export type Checkpoint={ ms:number; stage:number; wave:number; flags:number }
export type Witness={ format:'garden-roof-checkpoints'; version:1; mode:15; source:'guest'; rows:Checkpoint[] }

// Keep the Hub clock (wall time) separate from simulator ticks.
export function sample(module:Pick<PvzModule,'_pvzAdapterGetState'>|null, ms:number):Checkpoint|null {
  const read=module?._pvzAdapterGetState
  if(!read || read(0)!==hubMode || read(2)!==1) return null
  const row={ms,stage:read(4),wave:read(5),flags:read(6)}
  return validRow(row) ? row : null
}

function validRow(p:Checkpoint) {
  return !!p && ['ms','stage','wave','flags'].every(k=>{
    const x=p[k as keyof Checkpoint]
    return Number.isSafeInteger(x) && x>=0
  })
}

export function append(rows:Checkpoint[], p:Checkpoint) {
  const prev=rows.at(-1)
  if(rows.length>=10000 || (prev && (p.ms<prev.ms || p.flags<prev.flags || p.stage<prev.stage ||
    p.stage===prev.stage&&p.wave<prev.wave))) return false
  if(!prev || p.flags!==prev.flags || p.stage!==prev.stage || p.wave!==prev.wave) rows.push(p)
  return true
}

export function witness(rows:Checkpoint[]):Witness {
  return {format:'garden-roof-checkpoints',version:1,mode:15,source:'guest',rows}
}

export function parseWitness(input:unknown) {
  const w=input as Witness
  if(w?.format!=='garden-roof-checkpoints'||w.version!==1||w.mode!==hubMode||w.source!=='guest'||
     !Array.isArray(w.rows)||!w.rows.length||w.rows.length>10000) throw Error('仅支持屋顶游客局记录 v1')
  const rows:Checkpoint[]=[]
  for (const row of w.rows) {
    if(!validRow(row) || !append(rows,row)) throw Error('Hub 记录的时间或进度不连续')
  }
  return witness(rows)
}

export function download(value:unknown, name:string) {
  const a=document.createElement('a')
  const url=URL.createObjectURL(new Blob([JSON.stringify(value)],{type:'application/json'}))
  a.href=url
  a.download=name
  document.body.append(a)
  a.click()
  a.remove()
  setTimeout(()=>URL.revokeObjectURL(url), 30000)
}
