import { mkdirSync,writeFileSync,appendFileSync,readFileSync,renameSync } from 'node:fs'
import {createHash} from 'node:crypto'
import { join } from 'node:path'
import {setTimeout as wait} from 'node:timers/promises'
import {fileURLToPath} from 'node:url'
import {launch,state,engine,stopPlayback} from './browser.mjs'
import {enterRoof} from './input.mjs'
import {observe} from './observe.mjs'
import {capture} from './capture.mjs'
import {sampling} from './sampling.mjs'
import {formation} from './tactics.mjs'
import * as policy from './policy.mjs'

const root=fileURLToPath(new URL('..',import.meta.url))
const base=join(root,'runs','guest')
const label=process.argv[2]||new Date().toISOString().replace(/[:.]/g,'-')
if(!/^[a-zA-Z0-9_-]+$/.test(label))throw Error('Use a new run name')
const target=Number(process.env.GOAL||50)
const layout=process.env.FORMATION||'classic'
formation(layout)
const aimModel=process.env.AIM_MODEL||'classic'
if(!['classic','pogo'].includes(aimModel))throw Error('Unknown aim model')
if(!Number.isInteger(target)||target<1||target>50)throw Error('Expected 1..50 flags')
const dir=join(base,label)
mkdirSync(base,{recursive:true})
mkdirSync(dir)
const save=(name,s)=>writeFileSync(join(dir,name+'.json'),JSON.stringify(s,null,2)+'\n')
const emit=(name,s)=>appendFileSync(join(dir,name+'.ndjson'),JSON.stringify(s)+'\n')
const start=new Date().toISOString()
const {browser,page}=await launch()
let film,final,highest=-1,previous='',lastStamp=0,lastProgress=0,plays=0,clicks=0
let seq=0,stopping=false,watchdog,stalled=false,heartbeat=0
process.once('SIGINT',()=>{stopping=true})
const log=(kind,details={})=>{
  const evt={ms:film?.clock()??0,kind,...details}
  console.log(JSON.stringify(evt))
  emit('events',evt)
}
const shot=async name=>page.screenshot({path:join(dir,name+'.png'),timeout:6000})
const sourceFiles=['browser','capture','input','lead','observe','policy','run','sampling','tactics','timing'].map(name=>'live/'+name+'.mjs')
sourceFiles.push('benchmarks/policy-tree.json','benchmarks/lead.json','benchmarks/pogo.json')
const sources=Object.fromEntries(sourceFiles.map(path=>[path,
  createHash('sha256').update(readFileSync(join(root,path))).digest('hex')]))
const manifest={start,engine,target,policy:policy.version,formation:layout,aimModel,
  browser:browser.version(),session:'full_unlock guest',mode:15,sources}
