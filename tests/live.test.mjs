import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {execFileSync} from 'node:child_process'
import {decide,deckFor,price,board,onResult,planted} from '../live/policy.mjs'
import {consider,predict,timeCherry} from '../live/timing.mjs'
import {before,frost,sustain,formation,pairedShot,repairBite,interceptPogo} from '../live/tactics.mjs'
import {observe} from '../live/observe.mjs'
import {track,project,aim} from '../live/lead.mjs'
import {sampling} from '../live/sampling.mjs'

function initial(round=0) {
  const plants=[]
  for(let c=0;c<3;c++)for(let r=0;r<5;r++)plants.push({type:33,r,c,key:c*5+r})
  return {mode:15,round,wave:0,flags:round*2,paused:false,sun:50,t:5,cursor:0,plants,
    enemies:[],items:[],cards:deckFor(round).map((type,slot)=>({type,slot,active:true,cooldown:0}))}
}
function mob(r,x,type=0) {
  return {type,r,x,hp:270,helmet:0,shield:0,air:0}
}

test('macroscopic setup and legal first click',()=>{
  const s=initial()
  assert.deepEqual(decide(s),{kind:'plant',r:2,c:0,slot:0,type:1,why:'income'})
  s.sun=25
  assert.equal(decide(s),undefined)
  s.items=[{key:2,type:4,x:400,y:200}]
  assert.equal(decide(s).kind,'collect')
  s.cursor=1
  assert.equal(decide(s).kind,'clear')
  s.paused=true
  assert.equal(decide(s),undefined)
  s.paused=false
  s.flags=2
  assert.equal(decide(s),undefined)
})

test('seed selection is bounded across all 25 rounds and changing survivors',()=>{
  for(let round=0;round<25;round++)for(const n of [0,1,3,5,8]) {
    const lastBoard=[37,39,41,44,47].flatMap(type=>Array.from({length:n},()=>({type})))
    const deck=deckFor(round,{lastBoard})
    assert.equal(new Set(deck).size,10)
    assert.equal(deck.length,10)
    assert.ok(deck.every(n=>Number.isInteger(n)&&n>=0&&n<=47))
    assert.ok(deck.includes(33))
    if(round) {
      const defense=n<2 ? [2,17,20,27] : [2,14,27,35]
      assert.ok(defense.every(n=>deck.includes(n)))
      if(n<8)assert.ok(deck.includes(34)&&deck.includes(47))
    }
  }
})

test('an intact economy can defend the second roof finale and replenish guns',()=>{
  const lastBoard=[...Array.from({length:5},()=>({type:44}))]
  const deck=deckFor(1,{lastBoard})
  assert.ok([14,35,17,20,34,47,37].every(k=>deck.includes(k)))
  for(const type of [37,41,47])lastBoard.push(...Array.from({length:8},()=>({type})))
  assert.ok([34,47].every(k=>deckFor(5,{lastBoard}).includes(k)))
})

