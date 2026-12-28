import { TAU, halo, line, oval, path, random, rect, shape, star, wash } from '../ink.js'

const ink='#0b2034', flame='#ffb54f', cream='#fff1b5', brass='#d38442'
const green='#18635e', red='#bc3828', wine='#712739'
const palette={
  dawn:['#b57246','#f3c579','#805046','#415165','#80b7a0','#fff2b6'],
  dusk:['#924c48','#f19a60','#592e45','#322740','#489689','#ffce82'],
  night:['#344565','#7c7d9b','#243253','#16243e','#267267','#ffb54f']
}

function tools(c,phase){
  const [stone,edge,mortar,shade,enamel,lamp]=palette[phase] || palette.night
  const pen=(color,w,...pts)=>line(c,color,w,pts)
  const draw=(d,col,stroke=ink,w=1.8)=>path(c,d,col,stroke,w)
  const stripe=(d,col,w=1)=>path(c,d,null,col,w)
  const box=(color,x,y,w,h)=>rect(c,color,x,y,w,h)
  const dot=(x,y,r,color)=>oval(c,color,x,y,r)
  const tone=(top,bottom,...colors)=>wash(c,top,bottom,...colors)
  const gold=(y,h)=>tone(y,y+h,cream,flame,brass,wine,flame)
  return {stone,edge,mortar,shade,enamel,lamp,pen,draw,stripe,box,dot,tone,gold}
}

// The first and last half-bays run into the headlands.
/** @param {CanvasRenderingContext2D} c @param {'dawn'|'dusk'|'night'} phase */
export function viaduct(c,phase){
  c.save()
  c.beginPath();c.rect(0,0,1200,114);c.clip()
  const {stone,edge,mortar,shade,pen,stripe,box,dot,tone,draw}=tools(c,phase)
  const r=random(634)
  const ember=phase==='night'?'#ffbd6733':'#ffbf673f'
  for(let bay=0;bay<=8;bay++){
    c.save();c.translate(bay*150,0)
    path(c,'M-76 11H76V114H57V91A57 56 0 0 0 -57 91V114H-76Z',ink)
    path(c,'M-76 14H76V114H61V88A61 57 0 0 0 -61 88V114H-76Z',shade)
    const face='M-76 12H76V114H63V85A63 58 0 0 0 -63 85V114H-76Z'
    path(c,face,tone(17,116,mortar,stone,mortar,shade))
    c.save();c.clip(new Path2D(face))
    for(let j=0;j<10;j++){
      const y=22+j*9
      pen(mortar,1,-76,y,76,y)
      for(let x=-81+(j%2)*11;x<76;x+=23){
        pen(shade,.8,x,y,x,y+9)
        box(r()<.46?'#ffbf6616':'#17213d10',x+1,y+1,22,8)
      }
    }
    for(let i=0;i<72;i++)box(i%3?'#121e3140':ember,r(-72,73),r(22,105),r(1,4),r(.5,1.2))
    c.restore()
    // Wedge-shaped stones and a deep recessed soffit.
    const pt=(a,b)=>[(63+b)*Math.cos(a),85-(58+b)*Math.sin(a)]
    for(let j=0;j<19;j++){
      const a=j*Math.PI/19,b=a+Math.PI/19
      shape(c,j===9?edge:j%3===1?mortar:stone,[...pt(a,-1),...pt(b,-1),...pt(b,7),...pt(a,7)])
      pen(shade,1,...pt(a,0),...pt(a,7))
      pen(edge,.85,...pt(a,6.7),...pt(b,6.7))
    }
    stripe('M-63 114V85A63 58 0 0 1 63 85V114',edge,1.7)
    stripe('M-60 114V87A60 57 0 0 1 60 87V114',mortar,2)
    path(c,'M-6 18H6L4 31H-4Z',stone,shade,1.4)
    pen(edge,2,-4,28,4,28)
    stripe(bay<4?'M61 84Q60 53 35 39':'M-61 84Q-60 53 -35 39',ember,1.5)
    c.restore()
  }
  for(let x=75;x<1200;x+=150){
    c.save();c.translate(x,0)
    if(x>600)c.scale(-1,1)
    draw('M-14 78V91L-20 109V114H20V109L14 91V78Z',mortar,shade,1.4)
    path(c,'M6 85H14V91L20 109H9Z',stone)
    pen(edge,1,14,89,18,105)
    for(let j=0;j<3;j++)box(shade,-15-j,88+7*j,30+2*j,1.6)
    box(shade,-20,79,40,7)
    box(edge,-20,79,40,1.6)
    box(stone,-19,81,38,2.5)
    box(ink,-21,107,42,7)
    box(shade,-21,107,42,3)
    box('#80c4b755',-14,110,20,1.3)
    box('#80c4b732',9,112,12,1.6)
    if(x%300===75){
      // Glazed gaslight with a little round hood.
      dot(0,37,11,shade);dot(0,37,9,edge);dot(0,37,7.5,ink)
      path(c,'M-4 34H4L3 41H-3Z',flame)
      dot(0,37,2.3,cream)
      pen(ink,1.4,0,27,0,32)
      halo(c,0,37,32,'255,137,34',phase==='night' ? .79 : .43)
    }else{
      draw('M-6 33L0 26L6 33L0 44Z',shade,stone,1.7)
      star(c,0,34,4,edge)
    }
    c.restore()
  }
  box(ink,0,0,1200,19)
  box(edge,0,0,1200,1.3)
  box(stone,0,5,1200,9)
  box(edge,0,5,1200,2)
  for(let x=0;x<1200;x+=25){
    box(shade,x,7,1.4,7)
    box(mortar,x+4,2,12,2)
    box(ember,x+r(1,11),r(7,13),r(3,10),1.4)
  }
  box(mortar,0,14,1200,2)
  c.restore()
}

