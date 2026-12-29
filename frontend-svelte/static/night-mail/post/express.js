import { amber, halo, line, oval, path, random, rect, star, wash } from '../ink.js'
import { littlePaw, tabby } from '../tabby.js'

// A pair of short clerestory cars, a coal tender and a ten-wheeler.
// The rail is at 279. Stack lip (1900,10), headlamp (1992,92).
export function express(c, layer = 'poster') {
  c.save()
  c.lineJoin = c.lineCap = 'round'
  const k = '#080e1f', iron = '#29354a', rim = '#a5c3cf', rust = '#803131'
  const teal = '#093d48', gold = '#f1b75d', brass = '#aa612f', ivory = '#fff3c0'
  const r = random(111)
  const box = (x,y,w,h,f) => rect(c,f,x,y,w,h)
  const dot = (x,y,a,f) => oval(c,f,x,y,a)
  const draw = (d,f,s = k,w = 2) => path(c,d,f,s,w)
  const pen = (s,w,...p) => line(c,s,w,p)
  const tint = (a,b,...s) => wash(c,a,b,...s)
  const red = (a,b) => tint(a,b,'#572030','#b13831','#8b2228','#451927')
  const gilt = (y,h) => tint(y,y+h,'#fff3ac',gold,brass,'#56232c',gold)
  const pane = tint(73,154,'#fe7129','#ffbe48','#ffedac','#ed7026')
  function scuff(x,y,w,h,n) {
    for(let i=0;i<n;i++)box(r(x,x+w-7),r(y,y+h),r(.5,6),r(.3,1),i%2?'#ffebac26':'#120b2732')
  }
  function move(x,y,paint) {
    c.save()
    c.translate(x,y)
    paint()
    c.restore()
  }
  function studs(x,y,n,step) {
    for (let i=0;i<n;i++) {
      dot(x+i*step,y,1.9,k)
      dot(x+i*step,y-.7,1.25,gold)
    }
  }
  function seal(x,y,s) {
    move(x,y,()=>{
      c.scale(s,s)
      box(-31,-19,62,38,k)
      box(-29,-17,58,34,'#ffdc93')
      pen(brass,2,-29,17,0,-3,29,17)
      pen(rust,2,-29,-17,0,3,29,-17)
      dot(0,3,7,'#bd3026')
      star(c,0,3,5,ivory)
    })
  }
  function wheel(x,radius) {
    move(x,279-radius,()=>{
      c.scale(radius/60,radius/60)
      dot(0,0,60,k)
      dot(0,0,57,tint(-58,58,rim,iron,'#68869a',ivory))
      dot(0,0,52,brass)
      // Let the rotating spokes show through. The rim keeps its fixed reflections.
      if(layer==='body') {
        c.translate(-60,-60)
        c.globalCompositeOperation='destination-out'
        dot(60,60,49,k)
        return
      }
      dot(0,0,49,k)
      for(let j=0;j<16;j++){
        c.rotate(Math.PI/8)
        pen('#782131',7,0,0,0,48)
        pen('#e15a34',2,-2,9,-2,46)
      }
      c.rotate(-Math.PI/4)
      draw('M-44 -20Q-3 -2 44 -20A48 48 0 0 0 -44 -20',red(-51,-13))
      studs(-24,-26,5,12)
      dot(0,0,15,brass)
      dot(0,0,11,iron)
      dot(0,0,6,ivory)
    })
  }
  if(layer==='wheel') {
    c.translate(0,-159)
    wheel(60,60)
    c.restore()
    return
  }
  function truck(x,span=64) {
    box(x-24,206,span+48,27,k)
    for(const a of [x,x+span]) wheel(a,span/2-3)
    const y=(layer==='body' ? 282 : 278)-span/2
    for(let j=0;j<4;j++)box(x+20,y-21+j*3,span-40,1.6,brass)
    pen(k,5,x,y,x+14,y-19,x+span-14,y-19,x+span,y)
    box(x-9,y-10,span+18,18,iron)
    box(x,y-7,span,2,'#607087')
    for(const a of [x,x+span]){
      dot(a,y,11,k)
      dot(a,y,7,brass)
      dot(a,y,3,gold)
    }
    for(let i=0;i<3;i++)box(x+16,y-3+i*5,span-32,3,k)
  }
  function car(x,mail) {
    move(x,0,()=>{
      const wall=mail ? red(53,210) : tint(57,216,'#091329','#17626a','#0b3f48','#082532')
      truck(69)
      truck(373)
      box(6,191,498,37,k)
      box(155,220,188,20,iron)
      pen(k,5,122,231,184,256,321,256,390,228)
      pen(brass,1.6,159,245,184,254,321,254,351,242)
      for(const a of [184,249,321])box(a,224,4,33,k)
      for(let j=0;j<17;j++)box(193+j*7,229,3,8,'#6b5962')
      for(const a of [15,474]){
        box(a,218,18,33,k)
        for(let i=0;i<3;i++){
          box(a-3,224+i*12,27,7,iron)
          box(a-3,224+i*12,27,2,brass)
        }
        box(a,61,13,129,brass)
      }
      box(14,60,482,152,wall)
      for(const y of [70,149,155,202,207])box(14,y,482,2,gold)
      for(const a of [21,452]){
        box(a,74,36,125,k)
        box(a+2,76,32,122,mail?teal:rust)
        box(a+6,83,24,58,pane)
        box(a+5,93,26,3,k)
        box(a+6,152,19,38,'#080e1f40')
        pen(gold,2,a+29,163,a+29,172)
        dot(a+29,163,2,gold)
      }
      for(let i=0;i<8;i++){
        if(mail && (i===3 || i===4))continue
        move(67+i*48,0,()=>{
          box(-2,76,43,70,brass)
          box(0,78,39,65,k)
          box(3,81,33,59,pane)
          box(4,82,31,r(3,17),'#ae3b29')
          box(3,100,33,2,iron)
          if(mail && i!==6 && i!==2){
            for(let j=0;j<3;j++){
              const y=111+j*10
              box(4,y,32,10,'#713130')
              for(let h=6;h<=20;h+=14)box(h,y+2,13,r(1,6),'#ffe9a4')
              box(4,y+7,32,2,brass)
            }
          }else if(i%3===1 || i===6){
            move(i===7?37:1,140,()=>{
              if(i===7)c.scale(-1,1)
              c.scale(1,i===6 ? .73 : 1)
              dot(18,-24,8,'#613038')
              draw('M4 -1Q6 -21 21 -19L30 -1Z','#442033',rust)
              if(i===1)dot(10,-27,5,k)
              else if(i!==6)draw('M4 -28H13V-35H23V-28H31Z',k)
            })
          }else pen('#fff0aaad',3,6,r(121,133),r(21,32),86)
          halo(c,20,119,52,amber,.26,1.1)
          box(-1,161,42,36,brass)
          box(1,163,38,32,mail?teal:rust)
          if(i%2)star(c,20,179,9,gold)
          else seal(20,179,.44)
        })
      }
      if(mail){
        box(207,72,96,138,k)
        box(212,77,86,129,tint(77,200,'#693034','#ff912a','#ffda77','#703036'))
        box(212,102,86,4,k)
        for(let i=0;i<4;i++){
          box(215+i*21,82,17,16,ivory)
          box(215+i*21,108,17,15,brass)
        }
        box(216,164,47,40,'#a6552d')
        box(219,159,42,10,gold)
        seal(239,183,.43)
        // Fig supervises the sorting.
        draw('M258 189Q245 161 265 151L282 151Q292 172 288 192Z','#675861',k,1.2)
        draw('M265 151L281 151L276 172Z',ivory)
        draw('M254 168L265 172L254 171M254 174L265 177L255 177Z',k)
        c.save()
        c.translate(275,146)
        c.rotate(.09)
        c.scale(.78,.78)
        tabby(c,1,1)
        c.restore()
        for(const a of [270,283]) littlePaw(c,a,190)
        path(c,'M269 186Q243 192 247 181C249 170 235 174 239 179',null,k,5)
        box(212,192,86,11,iron)
        box(212,192,86,2,gold)
        draw('M264 154L283 163V154L264 163Z','#68cce2',teal,1)
        box(198,203,115,5,iron)
      }
      draw('M0 62Q9 39 42 38H468Q490 39 509 62L505 69H4Z',tint(38,68,rim,iron,k))
      box(39,26,429,20,k)
      for(let i=0;i<26;i++)box(48+i*16,31,11,11,i%3?brass:gold)
      box(35,23,437,5,iron)
      box(37,23,432,2,rim)
      box(5,61,500,3,gilt(61,3))
      studs(18,216,40,12)
      for(let i=0;i<27;i++)box(46+i*16,45,2,13,'#819ea05c')
      scuff(17,45,476,163,1550)
    })
  }
  box(4,204,2026,13,k)
  car(14,false)
  car(544,true)
  for(const x of [4,520,1050])box(x,181,17,37,iron)
  pen(brass,4,20,166,20,185,28,185)
  dot(20,166,10,k)
  dot(20,166,6,'#ff4235')
  dot(19,164,3,ivory)
  box(9,153,22,4,gilt(153,4))
  for(const x of [529,1059]){
    box(x-11,207,36,9,brass)
    dot(x+8,210,6,iron)
    oval(c,k,x+6,221,10,13)
    oval(c,brass,x+6,221,6,8)
    oval(c,k,x+6,221,4,6)
  }

  // Coal bunker and lettered side of the tender.
  truck(1129,58)
  truck(1268,58)
  box(1077,192,291,34,k)
  for(let i=0;i<81;i++){
    const x=r(1102,1350)
    const y=100+r(-15,8)+Math.abs(1225-x)*.28
    dot(x,y,13,iron)
    dot(x,y+3,13,k)
  }
  draw('M1084 108H1353L1364 136V208H1084Z',red(111,211))
  box(1078,107,281,9,gilt(107,9))
  box(1091,128,264,69,gold)
  box(1094,130,259,65,tint(130,195,'#125361',teal,'#08222f'))
  for(const y of [136,187])box(1112,y,222,1,gold)
  c.textAlign='center'
  c.textBaseline='middle'
  c.font='bold 34px Georgia,serif'
  c.fillStyle=ivory
  c.fillText('NIGHT MAIL',1224,164,192)
  for(const x of [1109,1337])star(c,x,162,9,gold)
  for(const y of [122,203])studs(1093,y,23,11.6)
  for(const x of [1075,1362]){
    box(x,116,5,115,brass)
    for(let i=0;i<7;i++)box(x-6,127+i*15,17,3,gold)
  }

  // Smokebox, boiler bands and steam fittings.
  const copper=['#703038','#be6032','#ffe093','#b2582a','#622834']
  const metal=(x,w)=>{
    const g=c.createLinearGradient(x,0,x+w,0)
    copper.forEach((s,i)=>g.addColorStop(i/4,s))
    return g
  }
  draw('M1449 72H1956Q1990 84 1987 123Q1986 154 1961 171H1449Z',
    tint(72,170,'#739fac','#285e67','#133446','#091525','#0b1122'),k,4)
  box(1507,74,332,97,tint(74,171,'#508090','#217075','#125159','#0c363e','#0a1929'))
  box(1540,79,295,5,'#7fbeb4')
  for(const x of [1558,1641,1721,1815,1840,1956]){
    box(x,72,12,99,k)
    box(x+2,72,8,99,gilt(72,99))
  }
  for(const y of [81,148])studs(1860,y,9,11)
  for(const x of [1598,1684]){
    const w=x===1598?25:19
    oval(c,metal(x-w,w*2),x,49,w,19)
    box(x-w,49,w*2,23,metal(x-w,w*2))
    for(const y of [49,67])box(x-w-4,y,2*w+8,6,gilt(y,6))
    dot(x,31,4,gold)
  }
  pen(k,6,1761,74,1761,41,1794,41,1794,73)
  pen(gold,1.5,1761,70,1761,42,1794,42,1794,70)
  draw('M1774 36H1781Q1780 52 1793 60H1762Q1776 50 1774 36Z',gilt(36,24))
  dot(1777,63,3,gold)
  // Flared copper cap. Leave the sky clear for the illustrator's smoke.
  draw('M1860 72Q1880 72 1878 55L1864 18H1936L1922 55Q1920 72 1940 72Z',tint(17,71,iron,k,iron),k,3)
  box(1861,9,78,14,gilt(9,14))
  box(1862,8,76,4,k)
  box(1862,10,76,2,ivory)
  box(1875,53,50,6,gilt(53,6))
  star(c,1900,38,9,gold)
  pen(brass,1,1888,38,1912,38)
  pen(rim,3,1871,25,1883,51)
  pen(gold,2,1929,26,1918,51)
  for(let i=0;i<2;i++){
    const x=1555+i*10
    box(x,31+i*8,6,41-i*8,metal(x,6))
    box(x-2,28+i*8,10,6,gold)
  }
  for(const x of [1581,1656,1741,1820,1916,1941])dot(x,115,6,k)
  pen(k,7,1522,116,1949,116)
  pen(gold,3,1522,114,1949,114)
  box(1623,133,170,12,iron)
  studs(1631,137,13,13)
  pen(brass,4,1551,136,1581,136,1605,159,1820,159,1845,131,1943,131)
  for(const x of [1581,1845,1943]){
    dot(x,133,9,k)
    dot(x,133,6,brass)
    dot(x,132,3,gold)
  }
  // Arched cab.
  draw('M1386 169V51H1546V169Z',red(51,172))
  box(1395,60,143,101,brass)
  box(1398,62,137,98,teal)
  for(const x of [1409,1475]){
    move(x,0,()=>{
      draw('M0 131V86C0 61 48 61 48 86V131Z',pane,k,4)
      pen(gold,2,0,136,48,136)
      box(1,89,46,3,rust)
    })
  }
  draw('M1480 129L1488 113Q1478 105 1486 99L1503 101L1508 109H1505Q1506 113 1500 114L1510 121L1519 118L1521 129Z',iron)
  draw('M1484 103L1480 96L1501 92L1513 101Z',k)
  pen(brass,2,1503,105,1506,108,1503,108,1503,112,1500,112)
  box(1408,143,116,3,gold)
  draw('M1368 48Q1397 23 1437 22H1524Q1542 22 1561 45L1559 53H1369Z',tint(21,52,rim,iron,k))
  pen(gold,3,1371,47,1558,47)
  studs(1395,154,14,10)
  box(1377,165,640,31,k)
  box(1380,167,635,8,gilt(167,8))
  box(1370,174,651,7,rust)
  for(const x of [1471,1603,1735]){
    wheel(x,60)
    move(x,0,()=>{
      draw('M-67 207Q-56 149 0 149Q56 149 67 207L59 207Q44 163 0 163Q-44 163 -59 207Z',red(148,193))
      path(c,'M-63 203Q-47 154 0 154Q50 154 63 203',null,gold,2.5)
    })
  }
  seal(1466,137,.58)
  truck(1871,80)
  box(1814,190,80,54,k)
  box(1819,193,71,46,tint(193,239,rim,iron,k))
  box(1871,191,4,47,brass)
  for(const x of [1819,1884])box(x,192,7,48,gilt(192,48))
  // Main rod, coupling rod and brass crank pins.
  if(layer!=='body') {
    pen(k,17,1491,239,1755,239)
    pen(rim,9,1491,239,1755,239)
    pen(k,15,1623,239,1806,217,1849,217)
    pen('#c69268',9,1623,239,1806,217,1849,217)
    pen(ivory,2,1623,235,1806,213,1849,213)
    for(const x of [1491,1623,1755]){
      dot(x,239,12,k)
      dot(x,239,8,gold)
      dot(x,239,4,iron)
    }
  }
  pen(k,6,1569,180,1587,209,1799,209,1816,196)
  pen(gold,2,1569,179,1587,208,1799,208,1816,195)
  for(const x of [1587,1799])dot(x,208,5,brass)
  studs(1828,199,6,10)
  // Headlight and pilot.
  draw('M1977 101Q2013 123 1978 166H1967V104Z',iron)
  box(1975,98,23,68,metal(1975,23))
  pen(k,7,1996,123,2016,123,2016,173)
  pen(gold,2,1996,121,2016,121,2016,164)
  box(1960,118,47,5,brass)
  box(1960,72,37,41,gilt(72,41))
  box(1966,65,35,8,iron)
  dot(1992,92,24,k)
  dot(1992,92,21,brass)
  dot(1992,92,16,gold)
  dot(1992,92,13,'#fffbd5')
  halo(c,1992,92,23,amber,.4)
  dot(1992,92,10,'#fffbd5')
  scuff(1093,121,257,82,410)
  scuff(1387,75,568,90,1000)
  box(1981,182,60,23,red(182,205))
  box(2007,189,53,10,iron)
  draw('M1983 205H2025L2075 268H1993Z',k)
  for(let i=0;i<7;i++)pen('#b53a31',5,1986+i*6.4,209,1996+i*12,265)
  pen(gold,3,2027,207,2074,265,1993,265)
  studs(1986,185,6,10)
  c.restore()
}