test('each formation can fill its footprint without overlapping cells',()=>{
  assert.throws(()=>formation('invalid'),/Unknown/)
  for(const name of ['classic','rear','ten','guarded']) {
    const plan=formation(name)
    const front={classic:4,rear:2,ten:5,guarded:5}[name]
    assert.equal(plan.launchers.filter(x=>x[1]===front).length,5)
    const s=initial(4), m={formation:name}
    s.sun=9990
    s.cards=[33,1,41,37,30,39,44,34,47,2].map((type,slot)=>({type,slot,active:true}))
    // Unlimited cooldowns here exercise geometry only. Real costs and
    // availability are always checked against the observed cards.
    for(let step=0;step<125;step++) {
      before(s,m)
      const a=sustain(s,m,board(s))
      if(!a)break
      assert.equal(a.kind,'plant')
      const cell=board(s).cells[a.r][a.c]
      if(a.type===33)assert.ok(!cell.pot)
      else if(a.type===30)assert.ok(cell.plant&&!cell.shell&&cell.plant.type!==47)
      else {
        assert.ok(cell.pot)
        if(a.type>=40) {
          const from={41:1,44:39,47:34}[a.type]
          assert.equal(cell.plant?.type,from)
          if(a.type===47)assert.equal(board(s).cells[a.r][a.c+1].plant?.type,34)
          s.plants=s.plants.filter(p=>!(p.r===a.r&&p.type===from&&
            (p.c===a.c||a.type===47&&p.c===a.c+1)))
        } else assert.ok(!cell.plant)
      }
      s.plants.push({type:a.type,r:a.r,c:a.c,hp:4000,key:100+step})
      s.t+=100
    }
    const b=board(s)
    if(front===5)assert.deepEqual(b.cells.filter(r=>r[7].pot).map(r=>r[7].r),[2])
    assert.deepEqual([47,44,41,37,30].map(b.count),front===5?[10,5,6,4,15]:[8,5,5,4,14])
    for(const [r,c] of plan.launchers)assert.equal(b.cells[r][c].plant.type,47)
    for(const r of b.cells) {
      assert.equal(r[plan.melon].plant.type,44)
      assert.ok(r.slice(0,front===5?7:6).every(x=>x.plant))
      if(name==='guarded') {
        assert.ok(s.plants.some(p=>p.type===37&&p.c<=1&&Math.abs(p.r-r[0].r)<2))
        assert.ok(r[0].plant.type===37||r[0].plant.type===47)
      }
    }
  }
})

test('ten-cannon pairs separate lanes, use ready guns and reset on a new wave',()=>{
  const s=initial(12),m={formation:'ten'}
  s.wave=5
  for(const [r,c] of formation('ten').launchers)s.plants.push({type:47,r,c,state:37})
  s.enemies=[{...mob(1,782),key:1},{...mob(4,765),key:2}]
  before(s,m)
  const b=board(s)
  s.t+=99
  assert.equal(pairedShot(s,m,b),undefined)
  s.t++
  const first=pairedShot(s,m,b)
  assert.deepEqual([first.c,first.target,first.pair],[0,1,true])
  onResult(s,first,true,m)
  const second=pairedShot(s,m,b)
  assert.deepEqual([second.c,second.target,second.pair],[5,3,true])
  onResult(s,second,true,m)
  s.t+=520
  before(s,m)
  assert.equal(pairedShot(s,m,b),undefined)
  s.wave++
  before(s,m)
  assert.equal(m.covered.size,0)
  assert.equal(pairedShot(s,m,b),undefined)
  s.enemies=[]
  s.t+=300
  assert.equal(pairedShot(s,m,b),undefined)
})

test('conserve confirmed volleys across waves, independently by target row',()=>{
  const s=initial(15),m={formation:'ten'}
  s.wave=10
  for(const [r,c] of formation('ten').launchers)s.plants.push({type:47,r,c,state:37})
  s.enemies=[{...mob(0,744,32),key:1},{...mob(4,755,32),key:2}]
  before(s,m)
  const b=board(s)
  const a=pairedShot(s,m,b)
  onResult(s,a,true,m)
  s.t+=460
  s.wave=11
  before(s,m)
  s.t+=120
  const other=pairedShot(s,m,b)
  assert.equal(other.target,3)
  onResult(s,other,false,m)
  assert.equal(m.lastShot[3],undefined)
  s.enemies.pop()
  assert.equal(pairedShot(s,m,b),undefined)
  s.t+=75
  assert.equal(pairedShot(s,m,b).target,1)
  s.t+=420
  before(s,m)
  onResult(s,a,true,m)
  s.t+=500
  before(s,m)
  assert.notEqual(sustain(s,m,b)?.kind,'fire')
  s.t+=160
  assert.equal(sustain(s,m,b)?.kind,'fire')
  s.round++
  before(s,m)
  assert.deepEqual(m.lastShot,{})
})

