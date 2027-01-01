'use strict';
function readPicture(data){
 if(typeof Worker==='undefined')return import('./frame-search.js').then(m=>m.frameSearch(data,radioKit))
 return new Promise((resolve,reject)=>{
  const worker=new Worker('./decoder.js',{type:'module'}),timer=setTimeout(fail,45000)
  function close(){clearTimeout(timer);worker.terminate()}
  function fail(){close();reject(Error('No complete Robot 36 frame. No picture was kept.'))}
  worker.onmessage=e=>{if(e.data){close();resolve(e.data)}else fail()}
  worker.onerror=fail;worker.postMessage(data,[data])
 })
}
function imageRows(canvas,pixels,percent){
 const g=canvas.getContext('2d'),im=g.createImageData(320,240)
 im.data.set(pixels)
 g.fillStyle='#0b1828';g.fillRect(0,0,320,240)
 const rows=Math.max(1,Math.round(240*clamp(percent)))
 g.putImageData(im,0,0,0,0,320,rows)
 if(rows<240){g.fillStyle='#ffcc76';g.fillRect(0,rows,320,1)}
}
function drawBins(canvas,values,u=1,mode='air',choose=false){
 const g=canvas.getContext('2d'),w=canvas.width,h=canvas.height
 g.clearRect(0,0,w,h)
 if(!values?.length)return
 const max=Math.max(1,...values),selected=Math.min(values.length-1,Math.floor(values.length*clamp(u)))
 const s=w/values.length
 for(let i=0;i<5;i++){
  const y=Math.round(h*(.06+i*.22));line(g,'#b0ced428',1,[0,y,w,y])
 }
 const counts=mode==='air'||mode==='sea'||mode==='fm'
 for(let i=0;i<values.length;i++){
  const ratio=values[i]/(counts?max:100),v=ratio*h*.82
  const accent=i===selected&&choose
  g.fillStyle=accent?'#fff0bb':choose&&i>selected?'#42707b':counts?'#81d6c5':'#e8b16e'
  if(counts){
   const center=i*s+s/2
   if(values[i]){
    g.fillRect(center-Math.max(.65,s*.28),h*.93-v,Math.max(1,s*.56),v)
    if(s>12)oval(g,accent?'#ffe38d':'#bcfff0',center,h*.93-v,3.3)
   }else g.fillRect(i*s+1,h*.93,s*.77,1.2)
  }else{
   g.fillRect(i*s+1,(h-v)/2,Math.max(1,s*.75),Math.max(v,1))
  }
 }
 if(choose){
  const x=(selected+.5)*s
  line(g,'#ffcb77',2.6,[x,h,x,0])
  g.beginPath();g.moveTo(x-8,0);g.lineTo(x+8,0);g.lineTo(x,10);g.closePath();g.fillStyle='#ffcb77';g.fill()
 }
}
