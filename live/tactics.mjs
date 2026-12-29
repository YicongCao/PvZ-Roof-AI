// Roof survival controller. Coordinates are zero-based, time is in game ticks.
// It never calls the game's editor. The caller executes at most one intent per observation.
import {aim,track,project} from './lead.mjs'
const order=[1,3,2,0,4]
// The eight-cannon formations use 30 tiles. The rear layout trades more
// exposed income for moving the five forward guns away from some imps.
function layout(cob,melon,utility) {
  const launchers=[...order.map(r=>[r,cob]),[2,0],[0,0],[4,0]]
  const protectedCells=[[1,1],[3,1],[1,utility],[3,utility]]
  const income=[[1,0],[3,0],[2,utility],[0,utility],[4,utility]]
  const core=[...protectedCells,...income], ice=order.map(r=>[r,melon])
  const armor=cob===2 ? [...ice,...core] : [...core,...ice]
  return {launchers,protectedCells,income,armor,melon,utility,
    butter:cob===2 ? 3 : 4,expand:cob===2 ? [4,3,5,6] : [3,4,5,6]}
}
const classic=layout(4,3,2),rear=layout(2,4,5)
// The central three columns of the ten-cannon layout can all take shells.
// The outside launchers cover rows 1-3 and 3-5 on each visible wave.
const ten={
  launchers:[[2,0],[0,0],[4,0],[1,0],[3,0],[1,5],[3,5],[2,5],[0,5],[4,5]],
  protectedCells:[[1,2],[3,2],[1,4],[3,4]],
  income:[[2,4],[0,4],[4,4],[2,2],[0,2],[4,2]],
  armor:[3,4,2].flatMap(c=>order.map(r=>[r,c])),
  melon:3,utility:4,butter:5,expand:[3,4,5,6]
}
// Cover the leftmost tile in all five lanes with the same four
// umbrellas. Two guns extend one column closer to thrown imps.
const guarded={
  ...ten,
  launchers:ten.launchers.map(([r,c])=>[r,c===0&&r%2?1:c]),
  protectedCells:[[1,0],[3,0],[1,4],[3,4]],
  armor:ten.armor.map(([r,c])=>[r,c===2&&r%2?0:c])
}
export function formation(name='classic') {
  if(name==='classic')return classic
  if(name==='rear')return rear
  if(name==='ten')return ten
  if(name==='guarded')return guarded
  throw Error('Unknown roof formation')
}
export const isTen=m=>formation(m.formation).launchers.length===10
const danger=new Set([7,12,15,18,21,22,23,32])
const key=a=>[a.kind,a.r,a.c,a.type].join('/')
const shovel=p=>({kind:'shovel',r:p.r,c:p.c,key:p.key,why:'rebuild'})

export function before(s,m) {
  track(s,m)
  if(m.round!==s.round) {
    m.round=s.round
    m.wave=-1
    m.failed={}
    m.air=[]
    m.lastShot={}
    m.recent={}
  }
  if(m.wave!==s.wave) {
    m.wave=s.wave
    m.since=s.t
    m.covered=new Set()
    m.warnStart=null
  }
  if(s.warning&&m.warnStart==null)m.warnStart=s.t
  m.air=m.air.filter(a=>a.t+420>s.t)
  m.lastBoard=s.plants
  m.lastSun=s.sun
  m.hasWarning=typeof s.warning==='boolean'
}

export function onResult(s,a,ok,m) {
  if(a.kind==='collect'||a.kind==='clear'||m.round!==s.round)return
  if(!ok) {
    m.failed[key(a)]=s.t+(a.kind==='plant'&&a.type===33?400:85)
    return
  }
  if(a.kind==='fire')m.air.push({x:a.x,r:a.target,t:s.t,rescue:a.rescue})
  if(a.kind==='fire'&&a.rescue==null)m.lastShot[a.target]=s.t
  if(a.kind==='fire'&&a.pair)m.covered.add(a.target)
  if(a.kind==='plant'&&[2,17,20].includes(a.type))m.recent['lane'+a.r]=s.t
  if(a.kind==='plant'||a.kind==='fire')m.recent[a.type??47]=s.t
}