test('intercept a pogo behind the usual targeting limit using the sloped roof row',()=>{
  const s=initial(8),m={formation:'ten',pogo:true}
  s.wave=19
  s.sun=6100
  s.mowers=[{state:1,r:0}]
  s.cards=[33,20].map((type,slot)=>({type,slot,active:type===33}))
  s.plants.push({type:47,r:3,c:0,state:37},{type:47,r:1,c:5,state:37})
  s.enemies=[{...mob(0,345,18),key:123,chilled:true,object:true,hp:420}]
  const a=decide(s,m)
  assert.deepEqual([a.kind,a.rescue,a.target,a.x,a.y],['fire',123,0,340,130])
  onResult(s,a,true,m)
  assert.notEqual(decide(s,m)?.kind,'fire')
  m.air=[]
  s.cards[1].active=true
  assert.equal(decide(s,m).type,20)
  s.enemies[0].object=false
  assert.equal(interceptPogo(s,m,board(s)),undefined)
})

test('a rescue keeps a volley for vehicles in the opposite lanes',()=>{
  const s=initial(13),m={formation:'ten',pogo:true}
  s.wave=17
  s.mowers=[{state:1,r:0}]
  for(const [r,c] of formation('ten').launchers)s.plants.push({type:47,r,c,state:r===2&&c===0?37:35})
  s.cards=[]
  s.enemies=[{...mob(0,361,18),key:1,object:true,chilled:true,hp:420},
    {...mob(4,782,12),key:2},{...mob(0,778,12),key:3},{...mob(3,782,12),key:4}]
  before(s,m)
  s.t+=120
  const b=board(s)
  assert.equal(interceptPogo(s,m,b),undefined)
  assert.equal(pairedShot(s,m,b).target,3)
  m.covered.add(3)
  assert.equal(interceptPogo(s,m,b),undefined)
  assert.equal(pairedShot(s,m,b).target,1)
  m.covered.clear()
  s.mowers=[]
  const a=interceptPogo(s,m,b)
  assert.equal(a.rescue,1)
  onResult(s,a,true,m)
  s.plants.find(p=>p.c===0&&p.type===47&&p.r===2).state=36
  s.plants.find(p=>p.c===5&&p.type===47&&p.r===4).state=37
  assert.equal(pairedShot(s,m,b).target,3)
})

test('save a row clear until an imp has landed and can threaten a plant',()=>{
  const s=initial(13),m={formation:'ten'}
  s.wave=14
  s.sun=500
  s.cards=[{type:20,slot:0,active:true}]
  s.mowers=[]
  s.plants.push({type:33,r:3,c:7})
  s.enemies=[{...mob(3,310,24),phase:71}]
  before(s,m)
  const b=board(s)
  assert.equal(sustain(s,m,b),undefined)
  s.enemies[0].phase=72
  assert.equal(sustain(s,m,b),undefined)
  s.enemies[0].phase=0
  assert.equal(sustain(s,m,b).type,20)
})

test('when fresh shells are too late, a free pot can delay a red giant on its own lane',()=>{
  const s=initial(20),m={formation:'guarded'}
  s.wave=8
  s.sun=8000
  s.t=458494
  s.cards=[{type:33,active:true,slot:0}]
  s.mowers=[]
  for(const [r,c] of formation(m.formation).launchers)s.plants.push({type:47,r,c,state:36})
  s.enemies=[{...mob(1,625,32),key:9,phase:0,hp:2400}]
  before(s,m)
  const block=()=>sustain(s,m,board(s))
  assert.deepEqual(block(),{kind:'plant',r:1,c:7,type:33,why:'delay giant',slot:0})
  m.air.push({r:1,x:685,t:s.t-300})
  assert.equal(block().why,'delay giant')
  s.enemies[0].hp=496
  assert.notEqual(block()?.why,'delay giant')
  s.enemies[0].hp=2400
  for(const change of [{phase:70},{x:590},{x:700},{frozen:true},{type:23}]){
    const saved=s.enemies[0]
    s.enemies[0]={...saved,...change}
    assert.notEqual(block()?.why,'delay giant')
    s.enemies[0]=saved
  }
  s.enemies.push({...mob(1,650,12),key:10})
  assert.notEqual(block()?.why,'delay giant')
  s.enemies.pop()
  s.warning=true
  assert.notEqual(block()?.why,'delay giant')
  s.warning=false
  s.ice=[9,7,9,9,9]
  assert.notEqual(block()?.why,'delay giant')
  s.ice[1]=9
  s.plants.push({type:33,r:1,c:7})
  assert.notEqual(block()?.why,'delay giant')
})

