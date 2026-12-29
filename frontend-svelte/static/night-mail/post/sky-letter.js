import { amber, fir, halo, honey, ink, lamp, line, oval, paper, random, rect, shape, star, wash } from '../ink.js'
import { grain } from '../sky.js'
import { calendar } from './directory.js'
import { skyAt, wheel } from './overleaf.js'
import { text, trim } from './press.js'
import { seal } from './year-print.js'

const blue='#17344b', red='#9d3c2a', serif=' Georgia,serif'

// The harbor is the sender’s letterhead. The chart uses the recipient’s
// own place and date, exactly as on the reverse of the original postcard.
function shore(c) {
  const r=random(23486)
  rect(c,wash(c,753,880,'#efb275','#355670','#1d314b','#0f1e34'),40,753,648,139)
  for(let i=0;i<350;i++){
    const x=r(40,690), y=r(755,890)
    line(c,i%3?'#a9ced640':'#0416237f',r(.6,2.3),[x,y,x+r(3,33),y])
  }
  shape(c,'#26314a',[40,710,104,708,148,724,230,743,383,760,40,760])
  shape(c,'#223049',[380,762,535,746,593,720,646,681,695,678,695,762])
  for(let i=0;i<155;i++){
    const x=r(35,703)
    fir(c,r,x,773,Math.pow(Math.abs(x-360)/350,3)*r(40,192)+r(10,24),ink,null)
  }
  // Gannet Light and its reflection.
  for(let i=0;i<42;i++){
    const y=r(768,889), x=r(192,208), w=(898-y)*r(.01,.29)
    line(c,i%3?'#ffaf5ba6':'#ffe2a8',r(.7,2.9),[x-w,y,x+w,y])
  }
  c.save()
  c.translate(200,719)
  shape(c,'#e9c395',[-18,43,-9,-73,9,-73,18,43])
  shape(c,'#684457',[-18,43,-9,-73,-2,-73,4,43])
  for(const y of [-48,-17,14])rect(c,ink,1,y,4,9)
  shape(c,'#762e32',[-16,-94,0,-110,16,-94])
  rect(c,ink,-16,-74,32,6)
  rect(c,honey,-10,-94,20,20)
  for(const x of [-11,-4,4,11])line(c,ink,1.8,[x,-94,x,-73])
  line(c,ink,2,[0,-122,0,-106])
  shape(c,'#ffcf7329',[0,-90,388,-48,388,8,0,-78])
  lamp(c,0,-84,6)
  for(const x of [-118,-52,48,88,292]){
    const y=r(15,32)
    rect(c,ink,x-17,y,34,34)
    shape(c,'#793e3f',[x-23,y,x-4,y-21,x+20,y])
    for(const a of [-9,4]){rect(c,honey,x+a,y+5,5,8);lamp(c,x+a+2,y+8,2)}
  }
  c.restore()
  shape(c,ink,[32,771,116,753,269,755,348,777,434,758,635,747,699,751,699,787,423,771,327,781,143,764,32,781])
  rect(c,wash(c,786,893,'#0b152900','#0b1529a8','#0b1529ec'),42,786,645,107)
  for(const x of [46,69,651,679])fir(c,r,x,900,r(134,218),ink,'#9e7771')
}

export function skyLetter(stop,sample=false){
  const {place,date,note}=stop
  const sky=skyAt(place,date)
  const c=paper(1410,940,1.45)
  trim(c,1410,940)
  c.save()
  c.beginPath()
  c.rect(42,43,645,850)
  c.clip()
  rect(c,wash(c,43,758,ink,'#0c2040','#143652','#36607a','#e69c6a'),42,43,645,850)
  c.translate(19,-12)
  wheel(c,sky.stars)
  c.translate(-19,12)
  shore(c)
  c.restore()
  const reference=place.region?'  ·  '+place.reference:''
  text(c,'bold 21px Arial',honey,'9 PM   /   LOCAL MEAN SOLAR TIME'+reference,364,850,520,'center')
  c.save()
  c.translate(1255,164)
  c.scale(.59,.59)
  seal(c)
  c.restore()

  text(c,'bold 22px Arial',red,sample?'NIGHT MAIL    /    SAMPLE':'N I G H T    M A I L',750,105,410)
  text(c,'bold 50px'+serif,blue,place.label,748,176,410)
  text(c,'italic 29px'+serif,blue,calendar(date),750,230,400)
  line(c,'#ae744979',2,[750,281,1337,281])
  text(c,'italic bold 36px'+serif,blue,'Dear Captain,',750,340,575)
  const lines=['']
  const font='italic 34px'+serif
  c.font=font
  for(const word of note.replace(/ ([^ ]+)$/, '\u00a0$1').split(' ')){
    const next=(lines.at(-1)+' '+word).trim()
    if(c.measureText(next).width>582)lines.push(word)
    else lines[lines.length-1]=next
  }
  const step=Math.min(45,244/lines.length)
  for(const [i,row] of lines.entries())text(c,font,blue,row,750,403+i*step,584)
  text(c,'italic bold 48px'+serif,red,'— Fig',1328,435+lines.length*step,375,'right')
  line(c,'#ae744979',2,[750,740,1337,740])
  text(c,'bold 20px Arial',red,'NEAREST THE ZENITH',750,789,244)
  text(c,'bold 29px'+serif,blue,sky.starLine,1337,789,325,'right')
  text(c,'italic 25px'+serif,blue,sky.day+'   ·   '+sky.moon+' at solar noon',750,853,580)
  for(const x of [718,1373])star(c,x,742,9,red)
  oval(c,red,1045,740,4)
  rect(c,c.createPattern(grain(),'repeat'),0,0,1410,940)
  return c.canvas
}
