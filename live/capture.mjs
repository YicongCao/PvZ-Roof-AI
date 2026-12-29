// Sample the actual composited game canvas on the monotonic clock. Keep all
// intervals including seed selection, and playback at 30 fps for exactly 5×.
import {spawn} from 'node:child_process'
import {createWriteStream, writeFileSync} from 'node:fs'
import {join} from 'node:path'
import {setTimeout as wait} from 'node:timers/promises'
import {once} from 'node:events'
import {state} from './browser.mjs'

export async function capture(page,dir) {
  const session=await page.context().newCDPSession(page)
  const s=await state(page)
  const clip={x:Math.round(s.x),y:Math.round(s.y),width:Math.floor(s.w/2)*2,height:Math.floor(s.h/2)*2,scale:1}
  if(clip.width<800||clip.width*3!==clip.height*4) throw Error('Invalid game screen size')
  const fps=30, speed=5, interval=1000*speed/fps
  const log=createWriteStream(join(dir,'frames.csv'),{flags:'wx'})
  log.write('frame,realMs,duplicate\n')
  const video=spawn('ffmpeg',['-nostdin','-v','error','-f','image2pipe','-framerate',String(fps),'-vcodec','mjpeg',
    '-i','pipe:0','-an','-vf',['crop=',clip.width,':',clip.height,':',clip.x,':',clip.y].join(''),
    '-c:v','libx264','-crf','16','-preset','veryfast','-threads','3','-pix_fmt','yuv420p',
    '-g','90','-f','matroska',join(dir,'capture.mkv')],{stdio:['pipe','ignore','inherit']})
  let failed,active=true, count=0, repeated=0, maxGap=0, previous, previousMs=0
  video.on('error',e=>{failed=e})
  video.stdin.on('error',e=>{failed=e})
  const ended=once(video,'close')
  const start=performance.now()
  const clock=()=>Math.round(performance.now()-start)
  async function append(frame,t,duplicate=false) {
    if(failed)throw failed
    if(!video.stdin.write(frame))await once(video.stdin,'drain')
    log.write([count,t,Number(duplicate)].join(',')+'\n')
    count++
    if(duplicate)repeated++
  }
  const loop=(async()=>{
    while(active) {
      if(count>0)await wait(Math.max(0,count*interval-clock()))
      if(!active)break
      const t=clock()
      const {data}=await session.send('Page.captureScreenshot',{format:'jpeg',quality:93,
        optimizeForSpeed:true,fromSurface:true,captureBeyondViewport:false})
      const image=Buffer.from(data,'base64')
      maxGap=Math.max(maxGap,t-previousMs)
      while(previous && count<Math.round(t/interval))await append(previous,previousMs,true)
      await append(image,t)
      previousMs=t
      previous=image
    }
  })().catch(e=>{failed=e})
  async function finish(interrupted=false) {
    const stopTime=clock()
    active=false
    await loop
    // Do not fill in a stalled browser's missing tail. Incomplete recordings
    // are marked explicitly, and cannot be used for a goal result.
    const elapsedMs=interrupted ? previousMs : stopTime
    if(!failed && previous)while(count<Math.round(elapsedMs/interval))await append(previous,previousMs,true)
    video.stdin.end()
    log.end()
    const [code]=await ended
    await session.detach().catch(()=>{})
    if(failed&&!interrupted)throw failed
    if(code!==0||count===0)throw Error('Video encoding failed')
    const stats={fps,speed,frames:count,duration:count/fps,elapsedMs,repeated,maxGap,clip,interrupted}
    writeFileSync(join(dir,'capture.json'),JSON.stringify(stats,null,2)+'\n')
    return stats
  }
  return {clock,finish,lastFrame:()=>previousMs,health(){if(failed)throw failed; return {count,repeated,maxGap}}}
}