test('an approaching pogo changes the first pair without moving the other side',()=>{
  const s=initial(13),m={formation:'ten',pogo:true}
  s.wave=16
  for(const [r,c] of formation('ten').launchers)s.plants.push({type:47,r,c,state:37})
  s.enemies=[{...mob(0,753.3,18),object:true,key:1}, {...mob(1,789,32),key:2},
    {...mob(4,786,12),key:3}]
  before(s,m)
  s.t+=105
  const a=pairedShot(s,m,board(s))
  assert.deepEqual([a.target,a.x,a.limit],[1,696,696])
  onResult(s,a,true,m)
  const other=pairedShot(s,m,board(s))
  assert.deepEqual([other.target,other.limit],[3,764])
})

test('a vault near a forward gun moves the blast back from a distant group',()=>{
  const s=initial(16),m={formation:'ten',pogo:true}
  s.wave=13
  for(const [r,c] of formation('ten').launchers)s.plants.push({type:47,r,c,state:37})
  s.enemies=[{...mob(0,681,3),key:1,phase:12},{...mob(1,781,32),key:2}]
  before(s,m)
  s.t+=110
  const shot=()=>pairedShot(s,m,board(s))
  assert.equal(shot().x,668)
  s.enemies[0].phase=11
  assert.equal(shot().vault,false)
  s.plants.push({type:33,r:0,c:7})
  assert.equal(shot().vault,true)
  s.enemies[0].frozen=true
  assert.equal(shot().vault,false)
})

test('counter a group before the vault if the guns are empty and the pot is present',()=>{
  const s=initial(16),m={formation:'guarded',pogo:true}
  s.wave=13
  s.sun=2000
  for(const [r,c] of formation('guarded').launchers)s.plants.push({type:47,r,c,state:35})
  s.cards=[{type:2,slot:0,active:true}]
  s.enemies=[0,1,2].map(i=>({...mob(2,702+i,3),phase:11,key:i}))
  before(s,m)
  assert.equal(sustain(s,m,board(s)),undefined)
  s.plants.push({r:2,c:7,type:33})
  const a=sustain(s,m,board(s))
  assert.deepEqual([a.type,a.r,a.c],[2,2,7])
  m.air.push({t:s.t,r:3,x:764})
  assert.equal(sustain(s,m,board(s)),undefined)
})

test('a frozen flag bearer beyond the damage boundary does not use both guns',()=>{
  const s=initial(5),m={formation:'ten'}
  s.wave=20
  for(const [r,c] of formation('ten').launchers)s.plants.push({type:47,r,c,state:37})
  s.enemies=[{...mob(2,782,1),key:1,frozen:true},{...mob(0,600,20),key:2}]
  before(s,m)
  const b=board(s)
  assert.equal(pairedShot(s,m,b),undefined)
  s.enemies.push({...mob(4,753,12),key:3})
  const shot=pairedShot(s,m,b)
  assert.equal(shot.target,3)
  onResult(s,shot,true,m)
  s.enemies[0].frozen=false
  s.enemies[0].x=750
  assert.equal(pairedShot(s,m,b).target,1)
  s.t+=1100
  before(s,m)
  s.enemies=Array.from({length:9},(_,i)=>({...mob(0,758),key:5+i}))
  assert.notEqual(sustain(s,m,b)?.kind,'fire')
  s.enemies[0].x=728
  assert.equal(sustain(s,m,b).kind,'fire')
})

test('a small group next to a front gun gets a shot before the first bite',()=>{
  const s=initial(1),m={formation:'ten'}
  s.sun=25
  s.wave=8
  s.plants.push({r:1,c:5,type:47,state:37},{r:3,c:5,type:47,state:37})
  s.enemies=[{...mob(1,574,2),helmet:134,key:2}, {...mob(1,637,6),key:3}]
  before(s,m)
  s.t+=212
  const a=decide(s,m)
  assert.deepEqual([a.kind,a.target],['fire',1])
  assert.ok(a.guard&&a.x<=668)
  onResult(s,a,true,m)
  assert.notEqual(decide(s,m)?.kind,'fire')
  m.air=[]
  s.enemies=[mob(0,574,2)]
  assert.notEqual(decide(s,m)?.kind,'fire')
})