export function chooseDeck(round,m) {
  const plan=formation(m.formation)
  const tiles=m.lastBoard??[]
  const count=t=>tiles.filter(p=>p.type===t).length
  // Two instant counters are more useful than an ice/coffee pair against
  // vehicles before there is an artillery battery.
  const early=(count(47)<2 && count(44)<5)||m.hasWarning===false
  const deck=early ? [33,27,2,17,20] : [33,27,2,14,35]
  if(count(47)<plan.launchers.length)deck.push(34,47)
  if(count(44)+count(39)<5)deck.push(39)
  if(count(44)<5)deck.push(44)
  if(count(37)<4)deck.push(37)
  if((round>1||isTen(m))&&count(41)<plan.income.length) {
    if(count(1)+count(41)<plan.income.length)deck.splice(5,0,1)
    else deck.push(1)
    deck.push(41)
  }
  for(const type of [20,17,30,34,47,37,39,44,1,41,3])if(!deck.includes(type))deck.push(type)
  return deck.slice(0,10)
}

// During a freeze, the flag bearer may be the only visible enemy.
// Its hit box can still lie off the right edge (x + 36 > 800).
// Give the group time to enter unless a faster or wider target is visible.
function flagInRange(side,followUp=false) {
  return side.some(e=>{
    if(e.type===16&&e.air>0)return false
    if([12,22,23,32].includes(e.type))return true
    if(e.frozen)return e.x<=764
    return e.x<=(danger.has(e.type)?792:followUp?728:756)
  })
}

// A pogo can cross the entire battery while the next wave is still
// outside. Reserve a direct interception for this one close-range case.
export function interceptPogo(s,m,b) {
  if(!isTen(m)||!m.pogo)return
  const threats=s.enemies.filter(e=>e.type===18&&e.object&&e.x<=490&&e.x>0&&!e.frozen)
    .sort((a,b)=>a.x-b.x)
  for(const e of threats) {
    const r=e.r
    if(s.t-(m.recent['lane'+r]??-500)<155||m.air.some(a=>a.rescue===e.key))continue
    if(s.plants.some(p=>p.r===r&&p.type===20))continue
    if(b.slot(20)!==undefined) {
      const candidates=[7,8,6,5,4,3,2,1,0].filter(c=>!b.cells[r][c].plant)
      candidates.sort((i,j)=>Number(!!b.cells[r][j].pot)-Number(!!b.cells[r][i].pot))
      for(const c of candidates) {
        if(!b.cells[r][c].pot&&s.sun<150)continue
        const a=b.grow(20,r,c,'open lane')
        if(a&&!(m.failed[key(a)]>s.t))return a
      }
    }
    if(e.x<90||e.hp<90&&s.mowers.some(v=>v.r===r&&v.state===1))continue
    const lead=project(s,e,m)+(e.chilled?0:55)
    const x=Math.max(88,4*Math.round((e.x+64-lead)/4))
    // The roof row is looked up at click X minus 47. Follow the slope.
    const y=110+85*r+20*Math.max(0,4-Math.floor((x-87)/80))
    const ready=s.plants.filter(p=>p.type===47&&p.state===37&&
      !(m.failed[key({kind:'fire',r:p.r,c:p.c})]>s.t))
    // Keep a charged gun for the other side. Losing an intact mower
    // is recoverable, but losing two forward guns breaks the rotation.
    if(ready.length<=2&&b.count(47)>=8&&s.mowers.some(v=>v.r===r&&v.state===1)&&
      s.enemies.some(v=>v.type===12&&v.x>=410&&
        ![...m.covered].some(lane=>Math.abs(v.r-lane)<=1)))continue
    const gun=ready.find(p=>Math.hypot(x-90-80*p.c,y-105-85*p.r-20*(5-p.c))>=103)
    if(gun)return {kind:'fire',r:gun.r,c:gun.c,x,y,target:r,why:'predicted impact',rescue:e.key}
  }
}

// Ten guns recharge in about 3,480 ticks. A receipt arrives roughly
// 20 ticks after a shot. Reserve both halves independently, including
// across wave boundaries. Release the reserve in the final cleanup.
function savingShot(s,m,row) {
  return s.wave!==20&&s.t-(m.lastShot[row]??-1000)<655
}

