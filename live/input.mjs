import {setTimeout as wait} from 'node:timers/promises'
import {state} from './browser.mjs'

// All positions are in the unscaled 800 × 600 client coordinate space.
export const cell=(r,c)=>[80+80*c,110+85*r+20*Math.max(0,5-c)]
export function controls(page,rect) {
  const point=(x,y)=>[rect.x+x*rect.w/800, rect.y+y*rect.h/600]
  const click=(x,y,button='left')=>page.mouse.click(...point(x,y),{button})
  async function send(action) {
    const {kind,r,c,slot,x,y}=action
    if(kind==='collect') {await click(x,y);return true}
    if(kind==='clear') {await click(380,74,'right');return true}
    if(kind==='plant') {
      const picked=await page.evaluate(n=>window.Module._pvzSelectSeedSlot(n),slot)
      if (picked!==1) return false
      await click(...cell(r,c))
      return true
    }
    if(kind==='shovel') {
      await click(643,34)
      await wait(38)
      await click(...cell(r,c))
      return true
    }
    if(kind==='fire') {
      const [cx,cy]=cell(r,c)
      await click(cx+10,cy-5)
      await wait(65)
      await click(x,y)
      return true
    }
    throw Error('Unknown command')
  }
  async function choose(deck) {
    if(deck.length!==10||new Set(deck).size!==10||deck.some(n=>!Number.isInteger(n)||n<0||n>=48))
      throw Error('Expected ten distinct seed IDs')
    for(const card of deck) {
      await click(46+53*(card%8),158+70*Math.floor(card/8))
      await wait(153)
    }
    await wait(550)
    await click(230,565)
    await wait(700)
  }
  return {send,click,choose}
}

export async function enterRoof(page) {
  await page.waitForFunction(()=>window.Module?._pvzAdapterGetState?.(1)===0,null,{timeout:75000})
  const ctrl=controls(page,await state(page))
  for(let n=0;n<25;n++) {
    const current=await state(page)
    if(current.scene===1) break
    if(current.scene!==0)throw Error('Unexpected start screen')
    await ctrl.click(400,560)
    await wait(540)
  }
  await wait(1700)
  if((await state(page)).scene!==1)throw Error('Failed to reach menu')
  await ctrl.click(540,389)
  await wait(900)
  if((await state(page)).scene!==7)throw Error('Survival menu unavailable')
  await ctrl.click(708,473)
  await wait(6000)
  const s=await state(page)
  if(s.mode!==15||s.round!==0||s.flags!==0||s.scene!==2||s.board!==1)
    throw Error('Roof Endless guest entry failed')
  return ctrl
}