test('build covering fire and enough income before upgrading forward pairs',()=>{
  const s=initial(1),m={formation:'ten'}
  const lastBoard=[...Array.from({length:5},()=>({type:44})),
    ...Array.from({length:10},()=>({type:1})),...Array.from({length:3},()=>({type:41}))]
  assert.deepEqual(deckFor(1,{...m,lastBoard}),[33,27,2,14,35,34,47,37,1,41])
  s.sun=2000
  s.cards=[34,47].map((type,slot)=>({type,slot,active:true}))
  for(const c of [5,6])s.plants.push({type:33,r:1,c},{type:34,r:1,c})
  for(const r of [0,1,2,3,4])for(const c of [0,1])s.plants.push({type:1,r,c})
  assert.equal(decide(s,m),undefined)
  s.plants.push({type:41,r:2,c:4})
  const action=decide(s,m)
  assert.deepEqual([action.kind,action.r,action.c],['shovel',2,0])
  s.plants=s.plants.filter(p=>p.type!==1)
  for(const r of [0,2,4])s.plants.push({r,c:0,type:47,state:36})
  s.cards[0].active=false
  assert.equal(decide(s,m).type,47)
})

test('two waiting pairs leave the rest of the income plants in place',()=>{
  const s=initial(2),m={formation:'ten'}
  s.sun=425
  s.cards=[34].map((type,slot)=>({type,slot,active:true}))
  for(const r of [1,3])for(const c of [5,6])s.plants.push({type:33,r,c},{type:34,r,c})
  for(const r of [0,1,2,3,4])for(const c of [0,1])s.plants.push({type:1,r,c})
  s.plants.push({type:41,r:2,c:4})
  assert.equal(decide(s,m),undefined)
  s.sun=800
  assert.equal(decide(s,m).kind,'shovel')
})

test('ten-cannon repairs prioritize a current bite and skip cold or rejected tiles',()=>{
  const s=initial(8), m={formation:'ten'}
  s.sun=150
  s.wave=19
  s.cards=[30,20].map((type,slot)=>({type,slot,active:true}))
  s.mowers=[{r:0,state:1}]
  s.plants.push({type:44,r:0,c:3},{type:33,r:0,c:4},{type:41,r:0,c:4},
    {type:30,r:0,c:4,hp:1400})
  s.enemies=[{...mob(0,355,24),eat:true}]
  before(s,m)
  const a=repairBite(s,m,board(s))
  assert.deepEqual([a.r,a.c,a.type,a.why],[0,4,30,'repair bite'])
  assert.equal(decide(s,m).type,30)
  s.ice=[4,9,9,9,9]
  assert.equal(repairBite(s,m,board(s)),undefined)
  s.ice[0]=9
  onResult(s,a,false,m)
  assert.equal(repairBite(s,m,board(s)),undefined)
  s.plants.at(-1).hp=3700
  assert.equal(decide(s,m),undefined)
})

test('ten-cannon repair spending leaves sun for emergency cards',()=>{
  const s=initial(8),m={formation:'ten'}
  s.cards=[34,47,20].map((type,slot)=>({type,slot,active:true}))
  s.wave=11
  s.sun=600
  for(const c of [0,1])s.plants.push({type:34,r:2,c})
  assert.equal(decide(s,m),undefined)
  s.sun=650
  assert.equal(decide(s,m).type,47)
  s.wave=19
  assert.equal(decide(s,m),undefined)
  s.sun=125
  s.mowers=[]
  s.enemies=[mob(3,120)]
  assert.equal(decide(s,m).type,20)
})

test('separate base layer, escalating prices and launcher occupancy',()=>{
  const s=initial(1)
  s.sun=525
  s.plants.push({r:2,c:0,type:47,state:37})
  const b=board(s)
  assert.equal(b.cells[2][0].pot.type,33)
  assert.equal(b.cells[2][1].plant.type,47)
  assert.equal(price(s,47),550)
  assert.equal(b.slot(47),undefined)
  s.sun=550
  assert.equal(typeof b.slot(47),'number')
  s.cards.find(c=>c.type===47).active=false
  assert.equal(b.slot(47),undefined)
})