export function pairedShot(s,m,b) {
  if(!isTen(m)||s.wave===0||m.covered.size===2)return
  const count=b.count(47)
  if(count<8)return
  // With ten guns a pair can be sustained about every 700 ticks. The first
  // observation of a flag wave comes later because serialization is deferred.
  const age=s.t-m.since, delay=count>=10?100:count===9?182:275
  if(age<delay-(s.wave%10===0?140:0))return
  const ready=s.plants.filter(p=>p.type===47&&p.state===37&&
    !(m.failed[key({kind:'fire',r:p.r,c:p.c})]>s.t))
  if(!ready.length)return
  // After an interception in the upper lanes, fire the remaining
  // shell toward the lower lanes before the regular upper volley.
  const rescuedTop=m.air.some(a=>a.rescue!=null&&a.r<2)
  const vehicles=ready.length===1?s.enemies.filter(e=>e.type===12&&e.x>=410&&e.r!==2):[]
  const nearest=Math.min(...vehicles.map(e=>e.x))
  const pressure=vehicles.reduce((sum,e)=>e.x>nearest+40?sum:sum+(e.r>2?1:-1),0)
  const firstBottom=pressure===0?rescuedTop:pressure>0
  for(const r of firstBottom?[3,1]:[1,3]) {
    if(m.covered.has(r)||m.air.some(a=>a.r===r)||savingShot(s,m,r))continue
    const side=s.enemies.filter(e=>e.x>=410&&Math.abs(e.r-r)<=1&&e.type!==20&&e.type!==24)
    if(!side.length)continue
    if(s.wave%10===0&&!flagInRange(side))continue
    const projected=Math.min(764,Math.max(age<=230?720:640,aim(s,m,side,r)))
    // Keep a fast pogo at the outer edge of the three-lane blast
    // in reach, instead of centering the shot on the crowd behind it.
    const pogo=side.filter(e=>e.type===18&&e.object&&!e.chilled&&!e.frozen)
    const limit=m.pogo&&pogo.length?Math.max(680,Math.min(720,
      4*Math.floor((Math.min(...pogo.map(e=>e.x))-56)/4))):764
    // A vault ends with a discrete 150-pixel step. Aiming at the
    // cluster behind a vault can leave an exposed launcher undefended.
    const vault=side.some(e=>e.type===3&&!e.frozen&&e.x<=716&&
      b.cells[e.r][5].plant?.type===47&&b.cells[e.r][5].plant.c===5&&
      (e.phase!==11||b.cells[e.r][7].pot))
    const x=Math.min(vault?668:764,limit,projected)
    const gun=ready.find(p=>r===1?p.c<2:p.c===5)??ready[0]
    return {kind:'fire',r:gun.r,c:gun.c,x,y:110+85*r,target:r,why:'predicted impact',pair:true,limit,vault}
  }
}

