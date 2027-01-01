'use strict';
const put=(id,text)=>$(id).textContent=['name','letter','stage','source','date','rxStatus','bandTitle'].includes(id)?text:named(text)
let music=null,musicGain=null,effects=null,rustle=null,clipNode=null,clipLevel=null,scoreSeq=0,masterOut=null
let previewing=false,lastPreview=0,unlocked=false
const scores=new Map()
const canHear=()=>sound&&active&&!mix.muted&&ctx&&ctx.state!=='closed'
function initMix(){
 const pairs=[['music','Letter music'],['effects','Boat and paper'],['guide','Sky guide tone'],['receiver','Receiver audio']]
 $('levels').replaceChildren()
 for(const [name,title] of pairs){
  const label=tag('label',title),slider=document.createElement('input'),count=tag('output',mix[name]+'%')
  slider.type='range';slider.min='0';slider.max='100';slider.value=mix[name];slider.id='level-'+name
  slider.setAttribute('aria-label',title)
  slider.oninput=()=>{mix[name]=+slider.value;count.textContent=slider.value+'%';adjust()}
  slider.onchange=()=>saveNow()
  label.append(slider,count);$('levels').append(label)
 }
 soundButton()
}
function soundButton(){
 put('sound',mix.muted?'Muted':'Audio')
 put('switchMute',mix.muted?'Unmute':!sound?'Enable sound':'Mute')
 $('switchMute').hidden=stage!=='sail'&&!unlocked&&!mix.muted
 put('muteAll',mix.muted?'Turn on audio':'Mute all')
 $('muteAll').setAttribute('aria-pressed',String(mix.muted))
 put('testAudio',previewing?'Stop music':'Preview letter music')
}
function audioFailed(){
 stopRiverSound(true)
 sound=false;unlocked=false
 pauseMusic();stopClip();soundButton()
 put('soundNote','Audio is unavailable. Retry from a button. All of Fig’s clues work silently.')
 put('sound','Audio · retry')
}
function adjust(){
 if(!ctx)return
 const now=ctx.currentTime
 const scale=(bus,value)=>{if(bus){bus.gain.cancelScheduledValues(now);bus.gain.setTargetAtTime(value,now,.025)}}
 scale(effects,mix.effects/100*.32)
 if(music&&!clipNode&&now<musicGain.fadeAt){scale(musicGain,mix.music/100*musicGain.trim);musicGain.gain.setTargetAtTime(0,musicGain.fadeAt,.52)}
 scale(clipLevel,mix.receiver/100*.66)
 scale(masterOut,canHear()?1:0)
 if(gain&&!canHear()){gain.gain.cancelScheduledValues(now);gain.gain.value=0}
}
function audioReady(force=false){
 if(force&&mix.muted){mix.muted=false;saveNow()}
 if(mix.muted||!active)return false
 try{
  if(!ctx||ctx.state==='closed'){
   ctx=new AudioContext()
   masterOut=ctx.createGain();masterOut.gain.value=0;masterOut.connect(ctx.destination)
   effects=ctx.createGain();effects.connect(masterOut)
   rustle=ctx.createBuffer(1,ctx.sampleRate*3,ctx.sampleRate)
   const pcm=rustle.getChannelData(0)
   for(let i=0;i<pcm.length;i++)pcm[i]=Math.random()*2-1
   osc=ctx.createOscillator();gain=ctx.createGain();gain.gain.value=0
   osc.type='sine';osc.connect(gain);gain.connect(masterOut);osc.start()
  }
  ctx.resume().catch(()=>{if(active&&!mix.muted)audioFailed()})
  sound=true;unlocked=true;adjust();put('soundNote','');soundButton();return true
 }catch{audioFailed();return false}
}
// Retuned versions of the original Night Mail paper, postmark and wood cues.
function cue(kind){
    if(!canHear()||!ctx||!effects||!mix.effects||clipNode)return
    const context=ctx,master=effects,noise=rustle
    const at = context.currentTime
    const gain = context.createGain()
    gain.connect(master)
    if (kind === 'knock' || kind === 'reply') {
      // A short noise impulse through a resonant wooden panel.
      const tap = context.createBufferSource(), body = context.createBiquadFilter()
      tap.buffer = noise
      body.type = 'bandpass'
      body.frequency.value = kind === 'knock' ? 425 : 640
      body.Q.value = 5
      tap.connect(body).connect(gain)
      gain.gain.setValueAtTime(.001, at)
      gain.gain.exponentialRampToValueAtTime(.96, at + .003)
      gain.gain.exponentialRampToValueAtTime(.001, at + .14)
      tap.start(at, kind === 'knock' ? 0 : 1)
      tap.stop(at + .17)
    } else if (kind === 'star' || kind === 'dock') {
      const ping = context.createOscillator()
      ping.frequency.value = kind === 'dock' ? 387 : 1120
      ping.frequency.exponentialRampToValueAtTime(kind === 'dock' ? 382 : 1530, at + .094)
      gain.gain.setValueAtTime(.0001, at)
      gain.gain.exponentialRampToValueAtTime(.046, at + .008)
      gain.gain.exponentialRampToValueAtTime(.0001, at + .85)
      ping.connect(gain)
      ping.start()
      ping.stop(at + .9)
    } else {
      const source = context.createBufferSource(), filter = context.createBiquadFilter()
      source.buffer = noise
      filter.frequency.value = kind === 'stamp' ? 280 : 2100
      source.connect(filter).connect(gain)
      gain.gain.setValueAtTime(.0001, at)
      gain.gain.exponentialRampToValueAtTime(kind === 'stamp' ? .68 : .061, at + .023)
      gain.gain.exponentialRampToValueAtTime(.0001, at + .25)
      source.start()
      source.stop(at + .3)
    }
  }
