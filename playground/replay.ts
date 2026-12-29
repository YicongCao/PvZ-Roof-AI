// The recorder stores authoritative sampled states. Seeking never integrates physics.
export const maxBytes = 16 * 1024 * 1024
export const revision = '198b2155c88a92e7dc057180e2876f167b23aab9'
export const deck = [2, 33, 32, 1, 3, 17, 20, 39, 30, 34]
export type Enemy = [id:number, type:number, row:number, x:number, hp:number, maxHP:number, armor1:number, armor2:number]
export type Plant = [id:number, type:number, row:number, col:number, hp:number, maxHP:number]
export type Frame = {
  t:number; wave:number; sun:number; cd:number[]; enemies:Enemy[]; plants:Plant[]
  shots:[type:number, row:number, x:number][]
}
export type EndState = 'lost'|'cutoff'|'round_end'
export type TraceEvent = { t:number; kind:EndState|'plant'|'reject'|'wave'|'drop'; args:number[] }
export const featureNames:Record<string,string> = {
  visible:'可见数', central:'中三路数量',near:'近处数量',front_x:'最前 X',central_front_x:'中三路最前 X',
  outer_front_x:'外侧最前 X',pogo:'中三路跳跳',football:'中三路橄榄球',poles:'中三路撑杆',vehicles:'中三路车辆',
}
type Decision = {t:900; path:[string,number,'<='|'>',number][]}
export type ViewEvent = TraceEvent | {kind:'decision';t:number;args:number[];path:Decision['path']}
export type Run = {
  id:string; label:string; ticks:number; result:EndState; ignored:number; actions:number[][]
  frames:Frame[]; events:TraceEvent[]; decision?:Decision
}
export type Pack = {
  format:'pvz-roof-replay'; version:1; engine:string; revision:string; mode:'survival_roof'
  scenario:'roof-pults-v1'; seed:number; tickHz:100; deck:number[]; stride:number; limit:number; runs:Run[]
}

function valid(ok:unknown, message='记录字段或取值无效'): asserts ok {
  if (!ok) throw new Error(message)
}

function uint(v:unknown, high:number, low=0): v is number {
  return typeof v === 'number' && Number.isInteger(v) && v>=low && v<=high
}

function list(v:unknown, high:number, low=0): v is unknown[] {
  return Array.isArray(v) && v.length>=low && v.length<=high
}

function tuple(v:unknown, n:number): v is number[] {
  return list(v,n,n) && v.every(x=>uint(x,10_000_000,-5000))
}

function codeText(v:unknown, n:number): v is string {
  return typeof v === 'string' && v.trim().length>0 && v.length<=n && !/[\u0000-\u001F\u007F]/.test(v)
}

function checkFrame(f:Frame, previous:number, run:Run, pack:Pack) {
  valid(f && uint(f.t,run.ticks,previous+1) && f.t-previous<=pack.stride, '采样时刻缺失或未按时间排序')
  valid(uint(f.wave,20) && uint(f.sun,9990) && tuple(f.cd,10) && f.cd.every(t=>t>=0))
  valid(list(f.enemies,1024) && list(f.plants,512) && list(f.shots,1024))
  const ids = new Set<number>()
  for (const v of [...f.enemies,...f.plants]) {
    valid(Array.isArray(v) && tuple(v,v.length) && v[0]>=0 && !ids.has(v[0]) && uint(v[2],4) && v[4]>0 && v[5]>0)
    ids.add(v[0])
  }
  valid(f.enemies.every(v=>v.length===8 && uint(v[1],32) && uint(v[3],5000,-5000) && v[6]>=0 && v[7]>=0))
  valid(f.plants.every(v=>v.length===6 && uint(v[1],48) && uint(v[3],8)))
  valid(f.shots.every(v=>tuple(v,3) && uint(v[0],13) && uint(v[1],4) && uint(v[2],5000,-5000)))
}

function checkEvents(run:Run, times:Set<number>) {
  valid(list(run.events,5000,1) && list(run.actions,1200) && uint(run.ignored,run.actions.length))
  let last=-1, index=0
  for (const a of run.actions) {
    valid(tuple(a,4) && uint(a[0],11999,last+1) && uint(a[1],9) && uint(a[2],4) && uint(a[3],8))
    last=a[0]
  }
  last=-1
  for (const [i,e] of run.events.entries()) {
    valid(e && uint(e.t,run.ticks,last) && times.has(e.t) && Array.isArray(e.args), '事件与采样时刻不匹配')
    last=e.t
    if (e.kind==='plant' || e.kind==='reject') {
      const a=run.actions[index++]
      valid(a && tuple(e.args,6) && e.t===a[0] && e.args[0]===a[1] && e.args[1]===a[2] &&
        e.args[2]===a[3] && uint(e.args[3],1) && uint(e.args[4],9990) && e.args[5]>=0 &&
        (e.kind!=='reject' || e.args[4]===0), '动作与执行回执不一致')
    } else if (e.kind==='wave') valid(tuple(e.args,1) && uint(e.args[0],20,1))
    else if (e.kind==='drop') valid(tuple(e.args,2) && e.args[0]>e.args[1] && e.args[1]>=0)
    else valid(e.kind===run.result && e.t===run.ticks && !e.args.length && i===run.events.length-1)
  }
  valid(index+run.ignored===run.actions.length && run.events.at(-1)?.kind===run.result &&
    run.actions.slice(index).every(a=>a[0]>=run.ticks), '缺少动作或终局回执')
}

