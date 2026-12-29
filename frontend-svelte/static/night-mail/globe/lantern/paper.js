import { line, oval, paper, rect, shape, star, TAU } from '../../ink.js'
import { courier } from '../../album/press.js'
import { pagePDF } from '../../home/fold.js'

// Match the original pocket press. This single page is 11 by 8.5 in
// at 288 dpi. The lower guide and the whole strip scale together.
const W=3168,H=2448,margin=180
export const edge=448, rise=778, tab=120
const y=408
const blue='#102941',ruby='#9b3625',aqua='#0e5c63'
const title='Georgia,"Times New Roman",serif',font='Arial,sans-serif'

function words(c,text,x,y,size,tone=blue,face=font,bold=true,align='left'){
  c.fillStyle=tone
  c.textAlign=align
  c.textBaseline='middle'
  c.font=(bold?'bold ':'')+size+'px '+face
  c.fillText(text,x,y)
}

export function hexagon(x,y){
  // Distance between successive vertices equals one panel width.
  const corners=[]
  for(let i=0;i<6;i++){
    const a=TAU*i/6
    corners.push(x+edge*Math.cos(a),y+edge*Math.sin(a))
  }
  return corners
}

function guide(c,insert){
  const x=2476,cy=1838
  const hex=hexagon(x,cy)
  shape(c,'#fffbef',hex)
  line(c,aqua,6,[...hex,hex[0],hex[1]])
  c.save()
  c.translate(x,cy)
  c.scale(.94,.94)
  const frame=hexagon(0,0)
  line(c,ruby,2,[...frame,frame[0],frame[1]])
  c.restore()
  if(insert){
    c.drawImage(insert,x-.91*edge,cy-.91*edge*.868,1.82*edge,1.82*edge*.868)
    return
  }
  c.save()
  c.translate(x-229,cy-187)
  c.scale(2.29,2.29)
  courier(c)
  c.restore()
  for(let i=0;i<12;i+=2)oval(c,ruby,hex[i],hex[i+1],8)
  words(c,'F O L D   G U I D E',x,cy-263,40,aqua,font,true,'center')
  words(c,'Six even sides',x,cy+239,58,blue,title,true,'center')
}

function band(c,faces){
  if(faces.length!==6)throw new Error('Incomplete lantern')
  const end=margin+6*edge
  rect(c,'#f5ddaa',end,y,tab,rise)
  c.save()
  c.translate(end+tab/2,y+rise/2)
  c.rotate(-Math.PI/2)
  words(c,'T U C K   I N S I D E',0,0,39,blue,font,true,'center')
  c.restore()
  faces.forEach((face,i)=>c.drawImage(face,margin+i*edge,y,edge,rise))
  for(let i=1;i<=6;i++){
    const x=margin+edge*i
    // Small marks survive trimming the outside rectangle.
    for(const [vy,dir] of [[y,1],[y+rise,-1]]){
      shape(c,'#fff4d3',[x-19,vy,x,vy+dir*29,x+19,vy])
      shape(c,ruby,[x-13,vy+dir*2,x,vy+dir*21,x+13,vy+dir*2])
    }
  }
  c.strokeStyle=blue
  c.lineWidth=3
  c.strokeRect(margin,y,end+tab-margin,rise)
}

export function sheet(faces,example,part,total,insert=null){
  const c=paper(W,H)
  rect(c,'#fffefa',0,0,W,H)
  words(c,'N I G H T   M A I L    /    T H E   P A P E R   P R E S S',margin,170,35,ruby)
  words(c,'The travel lantern',margin,297,118,blue,title)
  const right=W-margin
  words(c,(example?'SAMPLE':'MY TRIP')+'      /      LANTERN '+part+' OF '+total,
    right,199,42,aqua,font,true,'right')
  words(c,'Cut around the strip. Keep the tab.',right,300,54,blue,title,true,'right')
  band(c,faces)
  const label='One long strip, six little windows'
  words(c,label,margin,1351,76,blue,title)
  line(c,ruby,3,[margin,1420,1818,1420])
  star(c,1843,1420,15,ruby)
  const steps=[
    ['Cut out the whole strip along its outside edge.','Keep the pictures together.'],
    ['Bend the paper back at all six pairs of red triangles.','The pictures face out.'],
    ['Wrap the strip into a ring. Slip the tab behind the','first picture and tape the seam on the inside.'],
    ['Stand the ring on the hexagon. Adjust the bends','until all six edges line up with the guide.']
  ]
  steps.forEach(([a,b],i)=>{
    const cy=1520+183*i
    oval(c,aqua,231,cy+11,48)
    words(c,String(i+1),231,cy+12,62,'#ffffed',title,true,'center')
    words(c,a,325,cy,56,blue,font,false)
    words(c,b,325,cy+68,56,blue,font,false)
  })
  words(c,'Paper model only. Leave it empty and keep it away from heat.',margin,2276,47,ruby)
  guide(c,insert)
  return c.canvas
}

export async function modelPDF(faces,example,part,total,insert=null){
  const page=sheet(faces,example,part,total,insert)
  try{
    const image=await new Promise((resolve,reject)=>{
      page.toBlob(image=>image?resolve(image):reject(new Error('No print')),'image/jpeg',.96)
    })
    return pagePDF(image)
  }finally{
    page.width=page.height=1
  }
}
