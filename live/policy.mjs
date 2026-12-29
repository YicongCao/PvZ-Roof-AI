import {before,chooseDeck,sustain,frost,formation,airDefense,pairedShot,interceptPogo} from './tactics.mjs'
export {onResult} from './tactics.mjs'
import {consider,timeCherry} from './timing.mjs'
export const first=[1,33,32,34,39,44,17,4,2,41]
const cost=[100,50,150,50,25,175,150,200,0,25,75,75,75,25,75,125,25,50,325,25,125,100,175,125,0,25,125,100,125,125,125,100,100,25,100,75,50,100,50,300,250,150,150,225,200,50,125,500]
const rows=[2,1,3,0,4]
export function price(s,type) {
  return cost[type]+(type>=40 ? 50*s.plants.filter(p=>p.type===type).length : 0)
}
export function board(s) {
  const cells=Array.from({length:5},(_,r)=>Array.from({length:9},(_,c)=>({r,c})))
  for (const p of s.plants) {
    const cell=cells[p.r]?.[p.c]
    if (!cell)continue
    if(p.type===33)cell.pot=p
    else if(p.type===30)cell.shell=p
    else {
      cell.plant=p
      if(p.type===47 && p.c<8)cells[p.r][p.c+1].plant=p
    }
  }
  const slot=type=>s.cards.find(k=>k.type===type&&k.active&&price(s,type)<=s.sun)?.slot
  const place=(type,r,c,why)=>{
    const key=slot(type)
    if(key===undefined||!cells[r]?.[c]||c>=(s.ice?.[r]??9))return
    return {kind:'plant',r,c,slot:key,type,why}
  }
  const grow=(type,r,c,why)=>cells[r][c].pot ? place(type,r,c,why) : place(33,r,c,why)
  const count=type=>s.plants.filter(p=>p.type===type).length
  return {cells,slot,place,grow,count}
}
export function pickup(s) {
  const item=s.items.find(it=>it.type>=4&&it.x>10&&it.x<791&&it.y>90&&it.y<591)
  if(item)return {kind:'collect',x:item.x,y:item.y,type:item.type,key:item.key}
}
export function opening(s,m={}) {
  const {cells,slot,place,grow,count}=board(s)
  const {expand,melon,butter}=formation(m.formation)
  const foes=s.enemies.filter(e=>e.type!==20).sort((a,b)=>a.x-b.x)
  const lanes=rows.map(r=>{
    const mobs=foes.filter(e=>e.r===r)
    const defenders=cells[r].map(x=>x.plant?.type)
    const strength=defenders.reduce((sum,p)=>sum+({32:1,34:0.95,39:2.4,44:2.7}[p]||0),0)
    return {r,x:mobs[0]?.x??999,mobs,strength,covered:[4,17,2].some(k=>defenders.includes(k))}
  }).sort((a,b)=>a.x-b.x)
  const start=count(1)+count(41)
  for(const {r,x,mobs,strength,covered} of lanes) {
    if(covered||!mobs.length) continue
    const heavy=mobs.some(e=>e.helmet>500||e.hp>600)
    const armor=mobs.reduce((sum,e)=>sum+e.hp+e.helmet+e.shield,0)
    if(!strength&&x<395 || x<340 || (heavy&&x<510&&strength<2) || (armor>950&&x<462)) {
      const c=Math.min(5,Math.max(2,Math.floor((x-40)/80)))
      for(let j=c;j>=2;j--) {
        if(cells[r][j].plant)continue
        for (const type of [17,2]) {
          if(slot(type)===undefined)continue
          const a=grow(type,r,j,'emergency')
          if(a)return a
        }
      }
    }
  }
  for(const lane of lanes) {
    if(lane.covered || lane.strength || !lane.mobs.length)continue
    const r=lane.r
    if(start<6 && lane.x>480 && !cells[r][2].plant && slot(4)!==undefined)
      return place(4,r,2,'first contact')
    if(!cells[r][2].plant && (start>=4||lane.x<520)) {
      const a=grow(32,r,2,'uncovered lane')||grow(34,r,2,'uncovered lane')
      if(a)return a
    }
  }
  if(start<10&&slot(1)!==undefined) {
    for(const c of [0,1])for(const r of rows) {
      if(!cells[r][c].plant)return grow(1,r,c,'income')
    }
  }
  if(start>=5)for(const {r,strength,covered} of lanes) {
    if(strength||covered||cells[r][2].plant)continue
    const a=grow(32,r,2,'cover')||grow(34,r,2,'cover')
    if(a)return a
  }
  if(start>=9&&s.wave>=5) {
    const line=m.formation==='ten'?4:0
    for(const r of m.formation==='ten'?[2,0,4]:[1,3]) {
      const v=cells[r][line]
      if(v.plant?.type===1&&slot(41)!==undefined)return place(41,r,line,'double income')
      if(line===4&&v.pot&&!v.plant&&s.sun>=125&&slot(1)!==undefined)return place(1,r,line,'income')
    }
  }
  if(start>=5&&slot(33)!==undefined&&s.sun>=75) {
    for(const c of expand.slice(0,s.wave<6?1:s.wave<10?2:4))for(const {r} of lanes)
      if(!cells[r][c].pot&&lanes.find(l=>l.r===r).x>c*80+150)
        return place(33,r,c,'expand')
  }
  if(start>=7) {
    const ordered=[1,3,2,0,4]
    for(const r of ordered) {
      const c=cells[r].findIndex(v=>v.plant?.type===39)
      if(c!==-1&&slot(44)!==undefined)return place(44,r,c,'slow')
    }
    for(const r of ordered) {
      if(cells[r][melon].plant)continue
      const a=s.sun>=300 && grow(39,r,melon,'splash')
      if(a)return a
    }
  }
  if(start>=7)for(const {r,x,mobs,strength} of lanes) {
    if(x>500||strength>2||!mobs.length)continue
    if(!cells[r][butter].plant&&cells[r][butter].pot&&slot(34)!==undefined)return place(34,r,butter,'butter')
  }
}
export function decide(s,m={}) {
  if(!s.cards||s.paused)return
  before(s,m)
  if(s.flags>=(s.round+1)*2)return
  consider(s,m)
  if(s.cursor!==0)return {kind:'clear'}
  const b=board(s)
  const a=airDefense(s,m,b)||frost(s,m,b)||interceptPogo(s,m,b)||pairedShot(s,m,b)||pickup(s)||
    timeCherry(s,m,b)||(s.round===0?opening(s,m):sustain(s,m,b))
  // Preserve instant answers while repairing the ten-cannon formation.
  // Starting a new income plant, defending a lane and replacing a bitten
  // shell may still use the reserve.
  if(a?.kind==='plant'&&m.formation==='ten'&&s.round>0&&s.wave>0&&
    ['upgrade pair','build pair','protect from above','double income','slow',
      'reserve tile','protect core'].includes(a.why)) {
    const reserve=s.wave===19?225:s.round===1?75:150
    if(s.sun-price(s,a.type)<reserve)return
  }
  return a
}

// Selecting a card also marks it inactive. A card still on the cursor after
// clicking an icy or occupied square is a rejection, not a successful plant.
export function planted(s,a,sent) {
  return !!sent&&s.cursor===0&&(s.cards[a.slot].cooldown>0||
    s.plants.some(p=>p.type===a.type&&p.r===a.r&&p.c===a.c))
}

export const version='roof-v1.10'
export function deckFor(round,m={}) {
  return round ? chooseDeck(round,m) : first
}
