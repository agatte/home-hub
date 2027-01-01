'use strict';
// Game sounds only. Everything, including tuning noise, goes through the effects slider.
// Render short, reusable waveforms once. Only their level and speed change each frame.
const riverBuffers=new Map(),riverVoices=new Map(),riverTails=new Set()
function riverBuffer(kind){
 if(riverBuffers.has(kind))return riverBuffers.get(kind)
 const duration={water:6.2,motor:1.7,purr:3.2,hiss:2.1,bell:.78,train:.43,lock:1.14,click:.105,paper:.42}[kind]
 const rate=16000,buffer=ctx.createBuffer(1,Math.round(rate*duration),rate),pcm=buffer.getChannelData(0)
 const rng=random(9513+pcm.length),sin=Math.sin,tau=Math.PI*2
 const edge=(kind==='click'||kind==='bell') ? .001 : .016
 let dark=0,body=0,air=0,phase=0,dc=0
 for(let i=0;i<pcm.length;i++){
  const t=i/rate,n=rng(-1,1)
  // Three colours of noise, from a low wooden resonance to fine spray.
  dark+=(n-dark)*.065
  body+=(n-body)*.22
  air+=(n-air)*.66
  let x=0
  if(kind==='water'){
   const swell=.53+.21*sin(3.31*t)+.16*sin(5.4*t)+.1*sin(7.83*t)
   const crest=Math.max(0,sin(6*t+sin(1.7*t))),lap=crest*crest*crest*crest
   x=dark*(.13+.16*swell)+(body-dark)*(.08*swell+.18*lap)+(air-body)*.031*lap
   // The hull strains for a moment as a crest passes.
   if(t>2&&t<2.51)x+=.02*sin(760*t+1.9*sin(27*t))*sin(6.16*(t-2))**2
  }else if(kind==='motor'){
   phase+=(37+.9*sin(14*t)+.6*n)/rate
   const stroke=phase%1
   x=(.09*sin(tau*stroke*3)+.15*body)*Math.exp(-4*stroke)+.027*sin(tau*phase*2)
  }else if(kind==='purr'){
   const breath=sin(tau*t/duration)
   phase+=(24+1.8*breath+1.5*body)/rate
   const pulse=(phase%1)*tau
   x=(.075*sin(4*pulse)+.025*sin(7*pulse)+.26*body)*Math.exp(-.46*pulse)*(.31+.69*Math.abs(breath))
  }else if(kind==='hiss'){
   x=(air-dark)*.109
  }else if(kind==='bell'){
   // The rim, skirt and clapper decay at different rates.
   x=.104*sin(3440*t)*Math.exp(-6*t)+.059*sin(5330*t)*Math.exp(-10*t)
     +.037*sin(9060*t)*Math.exp(-16*t)+.14*air*Math.exp(-94*t)
  }else if(kind==='train'){
   const d=t-.028*t*t-.00059*Math.exp(-65*t)+.00005*sin(18*t)
   x=(.057*sin(1654*d)+.045*sin(2088*d)+.034*sin(2470*d)+.077*body)*sin(t*Math.PI/duration)**.66
  }else if(kind==='lock'){
   const latch=Math.max(0,t-.81)
   x=t<.81?(body*.21+.042*sin(530*t+154*t*t+.66*sin(124*t)))*sin(t*Math.PI/.81)
     :(.43*dark+.119*sin(848*latch)+.043*sin(1348*latch))*Math.exp(-16*latch)
  }else if(kind==='click'){
   x=(.32*air+.092*sin(7130*t))*(Math.exp(-114*t)+.58*Math.exp(-145*Math.abs(t-.043)))
  }else if(kind==='paper'){
   const fold=Math.exp(-31*Math.abs(t-.07))+.87*Math.exp(-19*Math.abs(t-.24))
   x=(air-body)*.21*fold+.105*body*fold
  }
  dc+=(x-dc)*.006
  pcm[i]=(x-dc)*Math.min(1,t/edge,(pcm.length-1-i)/(rate*edge))
 }
 riverBuffers.set(kind,buffer)
 return buffer
}