function pauseMusic(fade=.18){
 ++scoreSeq
 if(music&&musicGain){
  const prior=music,at=ctx.currentTime
  musicGain.gain.cancelScheduledValues(at)
  musicGain.gain.setTargetAtTime(0,at,Math.max(.005,fade/5))
  try{prior.stop(at+fade+.04)}catch{}
 }
 music=null;musicGain=null;previewing=false;soundButton()
}
async function score(rare=false,test=false){
 if(!canHear()||!mix.music||clipNode)return
 pauseMusic()
 const hold=scoreSeq,key=rare?'score':'turn'
 previewing=test;soundButton()
 try{
  if(!scores.has(key))scores.set(key,fetch(rare?'../crossing.mp3':'../ferry/knocks.mp3',{mode:'same-origin',credentials:'same-origin'}).then(r=>{if(!r.ok)throw Error();return r.arrayBuffer()}).then(a=>ctx.decodeAudioData(a)))
  const decoded=await scores.get(key)
  if(hold!==scoreSeq||!canHear()||clipNode||(!test&&stage!=='letter'))return
  const src=ctx.createBufferSource(),level=ctx.createGain(),at=ctx.currentTime+.12
  const start=rare?2.2:0,span=Math.min(decoded.duration-start,test?12:rare?45:30)
  music=src;musicGain=level;level.trim=rare ? .465 : .68;level.fadeAt=at+span-3;src.buffer=decoded;src.connect(level);level.connect(masterOut)
  level.gain.value=0
  level.gain.setTargetAtTime(mix.music/100*level.trim,at,.28)
  level.gain.setTargetAtTime(0,at+span-3,.52)
  src.onended=()=>{if(music===src){music=null;musicGain=null;previewing=false;soundButton()}}
  src.start(at,start,span)
 }catch{scores.delete(key);if(hold===scoreSeq){pauseMusic();put('soundNote','The letter music couldn’t load. The sky and your progress still work.')}}
}
function tone(m,loud){
 if(!ctx||!gain)return
 const now=ctx.currentTime
 gain.gain.cancelScheduledValues(now)
 osc.frequency.cancelScheduledValues(now)
 osc.frequency.setTargetAtTime(m.hz,now,.022)
 const value=loud&&canHear()&&!clipNode&&!music&&stage==='tune'?.071*mix.guide/100:0
 gain.gain.setTargetAtTime(value,now,.018)
 if(value)gain.gain.setTargetAtTime(0,now+.15,.035)
}
function hushTone(){
 if(!ctx||!gain)return
 gain.gain.cancelScheduledValues(ctx.currentTime)
 gain.gain.setTargetAtTime(0,ctx.currentTime,.009)
}
let clipCallback=null,clipSerial=0
function stopClip(){
 ++clipSerial
 if(clipNode){
  const prev=clipNode
  prev.onended=null
  clipLevel.gain.cancelScheduledValues(ctx.currentTime)
  clipLevel.gain.setTargetAtTime(0,ctx.currentTime,.006)
  try{prev.stop(ctx.currentTime+.035)}catch{}
  clipNode=null;clipLevel=null
 }
 const done=clipCallback;clipCallback=null
 if(done)done()
}
async function playClip(data,callback){
 if(clipNode){stopClip();return false}
 if(mix.muted||!mix.receiver){put($('receiver').open?'rxStatus':'prompt','Unmute or raise Receiver audio in Audio to hear this recording.');return false}
 if(!audioReady())return false
 pauseMusic(.05);hushTone()
 const serial=++clipSerial
 try{
  const buffer=await ctx.decodeAudioData(data.slice(0))
  if(!canHear()||serial!==clipSerial)return false
  stopRiverSound(true)
  const src=ctx.createBufferSource(),level=ctx.createGain(),at=ctx.currentTime
  src.buffer=buffer;src.connect(level);level.connect(masterOut)
  level.gain.value=0;level.gain.setTargetAtTime(.66*mix.receiver/100,at,.05)
  level.gain.setTargetAtTime(0,at+Math.max(0,buffer.duration-.1),.017)
  clipCallback=callback;clipLevel=level;clipNode=src;src.onended=()=>{if(clipNode===src)stopClip()}
  src.start();return true
 }catch{stopClip();put('rxStatus','The recording couldn’t be played.');return false}
}
function quiet(){
 stopRiverSound()
 stopClip()
 playing=false;grace=0;hushTone();put('play',playhead>0&&playhead<1?'Resume':'Replay')
}
function setMute(next){
 mix.muted=next
 if(next){stopRiverSound(true);sound=false;pauseMusic(.045);stopClip();hushTone()}
 else audioReady()
 adjust();soundButton()
 if(stage==='cover'&&night)boatCover()
 saveNow()
}
$('muteAll').onclick=()=>setMute(!mix.muted)
$('switchMute').onclick=()=>setMute(sound&&!mix.muted)
$('sound').onclick=()=>{quiet();pauseMusic();$('soundPanel').showModal()}
$('testAudio').onclick=()=>{if(previewing)pauseMusic();else if(audioReady(true))score(!!night?.lore,true)}
$('soundPanel').onclose=()=>{if(previewing)pauseMusic();saveNow()}
function resumeMixer(){
 if(active&&sound&&!mix.muted&&ctx&&ctx.state!=='running')audioReady()
}
document.addEventListener('pointerdown',resumeMixer,true)
document.addEventListener('keydown',resumeMixer,true)
document.addEventListener('click',resumeMixer,true)
function suspendSound(){
 active=!document.hidden
 if(!active){const moving=playing;quiet();pauseMusic(.03);adjust();if(ctx?.state==='running')ctx.suspend().catch(()=>{});if(moving||stage==='sail')saveNow()}
 else{adjust();refresh()}
}
document.addEventListener('visibilitychange',suspendSound)
addEventListener('pagehide',()=>{if(stage==='sail')saveNow();active=false;quiet();pauseMusic(.02);adjust()})
addEventListener('pageshow',()=>{active=!document.hidden;if(active)refresh()})
