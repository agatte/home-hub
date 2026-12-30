// A tuner delivers a bounded 24 kHz mono WAV. Locate a candidate leader before running
// the existing decoder (full VIS, line timing and sync checks). A bright noise burst
// alone can never be retained as a received picture.
export function frameSearch(buffer,codec){
 const invalid=()=>{throw Error('No complete Robot 36 picture was found. No picture was kept.')}
 const v=new DataView(buffer)
 if(buffer.byteLength<44||v.getUint32(0)!==0x52494646||v.getUint32(8)!==0x57415645)invalid()
 const rate=v.getUint32(24,true)
 if(rate===48000||rate===44100)return {pixels:codec.receive36(buffer),offset:0}
 if(rate!==24000||v.getUint16(20,true)!==1||v.getUint16(22,true)!==1||v.getUint16(34,true)!==16||v.getUint32(36)!==0x64617461||v.getUint32(40,true)!==buffer.byteLength-44||buffer.byteLength>240*48000+44)invalid()
 const x=new Int16Array(buffer,44),step=480
 if(x.length<36.85*rate)invalid()
 // Twenty-ms energy at the leader's actual frequency relative to each whole window.
 const cf=2*Math.cos(2*Math.PI*1900/rate),energy=[]
 for(let i=0;i+step<=x.length;i+=step){
  let a=0,b=0,c=0
  for(let t=i;t<i+step;t++){
   const value=x[t],y=value+cf*a-b
   b=a;a=y;c+=value*value
  }
  energy.push(c>0?(a*a+b*b-cf*a*b)/(c*step):0)
 }
 const candidates=[]
 for(let i=0;i*step<=x.length-rate*36.85;i++){
  let score=0
  for(let j=i;j<i+30;j++)score+=energy[j]
  if(score>2)candidates.push({score,i:i*step})
 }
 const tried=[]
 for(const {i} of candidates.sort((a,b)=>b.score-a.score)){
  if(tried.some(n=>Math.abs(n-i)<rate*3))continue
  if(tried.length>=6)break
  tried.push(i)
  const lo=Math.max(i-rate,0),hi=Math.min(x.length,i+rate*39),count=(hi-lo)*2
  const copy=new ArrayBuffer(44+2*count),h=new DataView(copy)
  new Uint8Array(copy,0,44).set(new Uint8Array(buffer,0,44))
  h.setUint32(4,copy.byteLength-8,true);h.setUint32(24,48000,true);h.setUint32(28,96000,true);h.setUint32(40,copy.byteLength-44,true)
  const samples=new Int16Array(copy,44)
  for(let k=lo,u=0;k<hi;k++){
   const cur=x[k],next=x[k+1]??cur
   samples[u++]=cur
   samples[u++]=Math.max(-32768,Math.min(32767,Math.round((9*(cur+next)-(x[k-1]??cur)-(x[k+2]??next))/16)))
  }
  try{return {pixels:codec.receive36(copy),offset:Math.round(i/rate)}}catch{}
 }
 invalid()
}
