import {test} from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {readFileSync} from 'node:fs'
import {gunzipSync} from 'node:zlib'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {parsePack, adjacent, frameAt, eventText, viewEvents, maxBytes} from '../playground/replay.ts'

const web=resolve('.build/hub/web')
const runner=resolve('.build/hub-test.mjs')
execFileSync(resolve(web,'node_modules/.bin/esbuild'),[
  resolve(web,'src/replay/hub.ts'),'--bundle','--format=esm','--platform=node',
  '--outfile='+runner,'--log-level=error'
])
const {append,hubMode,modeName,parseWitness,sample,witness}=await import(pathToFileURL(runner))
const raw=readFileSync(resolve(web,'src/replay/generated.ts'),'utf8').split('\n')[0]
const demos=JSON.parse(raw.slice(raw.indexOf('=')+1))
const deserialize=i=>JSON.parse(gunzipSync(Buffer.from(demos[i].data,'base64')).toString('utf8'))
const pair=deserialize(0),tree=deserialize(1),wall=deserialize(2)

test('every included film chapter maps to a real flag and measured board state',()=>{
  const original=JSON.parse(readFileSync('benchmarks/wasm.json','utf8'))
  const data=parseWitness(original)
  const flags=data.rows.filter((r,i)=>i===0||r.flags!==data.rows[i-1].flags)
  const totals=flags.at(-1).flags
  assert.equal(totals,original.film.decks*2)
  assert.equal(original.film.waves,totals*10)
  assert.equal(original.film.speed,5)
  assert.equal(original.film.fps,30)
  assert.match(original.film.sha256,/^[0-9a-f]{64}$/)
  assert.deepEqual(flags.map(r=>r.flags),Array.from({length:totals+1},(_,i)=>i))
  assert.equal(original.details.length,totals)
  for(const [i,p] of original.details.entries()) {
    assert.equal(p.flags,i+1)
    assert.equal(p.wallMs,flags[i+1].ms)
    assert.equal(p.videoMs,Math.round(p.wallMs/5))
    assert.ok(p.videoMs<original.film.duration*1000)
    assert.ok(p.mowers>=0&&p.mowers<=5)
    assert.ok(p.iceMelons>=0&&p.iceMelons<=5)
    const ceiling=['ten','guarded'].includes(original.film.formation)?10:8
    assert.ok(p.cannons>=0&&p.cannons<=ceiling)
    assert.ok(p.fired>=p.predicted&&p.fired<=p.confirmed&&p.confirmed<=p.attempts)
    assert.ok(p.sampleLagMs>=0)
  }
})

test('the film seek list includes all and only confirmed interactions on the board',()=>{
  const {film,moves,details}=JSON.parse(readFileSync('benchmarks/wasm.json','utf8'))
  let previous=0
  for(const m of moves){
    assert.ok(previous<=m.ms&&m.ack>=m.ms&&m.ack<=film.elapsedMs)
    previous=m.ack
    assert.ok(['plant','shovel','fire'].includes(m.kind))
    if(m.kind==='fire'){
      assert.ok(m.target>=0&&m.target<5)
      assert.ok(m.x>=0&&m.x<800)
      if(['ten','guarded'].includes(film.formation)&&!film.updates.length)
        assert.ok(m.staticX>=0&&m.staticX<800)
    }
  }
  for(const k of ['plant','fire','shovel'])
    assert.equal(moves.filter(m=>m.kind===k).length,film.confirmed[k]??0)
  assert.equal(details.reduce((sum,r)=>sum+r.fired,0),film.confirmed.fire??0)
  assert.equal(moves.filter(m=>m.why==='timing tree').length,film.timingTree.confirmed)
})

test('five real and portable samples',()=>{
  assert.deepEqual(demos.map(d=>d.seed),[1,417,2,97,32])
  for(const i of demos.keys()){
    const pack=parsePack(deserialize(i))
    assert.equal(pack.seed,demos[i].seed)
    assert.ok(Buffer.byteLength(JSON.stringify(pack))<maxBytes)
    for(const r of pack.runs) {
      assert.equal(frameAt(r,-1).t,0)
      assert.equal(frameAt(r,r.ticks+600).t,r.ticks)
      for(const e of r.events)assert.equal(frameAt(r,e.t).t,e.t)
    }
  }
  const html=readFileSync(resolve('dist/roof-replay.html'),'utf8')
  assert.equal(/<script [^>]*src=|<link [^>]*stylesheet/.test(html),false)
  assert.ok(!html.includes('data-local="true"'))
})