test('the deployed timing tree agrees with the native training example',()=>{
  const raw=execFileSync('python3',['-c',[
    "import sys,json;sys.path.insert(0,'scripts')",
    'import policy',
    's=policy.demo(417)["runs"][0]',
    'print(json.dumps([next(f["enemies"] for f in s["frames"] if f["t"]==900),s["decision"]["path"]]))'
  ].join('\n')])
  const [enemies,expected]=JSON.parse(raw)
  const p=predict(enemies.map(([,type,r,x])=>({type,r,x})))
  assert.equal(p.tick,1150)
  assert.deepEqual(p.path,expected)
})

test('wave-aligned inference runs once and a central pot is mandatory',()=>{
  const s=initial(1)
  s.wave=3
  s.sun=900
  s.enemies=[mob(1,540,23),mob(2,620,23),mob(3,610,23)].map(e=>({...e,hp:3000}))
  const m={}
  before(s,m)
  s.t=304
  consider(s,m)
  assert.equal(m.timing,undefined)
  s.t=306
  consider(s,m)
  const stamp=m.timing
  s.t=stamp.due
  consider(s,m)
  assert.equal(stamp,m.timing)
  assert.equal(timeCherry(s,m,board(s)),undefined)
  s.plants.push({type:33,r:2,c:6})
  assert.equal(timeCherry(s,m,board(s)).type,2)
  m.air.push({t:s.t,r:1})
  assert.equal(timeCherry(s,m,board(s)),undefined)
})

test('a mature battery holds the freeze for the actual roof sky drop',()=>{
  const s=initial(16),m={formation:'ten'}
  s.sun=9990
  s.cards=[14,35,33].map((type,slot)=>({type,slot,active:true}))
  s.warning=true
  s.wave=9
  s.plants.push({type:33,r:1,c:7})
  for(const [r,c] of formation('ten').launchers)s.plants.push({type:47,r,c,state:37})
  before(s,m)
  assert.equal(frost(s,m,board(s)),undefined)
  s.wave=19
  before(s,m)
  const a=frost(s,m,board(s))
  assert.deepEqual([a.type,a.r,a.c],[14,1,7])
  s.plants.push({...a,asleep:true})
  s.t+=500
  assert.equal(frost(s,m,board(s)).type,35)
})

test('a mid-round giant is slowed only after both halves fire, with time to recharge',()=>{
  const s=initial(15),m={formation:'guarded'}
  s.wave=10
  s.warning=false
  s.sun=7000
  s.cards=[14,35,33].map((type,slot)=>({type,slot,active:true}))
  for(const [r,c] of formation('guarded').launchers)s.plants.push({type:47,r,c,state:37})
  s.plants.push({type:33,r:2,c:7})
  s.enemies=[{...mob(0,787,32),key:1}]
  before(s,m)
  s.t+=174
  assert.equal(frost(s,m,board(s)),undefined)
  m.covered.add(1)
  s.t++
  assert.equal(frost(s,m,board(s)),undefined)
  m.covered.add(3)
  s.enemies[0].x=797
  assert.equal(frost(s,m,board(s)),undefined)
  s.enemies[0].x=774
  const a=frost(s,m,board(s))
  assert.deepEqual([a.type,a.r,a.c],[14,2,7])
  onResult(s,a,true,m)
  s.plants.push({...a,asleep:true})
  s.t+=20
  s.wave++
  before(s,m)
  assert.equal(frost(s,m,board(s)).type,35)
  s.t+=130
  assert.equal(frost(s,m,board(s)),undefined)
})

test('visible warning, coffee timing and new round reset',()=>{
  const s=initial(3),m={}
  s.cards=deckFor(3,{lastBoard:[{type:47},{type:47}]}).map((type,slot)=>({type,slot,active:true}))
  s.sun=200
  s.wave=19
  s.warning=true
  s.plants.push({type:33,r:1,c:6})
  before(s,m)
  const a=frost(s,m,board(s))
  assert.equal(a.type,14)
  onResult(s,a,true,m)
  s.plants.push({...a,asleep:true})
  s.t+=493
  assert.equal(frost(s,m,board(s)),undefined)
  s.t+=1
  assert.equal(frost(s,m,board(s)).type,35)
  s.warning=false
  s.wave=0
  s.round++
  before(s,m)
  assert.equal(m.warnStart,null)
})

