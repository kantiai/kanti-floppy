const $=id=>document.getElementById(id)
const bytes=Number('00000000BYTES'.slice(0,8))
const fmt=n=>n.toLocaleString('en-US')
let synth,ctx,playing,epoch=0,clockStart=0
const pcmCache=new Map()

function loadVoice(payload){
  // WebKit restricts blob workers on file://. Run the same v1.0.1 WASM locally in that case.
  if(location.protocol==='file:'){
    synth=create(()=>{
      const port={terminate(){}}
      const loaded=new Promise((resolve,reject)=>run(resolve,data=>port.onmessage({data}),payload).catch(reject))
      port.postMessage=msg=>loaded.then(fn=>fn(msg)).catch(err=>port.onerror(err))
      return port
    })
    return
  }
  const script='const payload='+JSON.stringify(payload)+';'+run.toString()+WORKER_TAIL
  const url=URL.createObjectURL(new Blob([script],{type:'text/javascript'}))
  synth=create(()=>new Worker(url))
}

function stop(){
  epoch++
  if(playing){
    playing.onended=null
    try{playing.stop()}catch(_){}
    try{playing.disconnect()}catch(_){}
    playing=null
  }
}

async function unlock(){
  if(!ctx || ctx.state==='closed'){
    if(navigator.audioSession)try{navigator.audioSession.type='playback'}catch(_){}
    ctx=new (window.AudioContext||window.webkitAudioContext)()
  }
  if(ctx.state==='running')return
  let timer
  try{
    await Promise.race([
      ctx.resume(),
      new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Tap again to enable sound.')),3500)})
    ])
  }finally{clearTimeout(timer)}
}

async function sayCached(key,text){
  if(pcmCache.has(key))return pcmCache.get(key)
  const pcm=await synth.say(text)
  if(pcmCache.size>18){
    const first=pcmCache.keys().next().value
    pcmCache.delete(first)
  }
  pcmCache.set(key,pcm)
  return pcm
}

function sound(pcm,tick,done){
  if(playing){
    playing.onended=null
    try{playing.stop()}catch(_){}
    try{playing.disconnect()}catch(_){}
    playing=null
  }
  const buf=ctx.createBuffer(1,pcm.length,sampleRate)
  const ch=buf.getChannelData(0)
  for(let i=0;i<pcm.length;i++)ch[i]=pcm[i]/32768
  const node=playing=ctx.createBufferSource()
  node.buffer=buf
  node.connect(ctx.destination)
  node.onended=()=>{
    node.disconnect()
    if(playing===node){playing=null;tick(pcm.length);done()}
  }
  clockStart=ctx.currentTime
  node.start()
  function frame(){
    if(playing!==node)return
    tick(Math.max(0,Math.min(pcm.length,Math.floor((ctx.currentTime-clockStart)*sampleRate))))
    requestAnimationFrame(frame)
  }
  frame()
}

function downloadBlob(data,type,name){
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob([data],{type}))
  a.download=name
  document.body.append(a);a.click();a.remove()
  setTimeout(()=>URL.revokeObjectURL(a.href),60000)
}

async function shareLink(url,text,button){
  const orig=button.textContent
  try{
    if(navigator.share){
      await navigator.share({title:document.title,text,url})
      return
    }
    if(navigator.clipboard && navigator.clipboard.writeText){
      await navigator.clipboard.writeText(url)
      button.textContent='Link copied'
      setTimeout(()=>{button.textContent=orig},1800)
      return
    }
  }catch(e){
    if(e && e.name==='AbortError')return
  }
  try{
    const ta=document.createElement('textarea')
    ta.value=url;ta.style.position='fixed';ta.style.opacity='0'
    document.body.append(ta);ta.select();document.execCommand('copy');ta.remove()
    button.textContent='Link copied'
    setTimeout(()=>{button.textContent=orig},1800)
  }catch(_){
    window.prompt('Copy this passage link',url)
  }
}