// Polished tyres touch y=0, with the flanges behind the rail.
function truck({dot,pen},x,r){
  dot(x,-r,r,ink);dot(x,-r,r*.72,'#857463')
  dot(x,-r,r*.52,ink);dot(x,-r,r*.22,flame)
  pen('#c38c53',1,x-r*.35,-r*.5,x+r*.32,-r*.5)
}

function engine(c,p){
  const {draw,box,dot,pen,stripe,tone,edge,enamel,gold,lamp}=p
  // Bell, brass domes, whistle and flared stack. Outlet at (31,-71).
  draw('M25 -45V-57L20 -66H42L37 -57V-45Z',tone(-70,-44,green,ink,wine),ink)
  box(ink,18,-72,26,6)
  box(edge,20,-71,21,1.6);box(brass,24,-59,14,2.2)
  box(green,28,-56,2,8)
  pen(brass,1.2,23,-65,26,-60)
  for(const x of [54,86]){
    dot(x,-53,8,ink)
    dot(x,-53,6.5,gold(-60,14))
    box(gold(-56,12),x-7,-54,14,10);box(ink,x-10,-51,20,4)
    pen(cream,1,x-4,-55,x-4,-50)
  }
  stripe('M62 -48V-62H76V-48',ink,2.3)
  draw('M63 -50Q66 -56 67 -60H71Q72 -54 75 -50Z',flame,ink,.9)
  dot(69,-51,1.8,cream)
  pen(ink,3,97,-47,97,-66)
  pen(flame,1.3,97,-54,97,-65)
  // Firebox and copper hoops on enamel.
  draw('M16 -48H120V-18H16Z',tone(-48,-18,edge,enamel,green,ink,ink))
  for(const x of [32,47,71,94]){
    box(ink,x,-48,4.5,27)
    box(gold(-47,26),x+1,-47,2.2,24)
  }
  box(ink,12,-46,17,26)
  box('#345164',14,-45,3,24)
  for(let x=22;x<29;x+=3)box('#315166',x,-42,1.4,14)
  box(brass,17,-45,1.6,24)
  box(ink,15,-49,16,4)
  pen(cream,1,32,-46,96,-46)
  pen('#9bb799',1.4,41,-41,86,-41)
  for(const x of [38,66,80,98])dot(x,-39,.8,edge)
  star(c,49,-44,3.5,cream)
  pen(ink,3,20,-32,104,-32);pen(brass,1,18,-33,104,-33)
  stripe('M19 -27H80Q88 -27 88 -34T98 -41H107',ink,3)
  stripe('M19 -27H80Q88 -27 88 -34T98 -41H107','#95c6ad',1.1)

  // A crew window and a red sleeve resting on the sill.
  draw('M103 -60H139V-21H103Z',tone(-59,-23,enamel,green,ink))
  box(ink,106,-55,30,21)
  box(tone(-54,-35,flame,cream),108,-53,16,17)
  box(lamp,127,-53,7,17)
  dot(117,-44,3.7,ink);dot(117,-37,5,ink)
  path(c,'M107 -50Q115 -56 125 -50V-54H107',ink)
  path(c,'M111 -47L113 -50H121V-47Z',ink)
  pen(ink,1,110,-47,120,-47)
  pen(red,2.5,113,-38,121,-40)
  pen(ink,2,109,-36,115,-36)
  box(brass,105,-33,32,1.3)
  for(const x of [108,116,124,132])box(brass,x,-30,1.4,6)
  pen(brass,1.7,139,-40,139,-17)
  box(ink,135,-18,9,2)
  draw('M98 -60Q100 -66 106 -66H134Q141 -66 144 -60Z',wine)
  pen(edge,1.4,101,-62,140,-62)
  box(ink,98,-60,46,2)
  box('#407583',104,-64,31,1.2)
  // Chassis, pilot and headlight.
  box(ink,7,-22,139,13)
  box(red,6,-22,137,4);box(edge,6,-22,137,1.3)
  draw('M1 -3L10 -17H16L12 -3Z',red)
  pen(cream,1,4,-5,9,-13)
  box(ink,0,-6,14,2)
  box(ink,1,-20,17,4)
  box(red,2,-21,13,3)
  truck(p,21,7);truck(p,36,7);truck(p,132,8)
  box(ink,16,-11,26,6);box(brass,17,-10,23,2)
  box(ink,23,-17,14,7);box(gold(-17,6),24,-17,12,6)
  dot(9,-38,8,ink);dot(8.5,-38,6,brass)
  box(ink,2,-46,13,2)
  dot(7.8,-38,4.5,cream)
  c.save();c.translate(8,-38);c.scale(.54,1)
  halo(c,0,0,16,'255,163,43',.87)
  c.restore()
  star(c,7.6,-38,6,'#fffada')
  // The three drivers share one crank angle.
  for(const x of [56,85,114]){
    c.save();c.translate(x,-14.8)
    dot(0,0,14.8,ink);dot(0,0,13,gold(-13,26))
    dot(0,0,11,ink)
    for(let j=0;j<6;j++){
      c.rotate(TAU/12)
      pen('#cc5434',1.8,0,-11,0,11)
    }
    path(c,'M-10 -1Q-8 -10 2 -10Q-6 -7 -10 -1',brass)
    dot(0,0,4,brass);dot(0,0,2,ink)
    stripe('M-8 -3Q-5 -11 3 -8',edge,1.7)
    c.restore()
  }
  pen(ink,5,34,-13,62,-10,120,-10)
  pen(brass,3.2,34,-13,62,-10,120,-10)
  pen(cream,1.4,35,-14,62,-11,120,-11)
  for(const x of [62,91,120]){dot(x,-10,2.7,ink);dot(x,-10,1.4,cream)}
}