test('an accepted shot is accounted for while airborne',()=>{
  const s=initial(4),m={}
  s.wave=8
  s.sun=900
  s.plants.push({type:47,r:2,c:0,state:37})
  s.enemies=[mob(0,700,12),mob(1,600,22)]
  before(s,m)
  s.t+=360
  const a=sustain(s,m,board(s))
  assert.equal(a.kind,'fire')
  onResult(s,a,true,m)
  assert.notEqual(sustain(s,m,board(s))?.kind,'fire')
  s.t+=450
  before(s,m)
  assert.equal(m.air.length,0)
})

test('air defense uses a clear pot in another lane and rejects a held card',()=>{
  const s=initial(6),m={}
  s.wave=12
  s.sun=150
  s.enemies=[{...mob(4,104,16),air:20}]
  s.items=[{x:111,y:169,key:11,type:4}]
  s.ice=[9,6,9,9,8]
  s.plants.push({type:33,r:0,c:6})
  const b=board(s)
  assert.equal(b.place(33,1,6,'test'),undefined)
  const a=decide(s,m)
  assert.deepEqual([a.type,a.r,a.c],[27,0,6])
  s.cards[a.slot].active=false
  s.cursor=1
  assert.equal(planted(s,a,true),false)
  onResult(s,a,false,m)
  s.cursor=0
  s.cards[a.slot].active=true
  const retry=decide(s,m)
  assert.equal(retry.type,27)
  assert.notEqual(retry.c,a.c)
  s.cards[retry.slot].cooldown=720
  assert.equal(planted(s,retry,true),true)
  assert.equal(planted(s,retry,false),false)
})

test('observation stays within a disposable roof guest board',()=>{
  let saves=0
  const fields={0:15,1:2,2:1,4:0,5:0,6:0,7:-1,8:1}
  globalThis.window={Module:{_pvzAdapterGetState:i=>fields[i],_pvzAdapterSaveNow:()=>++saves}}
  globalThis.location={search:'?guest=0'}
  try {
    assert.equal(observe().flags,0)
    assert.equal(saves,0)
    fields[1]=3
    assert.throws(observe,/guest/)
    globalThis.location={search:'?guest=1&preset=full_unlock'}
    assert.equal(observe(true).scene,3)
    fields[0]=13
    assert.equal(observe().mode,13)
    assert.equal(saves,0)
    fields[0]=15
    fields[7]=30
    observe()
    assert.equal(saves,0)
  } finally {
    delete globalThis.window
    delete globalThis.location
  }
})

test('a zero-health live launcher still occupies two tiles in the guest observation',()=>{
  const i32=n=>{const b=Buffer.alloc(4);b.writeInt32LE(n);return b}
  const pack=(id,data)=>Buffer.concat([i32(id),i32(data.length),data])
  const chunk=(id,data)=>pack(id,Buffer.concat([i32(1),i32(1),i32(data.length),data]))
  const array=(id,items=[])=>chunk(id,Buffer.concat([i32(0),i32(items.length),Buffer.alloc(12),...items]))
  const base=Buffer.concat([pack(1,i32(0)),pack(14,Buffer.alloc(24)),pack(15,Buffer.alloc(24)),
    ...[30,32,37,47].map(id=>pack(id,i32(0)))])
  const plant=(row,hp,status=0)=>{
    const body=Buffer.alloc(21),data=Buffer.alloc(56)
    body.writeInt32LE(row,17)
    data.writeInt32LE(47)
    data.writeInt32LE(hp,28)
    if(status)data[data.length-status]=1
    return pack(100+row,Buffer.concat([pack(1,body),pack(100,data)]))
  }
  const all=Buffer.concat([chunk(1,Buffer.concat([i32(base.length),base])),
    chunk(14,Buffer.concat([i32(24),pack(100,Buffer.alloc(16))])),chunk(18,i32(0)),
    array(2),array(3,[plant(0,0,5),plant(1,0),plant(2,0,4),plant(3,-1),plant(4,75)]),
    array(5),array(6)])
  const data=Buffer.concat([Buffer.from('PVZP_SAVE4'),Buffer.alloc(2),i32(1),i32(all.length),i32(0),all])
  globalThis.location={search:'?guest=1&preset=full_unlock'}
  globalThis.window={Module:{_pvzAdapterGetState:i=>[15,3,1,0,0,0,0,0,1][i],
    _pvzAdapterSaveNow:()=>1,FS:{readFile:()=>data}}}
  try {
    const s=observe()
    assert.deepEqual(s.plants.map(p=>[p.r,p.hp]),[[1,0],[4,75]])
    const {cells}=board(s)
    assert.equal(cells[1][0].plant.key,101)
    assert.equal(cells[1][1].plant.key,101)
  } finally {
    delete globalThis.window
    delete globalThis.location
  }
})

