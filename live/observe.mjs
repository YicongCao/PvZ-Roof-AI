// Read the public PvZ-Portable SAVE4 interchange format from our own ephemeral
// guest board. No load, memory inspection, account access or state mutation.
// Emit only current on-board objects, never the precomputed enemy list.
export function observe(progressOnly=false) {
  const m=window.Module
  if (!m?._pvzAdapterGetState) return null
  const read=m._pvzAdapterGetState
  const s={mode:read(0),scene:read(1),board:read(2),round:read(4),wave:read(5),flags:read(6),fade:read(7)}
  if(s.mode!==15 || !s.board || s.scene!==3 || s.fade>0 || read(8)!==1) return s
  if(location.search!=='?guest=1&preset=full_unlock') throw Error('Expected a clean guest session')
  if(progressOnly)return s
  const start=performance.now()
  if(m._pvzAdapterSaveNow(0)!==1) return s
  const a=m.FS.readFile('/saves/userdata/game1_15.v4')
  const v=new DataView(a.buffer,a.byteOffset,a.byteLength)
  const int=i=>v.getInt32(i,true), f=i=>Math.round(v.getFloat32(i,true)*10)/10
  if(String.fromCharCode(...a.slice(0,10))!=='PVZP_SAVE4'||int(12)!==1||int(16)!==a.length-24)
    throw Error('Unexpected SAVE4 version')
  function fields(offset,len) {
    const map={}
    const end=offset+len
    if (end>a.length||len<0) throw Error('Invalid field size')
    while(offset<end) {
      const id=int(offset),size=int(offset+4)
      if(size<0 || offset+size+8>end)throw Error('Malformed SAVE4 field')
      map[id]={at:offset+8,n:size}
      offset+=8+size
    }
    return map
  }
  const chunks=fields(24,a.length-24)
  function pos(id) {
    const {at,n}=chunks[id]
    if(int(at)!==1||int(at+4)!==1||int(at+8)!==n-12)throw Error('Unsupported SAVE4 chunk')
    return at+12
  }
  const single=id=>fields(pos(id)+4,int(pos(id)))
  const base=single(1)
  s.paused=Boolean(a[base[1].at])
  s.sun=int(base[30].at)
  s.t=int(base[32].at)
  // Visible Zomboni tracks only. Nine means all nine columns are clear.
  // Board::IsIceAt uses PixelToGridXKeepOnBoard(left edge + 12).
  if(base[14]?.n!==24||base[15]?.n!==24)throw Error('Unexpected ice fields')
  s.ice=Array.from({length:5},(_,r)=>{
    const left=int(base[14].at+4*r)
    if(!int(base[15].at+4*r)||left>750)return 9
    return Math.min(8,Math.max(0,Math.floor((left+12-40)/80)))
  })
  // Only the presence of the visible "huge wave" announcement, not its timer.
  s.warning=int(base[47].at)>0
  s.cursor=int(single(14)[100].at+12)
  if(int(base[37].at)!==s.wave||s.sun<0||s.sun>9990) throw Error('Stale board')
  function array(id,translate) {
    let p=pos(id)
    const cards=id===18
    const count=int(p+(cards?0:4))
    if(count<0||count>8192)throw Error('Unexpected array length')
    p+=cards?4:20
    const items=[]
    for(let index=0;index<count;index++) {
      const key=cards?index:int(p)
      if(!cards)p+=4
      const n=int(p)
      p+=4
      if(n) {
        const item=fields(p,n)
        const body=item[1]?.at
        const {at:b,n:size}=item[100]
        const obj=body ? {x:int(body),y:int(body+4),w:int(body+8),h:int(body+12),r:int(body+17)} : {}
        const row=translate(b,b+size,obj,key)
        if(row)items.push(row)
      }
      p+=n
    }
    return items
  }
  // Projectile damage can leave a live plant at exactly zero. The
  // dead/squished flags still remove a plant killed by a bite or crush.
  s.plants=array(3,(b,end,o,key)=>a[end-5]||a[end-4]||int(b+28)<0?null:{
    key,r:o.r,c:int(b+4),type:int(b),hp:int(b+28),max:int(b+32),state:int(b+24),
    asleep:!!a[end-3],onBoard:!!a[end-2],imitated:int(end-14)
  })
  s.enemies=array(2,(b,end,o,key)=>{
    const phase=int(b+4),x=f(b+8),type=int(b)
    if(a[b+189] || a[b+137] || a[b+138] || (phase>=1 && phase<=3) || int(b+153)<=0 ||
      o.r<0 || o.r>=5 || x>800 || x< -140 || !a[b+139]) return null
    return {key,r:o.r,x,y:f(b+12),type,phase,hp:int(b+153),helmet:int(b+161),
      shield:int(b+173),air:int(b+181),eat:!!a[b+45],chilled:int(b+125)>0,
      frozen:int(b+133)>0,object:!!a[b+141],targetColumn:type===20?int(b+84):-1}
  })
  s.items=array(5,(b,end,o,key)=>{
    const type=int(b+46)
    if(a[b+20] || a[b+41] || type<1 || type>6) return null
    return {type,key,x:f(b)+o.w/2,y:f(b+4)+o.h/2}
  })
  s.mowers=array(6,b=>a[b+40]?null:{r:int(b+12),state:int(b+36)})
  s.cards=array(18,(b,end,o,key)=>({slot:key,type:int(b+16),imitated:int(b+20),
    active:!!a[b+36],cooldown:a[b+37]?int(b+4)-int(b):0}))
  s.readMs=Math.round((performance.now()-start)*10)/10
  return s
}