test('stepping follows the joint sample grid and freezes the shorter run',()=>{
  const [a,b]=pair.runs
  const seq=[...new Set([a,b].flatMap(run=>run.frames.map(f=>f.t)))].sort((x,y)=>x-y)
  assert.equal(adjacent(seq,2490,1),2495)
  assert.equal(adjacent(seq,2495,1),2500)
  assert.equal(adjacent(seq,2495,-1),2490)
  assert.equal(frameAt(a,2495).t,2490)
  assert.equal(frameAt(b,2500).t,2495)
  assert.equal(adjacent(seq,0,-1),0)
  assert.equal(adjacent(seq,3981,1),3981)
})

test('rejection, cooldown and model path are derived from trace events',()=>{
  const reject=wall.runs[0].events.find(e=>e.kind==='reject')
  assert.match(eventText(reject)[1],/29\.80/)
  const before=tree.runs[0].events.length
  const d=viewEvents(tree.runs[0]).find(e=>e.kind==='decision')
  assert.equal(d.t,900)
  assert.equal(tree.runs[0].events.length,before)
  assert.match(eventText(d)[0],/11\.50/)
  assert.match(eventText(d)[1],/663 ≤ 681/)
})

test('invalid state, temporal gaps, receipts and decision paths fail closed',()=>{
  for(const change of [
    p=>p.version=0,p=>p.revision='wrong',p=>p.deck[0]=4,p=>p.runs=[],
    p=>p.runs[1].id=p.runs[0].id,p=>p.runs[0].frames.shift(),
    p=>p.runs[0].frames[1].t=0,p=>p.runs[0].frames.splice(2,1),
    p=>p.runs[0].frames[0].plants[0][2]=5,
    p=>p.runs[0].frames[0].plants[0][3]=9,
    p=>p.runs[0].frames[0].plants[1][0]=p.runs[0].frames[0].plants[0][0],
    p=>p.runs[0].events.pop(),p=>p.runs[0].events[0].t=17,
    p=>p.runs[0].events.find(e=>e.kind==='plant').args[0]=3,
    p=>p.runs[0].decision.path[0][0]='hidden', p=>p.runs[0].decision.path[0][2]='>',
    p=>p.runs[0].ignored=1,p=>p.runs[0].frames[1].shots.push([99,5,11])
  ]) {
    const broken=structuredClone(tree)
    change(broken)
    assert.throws(()=>parsePack(broken),String(change))
  }
  const solo=structuredClone(pair)
  solo.runs=[solo.runs[0]]
  assert.equal(parsePack(solo).runs.length,1)
})

test('Garden Hub mode and state bridge expose only guest flags',()=>{
  assert.equal(hubMode,15)
  assert.match(modeName,/屋顶/)
  const fields={0:15,2:1,4:1,5:10,6:2}
  const bridge={_pvzAdapterGetState:index=>fields[index]}
  assert.equal(sample(null,0),null)
  const rows=[]
  assert.ok(append(rows,sample(bridge,0)))
  assert.ok(append(rows,sample(bridge,100)))
  assert.equal(rows.length,1)
  fields[5]=11
  fields[6]=3
  append(rows,sample(bridge,300))
  assert.equal(rows.length,2)
  fields[0]=13
  assert.equal(sample(bridge,400),null)
  fields[0]=15
  fields[2]=0
  assert.equal(sample(bridge,400),null)
  const obj=witness(rows)
  assert.deepEqual(parseWitness(obj),obj)
  assert.throws(()=>parseWitness({...obj,mode:13}))
  assert.throws(()=>parseWitness({...obj,source:'cloud'}))
  assert.throws(()=>parseWitness({...obj,rows:rows.toReversed()}))
  assert.equal(append(rows,{ms:400,stage:1,wave:0,flags:3}),false)
  assert.equal(append(rows,{ms:500,stage:2,wave:0,flags:4}),true)
})
