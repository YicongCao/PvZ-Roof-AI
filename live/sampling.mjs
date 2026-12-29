// The WASM guest can become unresponsive while crossing a flag-wave boundary.
// Keep the public counter and the film running, but defer serialization here.
// The window starts only after the visible announcement and coffee action.
export function sampling(m, s, ms) {
  const changed=m.round!==s.round||m.wave!==s.wave
  if(changed) {
    m.round=s.round
    m.wave=s.wave
    m.warn=null
    m.until=0
    if(s.wave===10||s.wave===20)m.until=ms+1540
  }
  if((s.wave===9||s.wave===19)&&s.warning) {
    m.warn??=s.t
    if(s.t-m.warn>=560&&!m.until)m.until=ms+4800
  }
  return m.until>ms
}