save('run',manifest)
try {
  const ctrl=await enterRoof(page)
  const audio=await stopPlayback(page)
  film=await capture(page,dir)
  watchdog=setInterval(()=>{
    const now=film.clock()
    if(stalled||now-heartbeat<25000&&now-film.lastFrame()<25000)return
    stalled=true
    log('stall',{heartbeat,lastFrame:film.lastFrame()})
    browser.close({reason:'Guest did not deliver a frame or observation for 25 seconds'}).catch(()=>{})
  },1000)
  log('entered',{...await state(page),audio})
  await shot('start')
  const policyState={formation:layout,pogo:aimModel==='pogo'}
  const windowState={}
  let progressOnly=false
  let nextDeck, lastRound=-1, lastWave, lastStage, clockTick=-1, lastAction=null
  let overrun=0
  while(!stopping) {
    const s=await page.evaluate(observe,progressOnly)
    const ms=film.clock()
    heartbeat=ms
    film.health()
    if(s?.mode!==15||s.scene===4){
      log('exit',{scene:s?.scene,mode:s?.mode})
      final=s?.scene===4?'lost':'left'
      break
    }
    const quiet=sampling(windowState,s,ms)
    if(quiet!==progressOnly) {
      progressOnly=quiet
      log(quiet?'suspend-snapshots':'resume-snapshots',{ms,round:s.round,wave:s.wave})
    }
    if(s.flags>=0&&s.flags!==highest) {
      if(s.flags!==highest+1)throw Error('Incomplete or non-monotone flag sequence '+highest+' to '+s.flags)
      highest=s.flags
      log('flag',{ms,flags:s.flags,round:s.round,wave:s.wave,scene:s.scene})
      if(highest===target){final='goal';break}
    }
    if(lastWave!==s.wave||lastStage!==s.round) {
      lastWave=s.wave
      lastStage=s.round
      log('wave',{ms,round:s.round,wave:s.wave,flags:s.flags,sun:s.sun,t:s.t})
      lastProgress=ms
    }
    if(s.scene===2 && s.round>lastRound) {
      if(s.round!==0)await wait(5500)
      nextDeck=policy.deckFor(s.round,policyState)
      log('choose',{round:s.round,deck:nextDeck})
      await ctrl.choose(nextDeck)
      lastRound=s.round
      lastProgress=film.clock()
      await wait(900)
      continue
    }
    if(ms>lastProgress+70000)throw Error('Board stalled')
    if(!s.cards || s.paused) {
      await wait(220)
      continue
    }
    if(s.t!==clockTick){lastProgress=ms;clockTick=s.t}
    if(s.round!==lastRound)throw Error('Unexpected new round')
    if(!nextDeck.every((k,i)=>s.cards[i]?.type===k))throw Error('Unexpected seed bank')
    if(!seq) {
      if(s.sun!==50||s.wave!==0||s.flags!==0||s.plants.length!==15||
        s.plants.some(p=>p.type!==33||p.c>2)||s.mowers.length!==5)
        throw Error('Unexpected roof opening')
      log('opening',{ms,t:s.t,sun:s.sun,pots:s.plants.length,mowers:s.mowers.length})
    }
    if(lastAction) {
      const a=lastAction.action
      let ok=true
      if(a.kind==='plant')ok=policy.planted(s,a,lastAction.sent)
      if(a.kind==='fire')ok=s.plants.some(p=>p.type===47&&p.r===a.r&&p.c===a.c&&p.state!==37)
      if(a.kind==='collect')ok=!s.items.some(v=>v.key===a.key)
      if(a.kind==='shovel')ok=!s.plants.some(p=>p.key===a.key)
      const receipt={ms,seq:lastAction.seq,t:s.t,ok,sun:s.sun,cursor:s.cursor}
      emit('receipts',receipt)
      policy.onResult?.(s,a,ok,policyState)
      if(!ok&&a.kind!=='collect')log('miss',{...receipt,action:a})
      lastAction=null
    }
    const previousDecision=policyState.timing
    const a=policy.decide(s,policyState)
    if(policyState.timing!==previousDecision)emit('decisions',{ms,seq,...policyState.timing})
    if(!lastStamp||ms-lastStamp>=1000||a&&a.kind!=='collect') {
      const output={ms,seq,...s}
      if(a?.kind==='fire') {
        // Retain only the short, already observed tracks used for this shot.
        output.aimAge=s.t-policyState.since
        output.aimTracks=s.enemies.filter(e=>a.rescue!=null?e.key===a.rescue:Math.abs(a.target-e.r)<=1&&e.x>=410&&
          e.type!==20&&e.type!==24).map(e=>[e.key,policyState.history.get(e.key).map(p=>[p.t,p.x])])
      }
      emit('observations',output)
      writeFileSync(join(dir,'current.tmp'),JSON.stringify(output))
      renameSync(join(dir,'current.tmp'),join(dir,'current.json'))
      lastStamp=ms
    }
    if(a) {
      const sent=await ctrl.send(a)
      const obj={ms,seq,t:s.t,round:s.round,wave:s.wave,sun:s.sun,action:a,sent}
      emit('inputs',obj)
      lastAction=obj
      if (a.kind!=='collect') {
        const txt=JSON.stringify(a)
        overrun=txt===previous?overrun+1:0
        if(!overrun||overrun%60===0)log('act',obj)
        previous=txt
        plays++
      }
      clicks++
    }
    seq++
    await wait(a?.kind==='collect'?92:a?155:198)
  }
  final??='stopped'
  await wait(2300)
  await shot('finish')
  await wait(1900)
} catch(e) {
  final=stalled?'interrupted':'error'
  log('error',{reason:String(e).slice(0,300)})
  await shot('error').catch(()=>{})
  process.exitCode=1
} finally {
  clearInterval(watchdog)
  try {
    const stats=film&&await film.finish(stalled)
    const summary={...manifest,end:new Date().toISOString(),result:final,highest,plays,clicks,observations:seq,stats}
    save('summary',summary)
    log('summary',summary)
  } finally {
    await browser.close()
  }
}