// A voice owns all its echoes, including those scheduled but still silent.
function riverVoice(name){
 riverVoices.get(name)?.stop()
 const out=ctx.createGain(),sources=new Set()
 out.connect(effects)
 const voice={
  play(kind,at,{level=0,loop=false,pan=0,offset=0,endPan=pan,span=Infinity}){
   const src=ctx.createBufferSource(),volume=ctx.createGain()
   src.buffer=riverBuffer(kind)
   src.loop=loop
   volume.gain.value=level
   // Leave a short silence between close blasts so the count stays audible.
   const end=at+Math.min(src.buffer.duration,span)
   if(span<src.buffer.duration){
    volume.gain.setValueAtTime(level,end-.065)
    volume.gain.linearRampToValueAtTime(0,end)
   }
   src.connect(volume)
   if((pan||endPan)&&ctx.createStereoPanner){
    const stereo=ctx.createStereoPanner()
    stereo.pan.setValueAtTime(pan,at)
    if(endPan!==pan)stereo.pan.linearRampToValueAtTime(endPan,end)
    volume.connect(stereo).connect(out)
   }else volume.connect(out)
   src.onended=()=>{
    sources.delete(src)
    if(!sources.size){
     out.disconnect()
     riverTails.delete(out)
     if(riverVoices.get(name)===voice)riverVoices.delete(name)
    }
   }
   sources.add(src)
   src.start(at,offset*src.buffer.duration)
   return {level:volume.gain,rate:src.playbackRate}
  },
  stop(immediate=false){
   const at=out.context.currentTime,until=immediate?at:at+.03
   if(immediate)out.disconnect()
   else{
    out.gain.setValueAtTime(1,at)
    out.gain.linearRampToValueAtTime(0,until)
    riverTails.add(out)
   }
   for(const src of sources)src.stop(until)
   riverVoices.delete(name)
  },
  context:ctx
 }
 riverVoices.set(name,voice)
 return voice
}
function stopRiverSound(immediate=false){
 for(const voice of riverVoices.values())voice.stop(immediate)
 // A clip may start while the last scene is still fading.
 if(immediate){
  for(const out of riverTails)out.disconnect()
  riverTails.clear()
 }
}
function riverAudible(){
 if(canHear()&&effects&&mix.effects&&!clipNode&&!music&&ctx.state==='running')return true
 stopRiverSound(!!clipNode)
 return false
}

function riverSound(speed,distance,rest,seed){
 if(!riverAudible())return
 const now=ctx.currentTime
 let bed=riverVoices.get('boat')
 if(!bed||bed.context!==ctx||bed.seed!==seed){
  const rng=random(seed)
  bed=riverVoice('boat')
  bed.seed=seed
  bed.water=bed.play('water',now,{loop:true,pan:-.24,offset:rng()})
  bed.motor=bed.play('motor',now,{loop:true,pan:.13,offset:rng()})
  bed.purr=bed.play('purr',now,{loop:true,pan:.28})
  bed.hiss=bed.play('hiss',now,{loop:true})
 }
 const throttle=clamp(speed),error=clamp(distance??0)
 if(bed.throttle!==throttle){
  bed.water.level.setTargetAtTime(.37+.44*throttle,now,.23)
  bed.water.rate.setTargetAtTime(.9+.32*throttle,now,.27)
  bed.motor.rate.setTargetAtTime(.73+1.02*throttle,now,.105)
  bed.motor.level.setTargetAtTime(.78*Math.sqrt(throttle),now,.095)
  bed.throttle=throttle
 }
 if(bed.rest!==rest){
  bed.purr.level.setTargetAtTime(rest ? .9 : 0,now,.16)
  bed.rest=rest
 }
 if(bed.error!==error){
  bed.hiss.level.setTargetAtTime(.57*Math.sqrt(error),now,.035)
  bed.error=error
 }
}

function riverCue(kind,repeats=1,delay=.48){
 const crossing=kind==='crossing'
 if(crossing)kind='train'
 if(!riverAudible()||!['bell','train','lock','click','paper','purr'].includes(kind))return
 const bell=kind==='bell',train=kind==='train'
 const count=bell||train?clamp(Math.round(repeats)+(bell?1:0),1,8):1
 // Replay replaces an unfinished clue so the number heard still matches the answer.
 const voice=riverVoice(bell||train?'clue':kind)
 const start=ctx.currentTime+.01,step=1.24/count,gap=clamp(delay,.22,2)
 for(let i=0;i<count;i++){
  const level=bell&&i ? .71*.9**(i-1) : train&&i&&!crossing?.62:1
  const echoPan=bell&&i ? (i%2 ? .46 : -.46) : 0
  const pan=train ? -.62+step*i : echoPan
  const span=gap<.46&&i<count-1 ? gap-.03 : Infinity
  const note=voice.play(kind,start+i*gap,{level,pan,endPan:train?pan+step:pan,span})
  if(crossing&&i)note.rate.setValueAtTime(.74,start+i*gap)
 }
}
