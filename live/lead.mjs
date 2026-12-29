// Visible history only. Aim in unscaled, 800 × 600 client coordinates.
import model from '../benchmarks/lead.json' with {type:'json'}
import pogo from '../benchmarks/pogo.json' with {type:'json'}

export function track(s,m) {
  const seen=new Map()
  for(const e of s.enemies) {
    const history=(m.trackRound===s.round ? m.history?.get(e.key) : null)??[]
    const track=history.filter(p=>p.t>=s.t-155&&p.r===e.r&&p.type===e.type)
    track.push({x:e.x,t:s.t,r:e.r,type:e.type})
    seen.set(e.key,track)
  }
  m.history=seen
  m.trackRound=s.round
}

export function project(s,e,m) {
  if(e.eat||e.frozen)return 0
  let best=56, moved=-1
  for(const p of m.history?.get(e.key)??[]) {
    const dt=s.t-p.t
    const d=Math.abs(100-dt)
    if(d>=best)continue
    best=d
    moved=Math.max(0,Math.min(8,Math.round((p.x-e.x)*20/dt)))
  }
  const a=e.type,b=Number(!!e.chilled),c=Math.floor(e.x/150),d=moved
  const groups=[a+'/'+b+'/'+c+'/'+d,a+'/'+b+'/*/'+d,a+'/'+b+'/'+c,a+'/'+b,
    '*/'+b+'/*/'+d,'*/'+b]
  const source=m.pogo&&a===18?pogo:model
  for(const key of groups) {
    if(Object.hasOwn(source.medians,key))return source.medians[key]
  }
  throw Error('Missing lead model fallback')
}

// Project a damage rectangle, then search candidate impacts for the greatest
// threat coverage. Keep a margin for speed changes and launch latency.
export function aim(s,m,side,row) {
  const forecast=side.map(e=>{
    const giant=e.type===23||e.type===32, vehicle=e.type===12||e.type===22
    const x=e.x-project(s,e,m)
    const center=x+(giant?45:vehicle?76:e.type===7?78:57)
    const half=giant?62:vehicle?76:21
    const radius=e.r===row?108:90
    let weight=1+Math.min(1800,e.hp+e.helmet+e.shield)/600
    if(giant||vehicle||e.type===15)weight+=9
    if(e.type===7||e.type===18||e.type===21)weight+=4
    // A pogo can clear several occupied cells during one cannon flight.
    // Preserve a margin for a second jump when there is no mower left.
    let reach=half+radius
    if(m.pogo&&e.type===18&&!e.frozen&&e.x<720) {
      weight+=s.mowers?.some(v=>v.r===e.r&&v.state===1)?18:50
      if(!e.chilled) {
        weight*=1.5
        reach-=60
      }
    }
    if(x<525)weight*=2
    return {center,reach,weight}
  })
  let best=-1, target=716
  for(let x=460;x<=776;x+=4) {
    let score=0
    for(const p of forecast) {
      const ratio=Math.abs(p.center-(x-7))/p.reach
      if(ratio<1)score+=p.weight*(1-0.45*ratio*ratio)
    }
    if(score>best){best=score; target=x}
  }
  return target
}