function artillery(s,m,foes) {
  const battery=s.plants.filter(p=>p.type===47)
  // Keep the following pair charged. Extra shots are useful on delayed
  // waves and during the last cleanup before selecting a fresh deck.
  if(isTen(m) && battery.length>=8 && s.t-m.since<(s.wave===20?530:920))return
  const available=battery.filter(p=>p.state===37 && !(m.failed[key({...p,kind:'fire',type:undefined})]>s.t))
  if(!available.length||!foes.length)return
  const since=s.t-m.since
  const exposed=new Set(battery.filter(p=>p.c===5).map(p=>p.r))
  const goals=[]
  for(const r of [1,3]) {
    const side=foes.filter(e=>Math.abs(e.r-r)<=1 && e.x>=410 && e.type!==24)
    if(!side.length||m.air.some(a=>a.r===r))continue
    if(isTen(m)&&battery.length>=8) {
      if(savingShot(s,m,r)||s.wave%10===0&&!flagInRange(side,true))continue
    }
    const big=side.filter(e=>e.type===23||e.type===32)
    const vehicle=side.some(e=>e.type===12||e.type===22)
    const problem=side.filter(e=>danger.has(e.type))
    const close=side.filter(e=>e.x<=600&&danger.has(e.type))
    // Before the pairs are online even ordinary enemies can eat the
    // forward guns. Fire while a shell can still arrive before a bite.
    const approaching=side.filter(e=>exposed.has(e.r)&&e.x<=625&&
      (e.type!==16||!e.air)&&(e.eat||e.hp+e.helmet+e.shield>=160))
    const nearest=Math.min(...problem.map(e=>e.x),...approaching.map(e=>e.x),790)
    const urgent=close.length>0||vehicle||big.length>=2||approaching.length>0
    const score=side.length+problem.length*3+big.length*4+close.length*6+
      (vehicle?7:0)+approaching.length*7
    const mass=battery.length>=6 ? 4 : battery.length>=3 ? 7 : 11
    if(!urgent && score<mass)continue
    if(battery.length<3 && available.length===1 && !urgent && !problem.length && since<720)continue
    if(!urgent && since<355)continue
    if(urgent && since<295 && nearest>645)continue
    if(!urgent && available.length<2 && score<8)continue
    goals.push({r,score,side,approaching})
  }
  goals.sort((a,b)=>b.score-a.score)
  if(!goals.length)return
  const target=goals[0]
  const guard=target.approaching.length>0
  const proposed=aim(s,m,target.side,target.r)
  const x=guard?Math.min(proposed,Math.max(580,
    4*Math.floor((Math.min(...target.approaching.map(e=>e.x))+96)/4))):proposed
  // A click within 100 px of the selected gun can be swallowed during its
  // initial targeting delay. Prefer a more distant gun, otherwise wait.
  const launcher=available.sort((a,b)=>a.c-b.c||a.r-b.r).find(p=>
    Math.hypot(x-90-80*p.c,85*(target.r-p.r)-20*(5-p.c)+5)>=103)
  if(!launcher)return
  return {kind:'fire',r:launcher.r,c:launcher.c,x,y:110+85*target.r,
    target:target.r,why:'predicted impact',guard}
}

export function frost(s,m,b) {
  if(!s.cards.some(c=>c.type===35))return
  const frozen=s.plants.find(p=>p.type===14&&p.asleep)
  // On a large mid-round group, let the first shells land before
  // stopping the giants. Coffee, wake-up and detonation take about
  // 300 ticks. Only start this sequence on wave 10, well before 19.
  const delay=s.t-m.since
  const mature=isTen(m)&&b.count(47)>=8
  const relief=mature&&s.wave===10&&m.covered.size===2&&delay>=175&&delay<=390&&
    s.enemies.some(e=>e.type===32&&e.x<=790&&!e.frozen)
  if(frozen&&(s.wave===10||s.wave===11)&&s.t-(m.recent[14]??-500)<140&&
    s.t-(m.recent[35]??-500)>320)
    return b.place(35,frozen.r,frozen.c,'wake after volley')
  if(!relief&&(!s.warning||m.warnStart==null))return
  if(relief&&b.slot(35)===undefined)return
  // The mid-round flag does not start the roof's final sky drop.
  // Do not delay incoming groups outside the damage boundary there.
  if(mature&&s.wave===9)return
  const age=s.t-m.warnStart
  if(!relief&&frozen&&age>=494&&s.t-(m.recent[35]??-500)>320)
    return b.place(35,frozen.r,frozen.c,'wake before flag')
  if(frozen||s.sun<150||b.slot(14)===undefined||s.wave!==19&&s.sun<400)return
  const reserve=isTen(m)?7:6
  for(const c of [reserve,6,7,5,8,4])for(const r of order) {
    const v=b.cells[r][c]
    if(v.pot&&!v.plant&&!(m.failed[key({kind:'plant',type:14,r,c})]>s.t))
      return b.place(14,r,c,'freeze defense')
  }
  if(s.sun>=175)for(const r of order) {
    const a=b.place(33,r,reserve,'freeze base')
    if(a&&!b.cells[r][reserve].pot&&!(m.failed[key(a)]>s.t))return a
  }
}

export function airDefense(s,m,b) {
  if(!s.enemies.some(e=>e.type===16&&e.air>0&&e.x<520) ||
    b.slot(27)===undefined || s.plants.some(p=>p.type===27))return
  // Blover is global. Search all five lanes for a free pot before buying
  // one. Keep an unusable tile out of the queue after a rejected click.
  for(const existing of [true,false]) {
    if(!existing && s.sun<125)break
    for(const c of [6,5,4,3,2,1,0,7,8])for(const r of order) {
      const cell=b.cells[r][c]
      if(cell.plant||!!cell.pot!==existing)continue
      const a=b.grow(27,r,c,'air defense')
      if(a&&!(m.failed[key(a)]>s.t))return a
    }
  }
}

