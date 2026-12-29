import { chromium } from 'playwright-core'
import { gzipSync, gunzipSync } from 'node:zlib'
import { execFileSync } from 'node:child_process'
import { homedir } from 'node:os'
import { existsSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

export const origin = 'https://pvz.jingge.space'
export const guest = origin + '/play.html?guest=1&preset=full_unlock'
export const engine = '9982efa2541c69b41da70dd1d600b5915e7c83795690ef13c52ff4c9d7cdd960'
// This list is tied to one deployment. Music spans the final four audio chunks.
// Never request those chunks, even with volume zero. Never use cloud saves.
const allowed = new Set([
  'c329f328f777671c','d1b42186ed93020c','5bca1e29aec65030','1f7f382cb4004bc1',
  'a7a41bcb1da35276','4557db7840fe060a','b495cbde7958963a','5da3e27b9552e7f9',
  '6442f6d547025429','a9cc6602dba0b53a','03e3fb9c07bc21e1','9c64d99216059f6e',
  'fc5654bdffc7dbc6','3bfaff2d979cafef','0d24d5fb40a10cfb','764ba0ac5900189b'
])
const excluded = ['d76f61dc6efd5298','c2b184dd22e3a33c','3e9777b1fc1b522f','c4ec2f0248524e50']
const parts = new Set([...allowed,...excluded])
const extra = new Set(['engine-wasm-9982efa2541c69b4','lang-zh-9a641a0f1ae8862e','lang-en-499d1c7c3fcf535a'])

// The guest engine expects decodable effects even at volume zero. Supply
// locally generated digital silence in the required audio slots.
// Only byte positions for this exact public manifest are retained.
const oggPositions=[
  9082,37404,77542,113189,140368,164941,190284,214888,235024,257833,
  272418,285542,301191,392076,418569,434385,457209,470039,552651,568105,
  605033,620750,686226,745043,754866,758253,832984,861883,888611,919926,
  927589,987163,1001701,1022422,1038542,1053251,1076881,1095818,1116501,1133127,
  1143438,1165913,1206084,1317591,1339288,1363891,1378520,1390346,1412742,1429669,
  1439797,1451935,1520725,1555239,1570069,1576116,1584411,1594047,1650972,1710103,
  1721065,1735863,1750572,1845521,1870502,1888585,4200338,4211428,4224100,4251558,
  4259401,4280095,4298612,4314274,4327234,4338413,4368879,4381554,4401362,4425904,
  4447112,4465805,4472842,4479525,4490288,4513586,4546566,4583810,4602178,4637641,
  4657665,4665482,4699761,4790467,4805574,4832399,4849876,4883401,4897042,4905141,
  4914862,4926889,4933925,4998929,5016892,5022241,5037974,5050115,5060380,5072415,
  5085185,5097288,5121781,5143899,5171962,5184578,5196587,5216200,5223329,5236278,
  5251580,5258561,5267843,5311244,5323020,5334376,5350316,5419719,5431847,5442748,
  5479510,5487634,5517446,5532964,5551751,7163876,
]
function silence(format) {
  const codec=format==='ogg'?['-c:a','libvorbis','-q:a','-1']:['-c:a','pcm_mulaw']
  const bytes=execFileSync('ffmpeg',['-v','error','-f','lavfi','-i','anullsrc=r=8000:cl=mono',
    '-t','0.05',...codec,'-f',format,'-'])
  if(bytes.length>(format==='ogg'?3387:2810))throw Error('Unexpected silence encoding')
  return bytes.map(b=>b^247)
}
// A streaming decoder may seek to the very end of a looping sound. Give
// these slots a full silent Vorbis stream with no trailing bytes. Adjust
// comment padding for the container's lacing overhead, never its samples.
function loopSilence(size) {
  let padding=512
  for(let i=0;i<6&&padding>=0&&padding<size;i++) {
    const b=execFileSync('ffmpeg',['-v','error','-f','lavfi','-i','anullsrc=r=8000:cl=mono',
      '-t','16','-c:a','libvorbis','-q:a','-1','-metadata','comment='+'0'.repeat(padding),'-f','ogg','-'])
    if(b.length===size)return b.map(x=>x^247)
    padding+=size-b.length
  }
  throw Error('Cannot fit silent stream to this guest build')
}
function emptyAudio() {
  const data=Buffer.alloc(40765507-16*2097152,247)
  const ogg=silence('ogg'),au=silence('au')
  for (const offset of oggPositions) ogg.copy(data,offset)
  for(const offset of [392076,1451935,4665482]) {
    const end=oggPositions[oggPositions.indexOf(offset)+1]
    loopSilence(end-offset).copy(data,offset)
  }
  for (const offset of [387851,5248770]) au.copy(data,offset)
  return {ogg,parts:excluded.map((_,i)=>gzipSync(data.subarray(i*2097152,(i+1)*2097152)))}
}
const blank=emptyAudio()

export function browserPath() {
  if (process.env.CHROMIUM_PATH) return process.env.CHROMIUM_PATH
  const cache = join(homedir(),'Library/Caches/ms-playwright')
  if (existsSync(cache)) {
    for (const dir of readdirSync(cache).filter(x=>x.startsWith('chromium_headless_shell-')).sort().reverse()) {
      const path=join(cache,dir,'chrome-headless-shell-mac-arm64/chrome-headless-shell')
      if (existsSync(path)) return path
    }
  }
  const mac='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
  return existsSync(mac) ? mac : undefined
}

async function filterRequest(route) {
  const request=route.request()
  const url=new URL(request.url())
  if (url.origin!==origin || request.method()!=='GET') return route.abort()
  const path=url.pathname
  if (path==='/assets-manifest.json') {
    const response=await route.fetch({maxRedirects:0})
    const m=await response.json()
    if(m.wasm?.sha256!==engine || m.pak?.parts?.length!==20 || m.pak.rawSize!==40765507 ||
      !m.pak.parts.every((p,i)=>parts.has(p.url.match(/^assets\/lawn-([a-f0-9]{16})\.bin$/)?.[1]) &&
        p.offset===i*2097152 && p.rawSize===(i===19?40765507-i*2097152:2097152))) {
      console.error('Unexpected Garden Hub build. Stopping before assets load.')
      return route.abort()
    }
    return route.fulfill({response})
  }
  if (/\.(?:wav|mp3|m4a|webm|ogg|au|mo3|mid|mod|xm|it|zip|pak)$/i.test(path)) return route.abort()
  if (path.endsWith('.bin')) {
    const key=path.match(/^\/assets\/lawn-([a-f0-9]{16})\.bin$/)?.[1]
    const i=excluded.indexOf(key)
    if(i>=0) {
      return route.fulfill({contentType:'application/octet-stream',body:blank.parts[i]})
    }
    if(key==='764ba0ac5900189b') {
      // A single effect straddles the audio-only boundary.
      const response=await route.fetch({maxRedirects:0,timeout:60000})
      const body=gunzipSync(await response.body())
      if (body.length!==2097152) return route.abort()
      body.fill(247,body.length-3557)
      blank.ogg.copy(body,body.length-3557)
      return route.fulfill({contentType:'application/octet-stream',body:gzipSync(body)})
    }
    if(!allowed.has(key) && !extra.has(path.match(/^\/assets\/(.*)\.bin$/)?.[1])) return route.abort()
  }
  return route.continue()
}

export async function launch() {
  const gpu=process.platform==='darwin'?['--use-angle=metal','--enable-gpu']:[]
  const executablePath=browserPath()
  // Full Chrome reserves a toolbar even in headless mode. Size its real
  // surface so that the CSS viewport and the compositor have the same bounds.
  const desktop=executablePath?.includes('Google Chrome.app')
  if(desktop)gpu.push('--window-size=1280,1120')
  const browser=await chromium.launch({headless:true,executablePath,
    args:['--mute-audio',...gpu,'--disable-background-timer-throttling',
      '--disable-renderer-backgrounding','--disable-backgrounding-occluded-windows']})
  const context=await browser.newContext({viewport:desktop?null:{width:1280,height:1030},locale:'zh-CN',
    serviceWorkers:'block',acceptDownloads:false})
  await context.route('**/*',filterRequest)
  await context.addInitScript(()=>{
    localStorage.setItem('pvz_hub_prefs_v1', JSON.stringify({lang:'zh',langExplicit:true,musicVolume:0,sfxVolume:0}))
    localStorage.setItem('pvz_hub_lang_hint_seen_v1','1')
  })
  const page=await context.newPage()
  page.on('pageerror',error=>console.error(String(error).slice(0,200)))
  page.on('requestfailed',r=>console.error('request failed', new URL(r.url()).pathname,r.failure()?.errorText))
  try {
    await page.goto(guest,{waitUntil:'domcontentloaded',timeout:60000})
    return {browser,page}
  }catch(e){await browser.close();throw e}
}

// No audio track is recorded. Close the guest's own Web Audio graph once it
// has initialized. The site's playback pump then skips the mixer completely.
export async function stopPlayback(page) {
  return page.evaluate(async()=>{
    const ctx=window.Module?.SDL3?.audioContext
    if(!ctx)return 'unavailable'
    if(ctx.state!=='closed')await ctx.close()
    return ctx.state
  })
}

export function state(page) {
  return page.evaluate(()=>{
    const m=window.Module
    const c=m?.canvas
    const rect=c?.getBoundingClientRect()
    return {
      mode:m?._pvzAdapterGetState?.(0),scene:m?._pvzAdapterGetState?.(1),
      board:m?._pvzAdapterGetState?.(2),round:m?._pvzAdapterGetState?.(4),
      wave:m?._pvzAdapterGetState?.(5),flags:m?._pvzAdapterGetState?.(6),
      sun:m?._gardenState?.(0),paused:m?._gardenState?.(4),
      ...rect&&{x:rect.x,y:rect.y,w:rect.width,h:rect.height,cw:c.width,ch:c.height}
    }
  })
}
