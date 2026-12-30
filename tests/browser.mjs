// Browser regression test for the local analytics page. Never contacts the game.
import {readFileSync,existsSync} from 'node:fs'
import {createRequire} from 'node:module'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {createInterface} from 'node:readline'
import assert from 'node:assert/strict'
import {browserPath} from '../live/browser.mjs'

const {chromium}=createRequire(new URL('../live/package.json',import.meta.url))('playwright-core')
const localFile=path=>pathToFileURL(resolve(path)).href
const record=JSON.parse(readFileSync('benchmarks/wasm.json','utf8'))
const movie=resolve('Videos',record.film.name)
const last=record.rows.at(-1)
const browser=await chromium.launch({headless:true,executablePath:browserPath(),args:['--mute-audio']})
const server=spawn('python3',['-u','scripts/serve.py'],{stdio:['ignore','pipe','pipe']})
const output=createInterface({input:server.stdout})
const url=(async()=>{
  for await(const line of output)if(line.startsWith('Garden Hub  http://127.0.0.1:'))return line.split('  ')[1]
  throw Error('No server URL')
})()
const failures=[]
server.stderr.on('data',data=>{
  if(/error|exception/i.test(data.toString()))console.log(data.toString().slice(-250))
})
const context=await browser.newContext({viewport:{width:1430,height:920},locale:'zh-CN'})
await context.route('**/*', route=>{
  const target=new URL(route.request().url())
  if(target.protocol==='file:'||target.protocol==='blob:'||target.hostname==='127.0.0.1')return route.continue()
  failures.push(target.hostname)
  return route.abort()
})
const page=await context.newPage()
page.setDefaultTimeout(10000)
page.on('pageerror',error=>failures.push(error.message))
const by=(name)=>page.getByRole('button',{name,exact:true})
const time=()=>page.getByLabel('对局时间').inputValue()
const view=async name=>page.screenshot({path:'.build/check-'+name+'.png'})
async function resized(width,height=900) {
  await page.setViewportSize({width,height})
  await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))))
  const dims=await page.evaluate(()=>[document.documentElement.scrollWidth,window.innerWidth])
  assert.ok(dims[0]<=dims[1],width+'px overflow '+dims)
}
async function chooseCheckpoint() {
  await page.getByLabel('定位旗数或策略动作').selectOption('flags')
  await by('下一旗').click()
  await page.waitForFunction(()=>document.querySelector('.run-actions b')?.textContent?.startsWith('1 /'))
  await page.locator('.chapters button').last().click()
  assert.equal(await page.locator('.run-actions b').textContent(),last.flags+' / '+last.flags+' 旗')
  assert.ok(Math.abs(Number(await page.getByLabel('录像事件时间').inputValue())-last.ms/5000)<.08)
}
async function chooseMove() {
  const control=page.getByLabel('定位旗数或策略动作')
  for(const id of ['board','rescue','shots','tree','lead']) {
    const matches=record.moves.filter(a=>{
      if(id==='lead')return a.kind==='fire'&&a.staticX!=null&&a.staticX!==a.x
      if(id==='shots')return a.why==='predicted impact'
      if(id==='tree')return a.why==='timing tree'
      if(a.kind==='fire'||a.why==='timing tree')return false
      return [2,17,20,27,35].includes(a.type)===(id==='rescue')
    })
    if(!matches.length)continue
    await control.selectOption(id)
    const buttons=page.locator('.chapters button')
    assert.equal(await buttons.count(),matches.length)
    const index=Math.floor(matches.length/2),ack=matches[index].ack/5000
    await buttons.nth(index).click()
    await page.waitForFunction(t=>Math.abs(Number(document.querySelector('[aria-label="录像事件时间"]').value)-t)<.02,ack)
    assert.equal(await buttons.nth(index).getAttribute('aria-current'),'step')
    if(id==='lead'){
      const move=matches[index]
      assert.ok((await buttons.nth(index).textContent()).includes(move.staticX+' → '+move.x))
      await page.getByText('横坐标　静止假设 → 实际瞄准').waitFor()
    }
    if(await page.locator('video').count()) {
      await page.waitForFunction(t=>{
        const v=document.querySelector('video')
        return v&&!v.seeking&&v.readyState>=2&&Math.abs(v.currentTime-t)<.02
      },ack)
      if(id==='lead')await view('aim')
    }
  }
  await control.selectOption('flags')
}
try {
  await page.goto(localFile('dist/roof-replay.html'))
  assert.match(await page.locator('link[rel="icon"]').getAttribute('href'),/^data:image\/svg\+xml/)
  await by('播放').waitFor()
  assert.equal(await by('新对照').count(),0)
  await view('offline')
  await page.getByLabel('选择对局').selectOption('1')
  await page.waitForFunction(()=>document.querySelector('input[aria-label="对局时间"]')?.value==='900')
  await by('下一个事件').click()
  assert.equal(await time(),'1150')
  await by('上一帧').click()
  assert.ok(Number(await time())<1150)
  await by('下一帧').click()
  assert.equal(await time(),'1150')
  await by('播放').click()
  await page.waitForFunction(()=>Number(document.querySelector('input[aria-label="对局时间"]').value)>1170)
  await by('暂停').click()
  await page.getByLabel('突出显示路线').selectOption('3')
  const download=page.waitForEvent('download')
  await by('导出').click()
  const saved=await download
  assert.equal(saved.suggestedFilename(),'roof-417.json')
  await page.getByLabel('选择回放或旗数记录').setInputFiles(await saved.path())
  await page.waitForFunction(()=>document.querySelector('select[aria-label="选择对局"]')?.value==='file')
  await page.getByLabel('选择回放或旗数记录').setInputFiles({
    name:'broken.json',mimeType:'application/json',buffer:Buffer.from('{}')})
  await page.getByRole('alert').waitFor()
  await by('关闭错误').click()
  await page.getByLabel('选择回放或旗数记录').setInputFiles('benchmarks/wasm.json')
  await page.getByRole('heading',{name:'Garden Hub 访客局 · 屋顶'}).waitFor()
  await by('关闭').click()
  await by('实机录像').click()
  await chooseCheckpoint()
  await chooseMove()
  await page.getByLabel('选择本机录像',{exact:true}).setInputFiles({
    name:'other.mp4',mimeType:'video/mp4',buffer:Buffer.from('wrong recording')})
  await page.getByRole('alert').waitFor()
  await by('关闭').click()
  for(const width of [320,390,800,1140,1440]){
    await resized(width)
    if(width===390)await view('mobile')
    await by('实机录像').click()
    assert.ok(await page.locator('dialog').evaluate(d=>d.scrollWidth<=d.clientWidth))
    await page.keyboard.press('Escape')
    await by('实机录像').waitFor()
  }
  console.log('Offline selection, playback, seek, import, export and responsive widths OK')
  await page.goto(await url)
  await by('新对照').click()
  await page.getByLabel('随机种子').fill('98')
  await by('运行并回放').click()
  await page.waitForFunction(()=>document.querySelector('select[aria-label="选择对局"]')?.selectedOptions[0].textContent?.includes('98'))
  assert.equal(await page.getByLabel('A 组策略').locator('option').count(),4)
  await by('实机录像').click()
  if(existsSync(movie)) {
    await page.locator('video').waitFor()
    const playable=await page.locator('video').evaluate(v=>v.canPlayType('video/mp4; codecs="avc1.640028"'))
    if(playable) {
      await page.waitForFunction(()=>document.querySelector('video')?.readyState>=1)
      await chooseCheckpoint()
      await page.waitForFunction(t=>{
        const v=document.querySelector('video')
        return v&&!v.seeking&&v.readyState>=2&&Math.abs(v.currentTime-t)<0.1
      },last.ms/5000)
      await view('movie')
      await chooseMove()
      if(record.moves.some(a=>a.why==='timing tree')) {
        await page.getByLabel('定位旗数或策略动作').selectOption('tree')
        await view('tree-move')
        await page.getByLabel('定位旗数或策略动作').selectOption('flags')
      }
      await page.locator('.chapters button').first().click()
      await by('播放录像').click()
      await page.waitForFunction(()=>document.querySelector('video')?.currentTime>0.22)
      await page.getByLabel('相对实机速度').selectOption('1')
      await page.waitForFunction(()=>document.querySelector('video')?.playbackRate===0.2)
      await by('暂停录像').click()
      await by('看结算').click()
      await page.waitForFunction(t=>{
        const v=document.querySelector('video')
        return v&&!v.seeking&&v.paused&&!v.controls&&v.currentTime>t&&v.duration-v.currentTime<.30
      },last.ms/5000)
      await view('finish')
      if(await by('切换录像全屏').count()){
        await by('切换录像全屏').click()
        await page.waitForFunction(()=>document.fullscreenElement)
        await by('切换录像全屏').click()
        await page.waitForFunction(()=>!document.fullscreenElement)
      }
      await resized(390,844)
      assert.ok(await page.locator('dialog').evaluate(d=>d.scrollWidth<=d.clientWidth))
      await view('movie-mobile')
      await resized(1430,920)
      await page.locator('.chapters button').first().click()
      await by('播放录像').click()
      await by('暂停录像').waitFor()
      await page.keyboard.press('Escape')
      await page.waitForFunction(()=>document.querySelector('video')?.paused)
      console.log('Native H.264 decode, seek to final flag and pause on close OK')
    } else console.log('H.264 unsupported in this browser; use a Chrome binary to test playback')
  } else {
    await by('选择本机录像').waitFor()
    console.log('No local movie on this checkout; tested chapter-only viewer')
  }
  console.log('On-demand native comparison OK')
  if(existsSync('dist/local/index.html') && readFileSync('dist/local/index.html','utf8').includes(record.film.sha256)){
    await page.goto(localFile('dist/local/index.html'))
    await page.locator('video').waitFor()
    await page.waitForFunction(()=>document.querySelector('video')?.readyState>=2)
    assert.equal(await page.locator('video').evaluate(v=>v.videoWidth),896)
    await page.locator('.movie-timing .start').evaluate(button=>button.click())
    await page.waitForFunction(()=>{
      const v=document.querySelector('video')
      return v.muted&&!v.paused&&v.currentTime>.15
    })
    await by('暂停录像').click()
    assert.equal(await page.locator('dialog [role=alert]').count(),0)
    if(last.flags>=8&&record.moves.some(m=>m.kind==='fire')){
      assert.equal(await page.getByLabel('定位旗数或策略动作').inputValue(),'highlights')
      await resized(1366,768)
      await view('highlights')
      await page.getByText('首次开炮',{exact:true}).click()
      await page.waitForFunction(t=>Math.abs(document.querySelector('video')?.currentTime-t)<.1,
        record.moves.find(a=>a.kind==='fire').ack/5000)
      const shifts=record.moves.filter(m=>m.staticX!=null&&m.staticX!==m.x)
      if(shifts.length){
        const distance=m=>Math.abs(m.x-m.staticX)
        const largest=shifts.reduce((x,y)=>distance(x)>distance(y)?x:y)
        await page.getByText('预判调整 '+distance(largest)+' 像素',{exact:true}).click()
        await page.waitForFunction(t=>{
          const v=document.querySelector('video')
          return v&&!v.seeking&&Math.abs(v.currentTime-t)<.1
        },largest.ack/5000)
        await view('largest-shift')
      }
      await resized(1430,920)
    }
    await by('看结算').click()
    await page.waitForFunction(()=>document.querySelector('video')?.seeking===false)
    assert.equal(await page.locator('.run-actions b').textContent(),last.flags+' / '+last.flags+' 旗')
    await view('preview')
    console.log('Portable preview launch and seek OK')
  }
  if(existsSync('dist/design.html')) {
    await page.goto(localFile('dist/design.html'))
    assert.match(await page.locator('link[rel="icon"]').getAttribute('href'),/^data:image\/svg\+xml/)
    assert.equal(await page.locator('nav a').count(),await page.locator('article h2').count())
    const diagrams=page.locator('article .diagram')
    const names=['system','learning','training']
    assert.equal(await diagrams.count(),names.length)
    const readme=readFileSync('README.md','utf8')
    for(const [i,name] of names.entries()){
      const file='docs/diagrams/'+name+'.svg'
      assert.ok(readme.includes(']('+file+')'))
      const figure=diagrams.nth(i)
      const image=figure.locator('img')
      assert.equal(await image.getAttribute('src'),'data:image/svg+xml;base64,'+readFileSync(file,'base64'))
      assert.ok(await image.evaluate(img=>img.complete&&img.naturalWidth>0&&img.alt.length>0))
      await figure.screenshot({path:'.build/check-report-'+name+'.png'})
      await resized(375,850)
      const fits=()=>figure.evaluate(el=>el.scrollWidth===el.clientWidth)
      assert.ok(await fits())
      const zoom=figure.locator('button')
      await zoom.click()
      assert.equal(await fits(),false)
      await resized(320,760)
      await page.emulateMedia({media:'print'})
      assert.ok(await fits())
      await page.emulateMedia({media:'screen'})
      await zoom.press('Escape')
      assert.ok(await fits())
      await resized(1430,920)
    }
    console.log('Offline architecture diagrams, mobile zoom and print sizing OK')
    await page.locator('nav a').nth(2).click()
    assert.ok(page.url().endsWith('#s03'))
    if(existsSync('benchmarks/wasm-attempts.csv')){
      const rows=readFileSync('benchmarks/wasm-attempts.csv','utf8').trim().split('\n').slice(1)
      await page.locator('nav a').nth(2).click()
      const bars=page.locator('.trials button')
      assert.equal(await bars.count(),rows.length)
      await page.locator('.trials').scrollIntoViewIfNeeded()
      await page.locator('.trials').screenshot({path:'.build/check-trials.png'})
      const detail=page.locator('.duel')
      const reference=await detail.getAttribute('data-ref')
      const compareRows=detail.locator('tbody tr')
      const summary=detail.locator('summary')
      for(let i=0;i<rows.length;i++){
        const fields=rows[i].split(',')
        const [trial,version,,,result,flags]=fields
        const item=bars.nth(i)
        await item.click()
        const message=await page.locator('.trials output').textContent()
        assert.ok(message.includes('第 '+trial.slice(5)+' 局 · '+version.slice(5)))
        assert.ok(message.includes(flags+' 旗'+(result==='goal'?'达标':'失守')))
        assert.equal(await item.getAttribute('aria-pressed'),'true')
        assert.equal(await compareRows.count(),Number(fields[12])+1)
        assert.ok((await summary.textContent()).includes('第 '+fields[11]+' 轮'))
        assert.equal(await compareRows.last().locator('span').count(),reference&&trial.slice(5)!==reference?4:0)
        const finalState=await compareRows.last().locator('td').allTextContents()
        assert.deepEqual(finalState.slice(1,4).map(s=>s.split(' / ')[0].replaceAll(',','')),fields.slice(14,17))
        if(trial==='match30'&&reference==='27'){
          await summary.click()
          assert.deepEqual(await compareRows.nth(6).locator('td').allTextContents(),
            ['6','1,515 / 4,940','8 / 10','5 / 5','2 / 2'])
          assert.equal(await compareRows.nth(11).locator('td').last().textContent(),'0 / 2')
          assert.equal(await compareRows.nth(13).locator('td').nth(2).textContent(),'0 / 10')
          await detail.screenshot({path:'.build/check-duel.png'})
          await resized(375,850)
          await detail.screenshot({path:'.build/check-duel-mobile.png'})
          await resized(320,760)
          await summary.click()
          await resized(1430,920)
        }
      }
      assert.equal(await page.locator('.trials button[aria-pressed=true]').count(),1)
      await resized(375,850)
      await page.locator('.trials').screenshot({path:'.build/check-trials-mobile.png'})
    }
    for(const width of [320,390,690,1100])await resized(width)
    console.log('Design navigation and responsive widths OK')
  }
  assert.deepEqual(failures,[])
} catch(error) {
  await view('error').catch(()=>{})
  console.error('Page problems',failures)
  throw error
} finally {
  await browser.close()
  if(server.exitCode===null) {
    const close=once(server,'exit')
    server.kill('SIGINT')
    await close
  }
}