// When a thrown imp lands, its 20-pixel bite starts 50 pixels to
// the right of its reported x. Protect the threatened tile before
// filling undamaged empty slots elsewhere.
const biteColumn=e=>Math.floor((Math.floor(e.x)+50-40)/80)

export function repairBite(s,m,b) {
  if(!isTen(m)||b.slot(30)===undefined)return
  for(const e of s.enemies) {
    if(e.type!==24||!e.eat)continue
    const c=biteColumn(e)
    const tile=b.cells[e.r]?.[c]
    if(!tile?.plant||![37,41,44].includes(tile.plant.type)||tile.shell?.hp>1750)continue
    const a=b.place(30,e.r,c,'repair bite')
    if(a&&!(m.failed[key(a)]>s.t))return a
  }
}

export function sustain(s,m,b) {
  const {cells,slot,place,grow,count}=b
  const {launchers,protectedCells,income,armor,melon,utility}=formation(m.formation)
  const valid=a=>a && !(m.failed[key(a)]>s.t)
  const canShovel=p=>p && ![2,4,20,27,33,47].includes(p.type)&&valid(shovel(p))&&
    (p.type!==17||!s.enemies.some(e=>e.r===p.r&&Math.abs(e.x-80-80*p.c)<175))
  const front=s.enemies.filter(e=>e.type!==20).sort((a,b)=>a.x-b.x)
  // During the throw a small imp can pass over the guns and land on
  // a protected pumpkin. Wait for a ground position before reacting.
  const land=front.filter(e=>(e.type!==16||e.air===0)&&
    !(isTen(m)&&e.type===24&&(e.phase===71||e.phase===72)))
  function free(r,c) {
    return !cells[r][c].plant && valid({kind:'plant',type:33,r,c})
  }
  function quick(type,r,c,why) {
    if(slot(type)===undefined)return
    const options=[...new Set([c,6,7,5,8,4,3,2,1,0])]
    options.sort((a,b)=>Number(!!cells[r][b].pot)-Number(!!cells[r][a].pot))
    for(const pos of options) {
      if(!free(r,pos))continue
      const a=grow(type,r,pos,why)
      if(valid(a))return a
    }
  }
  const flying=front.filter(e=>e.type===16&&e.air>0)
  // Once a mower has fired the next leak on that lane ends the entire run.
  // A nearby pot in another row can also carry a cherry.
  for(const z of land) {
    if(z.x>330||z.hp<40||s.mowers?.some(v=>v.r===z.r&&v.state===1))continue
    if(s.t-(m.recent['lane'+z.r]??-500)<160)continue
    const a=quick(20,z.r,6,'open lane')
    if(a)return a
    const col=Math.max(0,Math.min(4,Math.floor(z.x/80)))
    for(const c of [col,col+1,col-1]) {
      if(c<0)continue
      for(const r of [z.r,z.r-1,z.r+1]) {
        if(r<0||r>4||!free(r,c))continue
        if(r===z.r&&z.x>40&&slot(17)!==undefined) {
          const defense=grow(17,r,c,'open lane')
          if(valid(defense))return defense
        }
        if(slot(2)===undefined)continue
        const defense=grow(2,r,c,'open lane')
        if(valid(defense))return defense
      }
    }
    if(z.x>48&&s.sun>=25) {
      for(const c of [col,col-1])if(c>=0&&free(z.r,c)&&!cells[z.r][c].pot) {
        const pot=place(33,z.r,c,'block leak')
        if(valid(pot))return pot
      }
    }
  }
  const rocket=artillery(s,m,front)
  if(rocket)return rocket
  const patch=repairBite(s,m,b)
  if(patch)return patch
  for(const z of land) {
    const r=z.r
    // A lone imp chewing a healthy pumpkin can wait for melon splash.
    // Keep lane-clearing cards ready for unprotected artillery and vehicles.
    if(isTen(m)&&z.type===24&&z.eat) {
      const c=biteColumn(z)
      if(cells[r][c]?.shell?.hp>2200&&cells[r][melon].plant?.type===44&&
        land.filter(e=>e.type===24&&e.r===r&&e.eat).length===1)continue
    }
    if(s.t-(m.recent['lane'+r]??-500)<330)continue
    if(s.plants.some(p=>p.r===r&&[2,17,20].includes(p.type)&&Math.abs(80+p.c*80-z.x)<175))continue
    const giant=z.type===23||z.type===32
    const heavy=giant||z.type===12
    const impact=m.air.some(a=>Math.abs(r-a.r)<=1&&Math.abs(z.x+28-a.x)<110)
    const forward=cells[r][5].plant?.type===47&&cells[r][5].plant.c===5
    // A group about to vault an occupied eighth column can land on
    // the gun before another volley. Use the pot while it is in range.
    const vault=forward&&z.type===3&&cells[r][7].pot&&!z.frozen&&
      (z.phase===11||z.phase===12)&&!s.plants.some(p=>p.type===47&&p.state===37)
    const limit=vault?708:heavy?625:forward?585:danger.has(z.type)?565:450
    if(z.x>limit || (impact && !giant && z.x>530))continue
    if(!heavy&&z.type!==24&&!danger.has(z.type)&&z.hp+z.helmet+z.shield<160&&z.x>300)continue
    const crowd=land.filter(e=>Math.abs(e.r-r)<2&&Math.abs(e.x-z.x)<135).length
    const blast=land.filter(e=>e.r===r&&e.x<660).length
    if(!heavy&&z.x>=385&&crowd<2&&!danger.has(z.type)&&!z.eat)continue
    const c=Math.max(2, Math.min(7,Math.round(z.x/80)-1))
    const choices=z.type===12 ? (z.x<(forward?605:525)?[20,2,17]:[17,2,20]) :
      (crowd>=3||giant)?[2,20,17]:blast>=2||z.x<355?[20,17,2]:[17,20,2]
    for(const type of choices) {
      if(slot(type)===undefined || s.t-(m.recent[2]??-500)<112 || s.t-(m.recent[20]??-500)<110)continue
      if(type===20) {
        const a=quick(type,r,6,'clear row')
        if(a)return a
      } else if(type===2) {
        for(const j of [r,r-1,r+1]) {
          if(j<0||j>=5)continue
          for(const k of [c,c+1,c-1]) {
            if(k<0||k>8||!free(j,k))continue
            const a=grow(2,j,k,'group defense')
            if(valid(a))return a
          }
        }
      } else {
        if(z.x<390)continue
        for(const j of [c-1,c,c+1]) {
          if(j<0||j>8)continue
          if(!free(r,j)||Math.abs(z.x-(80+j*80))>140)continue
          const a=grow(17,r,j,'intercept')
          if(valid(a))return a
        }
      }
    }
  }
  // A red giant reaches a front cannon at x≈591. When the instant
  // counters are unavailable, let it swing at an empty pot first.
  if(isTen(m)&&count(47)>=7&&s.sun>=400&&s.wave!==19&&!s.warning&&slot(33)!==undefined) {
    for(const z of land) {
      if(z.type!==32||z.x<608||z.x>675||z.frozen||z.phase===70)continue
      const r=z.r
      if(cells[r][5].plant?.type!==47||cells[r][7].pot||cells[r][7].plant)continue
      if(land.some(e=>e.r===r&&e.type===12&&e.x<685))continue
      if(z.hp<=1800&&m.air.some(a=>Math.abs(r-a.r)<=1&&Math.abs(z.x+28-a.x)<100&&
        s.t-a.t>=250))continue
      const a=place(33,r,7,'delay giant')
      if(valid(a))return a
    }
  }
  // Restore a pot before spending a card on the top layer.
  if(s.wave===19 && s.sun<245 && s.cards.some(c=>c.type===14))return
  if(flying.length && s.sun<200 && s.cards.some(k=>k.type===27))return
  if(s.wave>0 && front.some(e=>danger.has(e.type)&&e.x<625) && s.sun<150)return
  for(const c of [0,1,2,3,4,5])for(const r of order) {
    if(cells[r][c].pot || land.some(e=>e.r===r&&e.x<c*80+140))continue
    const a=place(33,r,c,'restore base')
    if(valid(a))return a
  }
  for(const r of order) {
    const v=cells[r][melon]
    const a=v.plant?.type===39?place(44,r,melon,'slow'):!v.plant?grow(39,r,melon,'restore splash'):undefined
    if(valid(a))return a
  }
  for(const [r,c] of protectedCells) {
    const v=cells[r][c]
    if(v.plant?.type===37||slot(37)===undefined||!cells[r][melon].plant)continue
    if(c===0&&v.plant?.type===1&&count(1)+2*count(41)<10)continue
    if(land.some(z=>z.r===r && z.x<410))continue
    if(c===utility&&(cells[r][melon].plant?.type!==44||count(47)<1))continue
    const a=v.plant?canShovel(v.plant)&&shovel(v.plant):grow(37,r,c,'protect from above')
    if(valid(a))return a
  }
  for(const [r,c] of income) {
    const v=cells[r][c]
    if(v.plant?.type===41)continue
    if(c>=2&&!cells[r][melon].plant)continue
    if(v.plant?.type===1) {
      const a=place(41,r,c,'double income')
      if(valid(a))return a
    } else if(slot(1)!==undefined&&(!v.plant||s.cards.some(k=>k.type===41))){
      const a=v.plant?canShovel(v.plant)&&shovel(v.plant):grow(1,r,c,'income')
      if(valid(a))return a
    }
  }
  const shield=()=>{
    for(const [r,c] of armor) {
      const v=cells[r][c]
      if(!v.plant || v.shell&&v.shell.hp>1150 || ![37,41,44].includes(v.plant.type))continue
      const a=place(30,r,c,'protect core')
      if(valid(a))return a
    }
  }
  if(front.some(e=>e.type===24)) {
    const a=shield()
    if(a)return a
  }
  if(count(44)+count(39)<5 && s.cards.some(k=>k.type===39) && s.sun<300)return
  const queued=isTen(m)&&launchers.filter(([r,c])=>
    cells[r][c].plant?.type===34&&cells[r][c+1].plant?.type===34).length
  const backReady=s.plants.filter(p=>p.type===47&&p.c<2).length
  for(const [r,c] of launchers) {
    // Exposed cannons cannot wear a pumpkin. Wait for covering fire
    // from the back before upgrading the forward kernels.
    if(isTen(m)&&c===5&&backReady<3)continue
    const parts=[cells[r][c],cells[r][c+1]]
    if(parts.some(v=>v.plant?.type===47))continue
    if(parts.every(v=>v.plant?.type===34)) {
      if(count(47)>=4 && s.sun<625+50*count(47) && s.wave>0)return
      const a=place(47,r,c,'upgrade pair')
      if(valid(a))return a
      if(count(47)<4&&s.cards.some(k=>k.type===47&&k.cooldown<900)&&s.sun<800)return
      continue
    }
    // Retain income until the prepared kernels can actually be upgraded.
    if(queued>=2&&s.sun<750+50*count(47))continue
    if(isTen(m)) {
      const removable=parts.filter(v=>v.plant?.type===1).length
      if(removable&&count(1)+2*count(41)-removable<9)continue
    } else if(c===0&&count(41)<4&&count(1)+2*count(41)<10)continue
    if(slot(34)===undefined)continue
    for(const v of parts) {
      if(v.plant?.type===34)continue
      const a=v.plant?canShovel(v.plant)&&shovel(v.plant):grow(34,r,v.c,'build pair')
      if(valid(a))return a
    }
  }
  if(s.sun>=375&&count(47)>=5||count(47)>=6&&s.sun>=250) {
    const a=shield()
    if(a)return a
  }
  const reserve=isTen(m)?7:6
  // Only the central lane is covered by both halves of a volley.
  // Keep one vacant pot here for a blover or freeze. Allow temporary
  // pots in any lane when an actual counter is needed.
  if(s.sun>125)for(const r of isTen(m)?[2]:order) {
    if(cells[r][reserve].pot||land.some(e=>e.r===r&&e.x<650))continue
    const a=place(33,r,reserve,'reserve tile')
    if(valid(a))return a
  }
}
