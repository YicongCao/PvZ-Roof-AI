// Frozen policy trained on paired FinBird counterfactuals. Its clock starts
// 600 ticks before first contact. Align the observed first spawn in each wave.
import model from '../benchmarks/policy-tree.json' with {type:'json'}

export function predict(enemies) {
  const visible=enemies.filter(e=>e.x>=0&&e.x<=760)
  const center=visible.filter(e=>e.r>=1&&e.r<=3)
  const first=list=>Math.min(...list.map(e=>Math.round(e.x)),761)
  const observation={
    visible:visible.length,central_front_x:first(center),front_x:first(visible),
    pogo:center.filter(e=>e.type===18).length
  }
  let node=model.tree
  const path=[]
  while(node.feature) {
    const v=observation[node.feature]
    if(!Number.isFinite(v))throw Error('Unknown decision feature')
    path.push([node.feature,v,v<=node.cut?'<=':'>',node.cut])
    node=v<=node.cut?node.left:node.right
  }
  return {observation,path,tick:node.tick}
}

export function consider(s,m) {
  if(!s.wave||m.timing?.wave===s.wave&&m.timing.round===s.round)return
  if(s.t-m.since<model.decision-600)return
  const p=predict(s.enemies)
  m.timing={...p,round:s.round,wave:s.wave,observed:s.t,
    due:p.tick===-1?null:m.since+p.tick-600}
}

export function timeCherry(s,m,b) {
  const a=m.timing
  if(a?.round!==s.round || a.wave!==s.wave || a.due===null || s.t<a.due || s.t>a.due+150)return
  // Only apply to an accessible central pot. Prioritize ongoing protection,
  // avoid firing into a pending cannon impact, and conserve opening income.
  const cell=b.cells[2][6]
  if(!cell.pot||cell.plant||s.sun<225||b.slot(2)===undefined||m.air.length>0)return
  const area=s.enemies.filter(e=>e.r>=1&&e.r<=3&&e.x>=420&&e.x<=675)
  const mass=area.reduce((sum,e)=>sum+Math.min(1800,e.hp+e.shield+e.helmet),0)
  if(area.length<3 || mass<2200 || s.sun<500&&mass<3500)return
  return {...b.place(2,2,6,'timing tree'),tick:a.tick,observed:a.observed,due:a.due,targets:area.length}
}