test('heavy reads stop at flag spawns but never hide the counter',()=>{
  const m={}
  for(const wave of [9,19]) {
    assert.equal(sampling(m,{round:1,wave,t:300,warning:true},20),false)
    assert.equal(sampling(m,{round:1,wave,t:800,warning:true},5670),false)
    assert.equal(sampling(m,{round:1,wave,t:866,warning:true},6500),true)
    assert.equal(sampling(m,{round:1,wave:wave+1},8500),true)
    assert.equal(sampling(m,{round:1,wave:wave+1},10200),false)
  }
  assert.equal(sampling(m,{round:2,wave:0},12000),false)
})

test('lead uses same-round visible tracks and is robust to unknown types',()=>{
  const m={}, s=initial(5)
  const z={...mob(1,780,12),key:7,chilled:false}
  s.enemies=[z]
  track(s,m)
  s.t+=100
  z.x=755
  track(s,m)
  assert.equal(project(s,z,m),89) // Type, chilling and speed precede location-only fallback.
  const center=aim(s,m,[z],1)
  assert.ok(center>730 && center<760)
  assert.equal(project(s,{...z,frozen:true},m),0)
  s.round++
  track(s,m)
  assert.equal(m.history.get(7).length,1)
  assert.ok(Number.isFinite(project(s,{...z,type:32},m)))
  assert.ok(Number.isFinite(project(s,{...z,type:32,chilled:true},m)))
})

test('a leak in a lane without a mower takes priority over building',()=>{
  const s=initial(1),m={}
  s.sun=500
  s.mowers=[0,1,2,4].map(r=>({r,state:1}))
  s.enemies=[mob(3,101)]
  before(s,m)
  const action=sustain(s,m,board(s))
  assert.equal(action.type,20)
  assert.equal(action.r,3)
  assert.equal(action.why,'open lane')
})

test('optional correction changes only pogo tracks and guards a missing mower',()=>{
  const s=initial(10),m={}
  const pogo={...mob(4,690,18),key:42,hp:500}
  const group=[0,1,2,3,4,5].map(i=>({...mob(3,735+i,5),key:i+1}))
  s.enemies=[...group,pogo]
  s.mowers=[]
  track(s,m)
  s.t+=100
  pogo.x=645
  track(s,m)
  const original=aim(s,m,s.enemies,3),other=project(s,group[0],m)
  assert.equal(project(s,pogo,m),47)
  m.pogo=true
  assert.equal(project(s,pogo,m),101)
  assert.equal(project(s,group[0],m),other)
  assert.ok(aim(s,m,s.enemies,3)<original)
  assert.ok(aim(s,m,s.enemies,3)<660)
})

test('no editor calls, cloud writes or restored sessions in the player',()=>{
  for (const file of ['run','observe','input','policy','tactics','timing','lead','browser','sampling']) {
    const src=readFileSync('live/'+file+'.mjs','utf8')
    assert.doesNotMatch(src,/_gardenChange|_gardenEditor|_gardenSandbox|FS\.writeFile|_pvzCloudModeEnable/)
  }
})