function tender(c,p){
  const {box,dot,draw,pen,edge,enamel,tone}=p
  for(const x of [155,168,185,198])truck(p,x,6.6)
  box(ink,144,-15,62,7)
  box(brass,151,-11,22,2);box(brass,181,-11,21,2)
  draw('M149 -30L153 -42L158 -40L162 -45L169 -44L175 -48L180 -46L186 -47L196 -43L201 -31Z',ink)
  const r=random(176)
  for(let i=0;i<32;i++)dot(r(157,196),r(-42,-37),r(.5,1.35),'#355268')
  draw('M146 -36H203V-13H146Z',tone(-35,-13,enamel,green,ink))
  box(edge,146,-36,57,2);box(red,145,-16,59,3)
  pen(brass,1,149,-32,200,-32,200,-19,149,-19,149,-32)
  box(ink,164,-31,21,12)
  box(cream,166,-31,17,11)
  pen(wine,1,166,-31,174,-25,183,-31)
  dot(174,-25,2.4,red)
  for(const x of [155,193])star(c,x,-25,3.5,flame)
  pen(ink,2,151,-36,139,-54)
  pen(brass,.9,151,-38,140,-54)
}

function car(c,p,x,w,type){
  c.save();c.translate(x,0)
  const {box,dot,draw,pen,stripe,tone,edge,shade,enamel,lamp}=p
  const platform=type==='parlour'?13:0
  const end=w-platform,mail=type==='post',saloon=type==='saloon'
  box(ink,-7,-13,w+7,5)
  for(const a of [13,w-13]){
    truck(p,a-5,5.2);truck(p,a+5,5.2)
    box(ink,a-12,-9,24,5)
    pen(brass,1.4,a-9,-8,a+9,-8)
    dot(a,-6,1,edge)
  }
  box(ink,w/2-12,-9,24,3)
  box(ink,0,-47,end,36)
  box(ink,-4,-41,5,25)
  box('#45616d',-3,-40,1,20)
  box(saloon?green:wine,2,-45,end-4,31)
  box(tone(-22,-15,saloon?enamel:red,saloon?green:wine),2,-23,end-4,8)
  box(ink,0,-15,w,4);box(brass,0,-15,w,1.7)
  box(saloon?green:ink,0,-23,end,2)
  pen(edge,1.4,0,-24,end,-24)
  for(let j=3;j<end-3;j+=11)box('#ffd67d6b',j,-20,1,4)
  pen(edge,1.5,0,-44,end,-44)
  // A double roof with a short run of clerestory glass.
  const roof=tone(-55,-45,edge,shade,ink)
  draw('M-2 -46Q-2 -51 5 -51H'+(w-6)+'Q'+(w+2)+' -51 '+(w+1)+' -46Z',roof)
  box(ink,6,-55,w-12,5)
  for(let a=9;a<w-10;a+=6)box('#a7845d',a,-54,4,2)
  pen(edge,1.45,5,-55,w-5,-55)
  pen('#779e9d',1,-1,-48,w,-48)
  const lit=tone(-43,-25,brass,cream,lamp)
  if(mail){
    // Four sorting lights and an open door with a canvas sack.
    for(const a of [4,15,56,67]){
      box(ink,a-1,-42,9,12);box(lit,a,-41,7,9)
      pen(wine,.8,a,-38,a+7,-38)
      box(brass,a,-20,6,1)
    }
    box(ink,25,-44,27,29)
    box(lit,27,-42,22,26)
    box(wine,39,-38,10,22)
    for(let j=0;j<4;j++)box(brass,41,-36+5*j,7,1)
    draw('M29 -33L37 -33L35 -29Q44 -15 34 -15Q22 -15 31 -29Z','#dc9349',ink,1.3)
    pen(red,1.5,30,-29,36,-29)
    path(c,'M30 -23H36V-19H30Z',cream)
    stripe('M30 -23L33 -20L36 -23',wine,.9)
    box(ink,24,-15,29,2)
  }else{
    const n=saloon?7:5,gap=(end-8)/n
    for(let i=0;i<n;i++){
      const a=5+gap*i,b=gap-3
      box(ink,a-1,-43,b+2,19)
      box(lit,a,-42,b,16)
      box(wine,a,-39,b,1)
      if(saloon){
        path(c,'M'+a+' -42h'+b+'v12l-3 -8h-'+(b-6)+'l-3 8Z',wine)
        if(i===1 || i===4 || i===5){
          dot(a+4,-32,2.3,ink);dot(a+4,-27,3.5,ink)
          if(i===4)pen(ink,1.6,a,-34,a+8,-34)
        }
        dot(a+b*.5,-18,1.3,brass)
      }else{
        const m=a+b/2
        if(i===1||i===3){
          box(ink,m-1,-34,2,9)
          path(c,'M'+(m-3)+' -36h6l2 5h-10Z',red)
          box(ink,m-5,-28,10,3)
        }else{
          pen(wine,1.2,m,-42,m,-26)
          pen(cream,1,a+2,-34,m-1,-37)
        }
      }
    }
  }
  if(platform){
    for(let i=0;i<4;i++)pen(brass,1.35,end+2+3*i,-27,end+2+3*i,-15)
    pen(ink,2,w-2,-45,w-2,-13)
    pen(cream,1.5,end,-27,w,-27)
    pen(ink,3,w-4,-39,w+1,-39)
    dot(w,-36,3,red);dot(w,-36,1.6,flame)
    halo(c,w-2,-36,7,'255,68,34',.72)
    star(c,end*.5,-19,3.2,flame)
  }
  halo(c,end*.45,-33,31,'255,152,44',saloon ? .18 : .11,.49)
  c.restore()
}

// Move the whole train by translating the caller. Leave the rail at y=0.
// The lamp is at (8,-38). The caller can add a plume at (31,-71).
/** @param {CanvasRenderingContext2D} c @param {'dawn'|'dusk'|'night'} phase */
export function local(c,phase){
  c.save()
  c.beginPath();c.rect(0,-74,500,74);c.clip()
  c.lineJoin=c.lineCap='round'
  const p=tools(c,phase)
  engine(c,p)
  tender(c,p)
  car(c,p,209,77,'post')
  car(c,p,291,96,'saloon')
  car(c,p,392,103,'parlour')
  c.restore()
}