export function parsePack(input:unknown):Pack {
  const pack = input as Pack
  valid(pack && pack.format==='pvz-roof-replay' && pack.version===1, '只支持 pvz-roof-replay v1 文件')
  valid(pack.engine==='FinBird/PvZ-Emulator' && pack.revision===revision &&
    pack.scenario==='roof-pults-v1' && pack.mode==='survival_roof' && pack.tickHz===100, '引擎版本或实验场景不匹配')
  valid(uint(pack.seed,4294967295) && uint(pack.stride,100,5) && uint(pack.limit,12000,1))
  valid(tuple(pack.deck,10) && pack.deck.every((id,i)=>id===deck[i]), '卡组不匹配')
  valid(list(pack.runs,8,1), '每份回放需要 1 至 8 个策略')
  const ids = new Set<string>()
  for (const run of pack.runs) {
    valid(run && codeText(run.id,40) && /^[\w-]+$/.test(run.id) && !ids.has(run.id) && codeText(run.label,40))
    ids.add(run.id)
    valid(uint(run.ticks,pack.limit,1) && ['lost','cutoff','round_end'].includes(run.result))
    valid(run.result!=='cutoff' || run.ticks===pack.limit, '截止时间与记录上限不一致')
    valid(list(run.frames,12001,2) && run.frames[0]?.t===0 && run.frames.at(-1)?.t===run.ticks, '缺少初始帧或终局帧')
    let last=-1
    const times=new Set<number>()
    for (const f of run.frames) {
      checkFrame(f,last,run,pack)
      last=f.t
      times.add(f.t)
    }
    checkEvents(run,times)
    if (run.decision!==undefined) {
      const d=run.decision
      valid(d && d.t===900 && times.has(d.t) && list(d.path,3) &&
        d.path.every(p=>list(p,4,4) && typeof p[0]==='string' && Object.hasOwn(featureNames,p[0]) &&
          uint(p[1],1024) && uint(p[3],1024) && (p[2]==='<='?p[1]<=p[3]:p[2]==='>'&&p[1]>p[3])) &&
        run.actions.every(a=>a[0]>d.t), '决策树路径无效')
    }
    valid(run.actions.every(a=>a[0]<pack.limit))
  }
  return pack
}

export function frameAt(run:Run, t:number) {
  const frames=run.frames
  let lo=0,hi=frames.length
  while(lo+1<hi) {
    const mid=(lo+hi)>>1
    if(frames[mid].t<=t) lo=mid
    else hi=mid
  }
  return frames[lo]
}

export function adjacent(times:number[], t:number, direction:number) {
  if (direction>0) return times.find(v=>v>t) ?? times.at(-1) ?? t
  for (let i=times.length-1;i>=0;i--) if (times[i]<t) return times[i]
  return 0
}

export const sec=(t:number)=>(t/100).toFixed(2)
export const endLabel={lost:'失守',cutoff:'采样截止',round_end:'轮次结束'}
const names:Record<number,string>={
  1:'向日葵',2:'樱桃炸弹',3:'坚果墙',4:'土豆雷',14:'寒冰菇',17:'窝瓜',20:'火爆辣椒',27:'三叶草',
  30:'南瓜头',32:'卷心菜投手',33:'花盆',34:'玉米投手',35:'咖啡豆',37:'叶子保护伞',39:'西瓜投手',
  41:'双子向日葵',44:'冰西瓜',47:'玉米加农炮'
}
export const plantName=(type:number)=>names[type] ?? '植物 '+type
const foes=['普通','摇旗','路障','撑杆','铁桶','读报','铁门','橄榄球','舞王','伴舞','鸭子','潜水','冰车','雪橇','海豚','小丑','气球','矿工','跳跳','雪人','蹦极','梯子','投石车','巨人','小鬼']
export const enemyName=(type:number)=>foes[type] ?? (type===32?'红眼巨人':'敌人 '+type)
export function viewEvents(run:Run):ViewEvent[] {
  if(!run.decision) return run.events
  return [...run.events,{t:run.decision.t,kind:'decision',args:[run.actions[0]?.[0]??-1],path:run.decision.path}]
}
export function eventText(e:ViewEvent) {
  const [x,y,z,mask,cost,cd]=e.args
  switch(e.kind) {
    case 'decision': return ['决策树 · '+(x<0?'跳过':sec(x)+' 秒投放'),
      e.path.map(([key,v,op,c])=>featureNames[key]+' '+v+(op==='<='?' ≤ ':' > ')+c).join('，')]
    case 'plant': return [plantName(deck[x])+' · 第 '+(y+1)+' 路 '+(z+1)+' 列','投放成功，消耗 '+cost+' 阳光'+(!mask?'，动作掩码不一致':'')]
    case 'reject': return [plantName(deck[x])+' · 操作被拒绝', '第 '+(y+1)+' 路 '+(z+1)+' 列，'+(cd>0?'还需冷却 '+sec(cd)+' 秒':mask?'动作掩码与结果不一致':'当前不可种植')]
    case 'wave': return ['第 '+x+' 波入场','']
    case 'drop': return ['在场 '+x+' → '+y,'单帧减少 '+(x-y)]
    default: return [endLabel[e.kind], '']
  }
}
