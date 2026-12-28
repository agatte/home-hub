// The old mail carriers. Local coordinates keep the needle motion separate
// from the illustrated carriage, seaplane, solar paddles and trusses.
import { halo, honey, ink, lamp, line, oval, path, rect, shape, wash, TAU } from '../ink.js'

const cream = '#ffebbd'
const shadow = '#0d172b'
const engine = '#293d52'
const red = '#ce4632'
const orange = '#ef9254'

function truss(c, x, y, w, h, segments) {
  const gap = w / segments
  rect(c, engine, x, y, w, h)
  rect(c, cream, x, y, w, 2)
  rect(c, '#789cb5', x, y + h - 1, w, 1.5)
  for (let i = 0; i < segments; ++i) {
    const a = x + i * gap
    line(c, '#b9cad1', 1.5, [a, y + h, a + gap / 2, y, a + gap, y + h])
  }
}

function wing(c, x, y, w, h) {
  const fill = wash(c, y, y + h, '#60466e', '#1c3462', '#293964', '#bb805a')
  rect(c, shadow, x - 3, y - 3, w + 6, h + 6)
  rect(c, fill, x, y, w, h)
  for (let i = 0; i <= 16; ++i) {
    const ry = y + h * i / 16
    rect(c, i % 4 ? '#c5b1af85' : '#f2bf82', x, ry, w, i % 4 ? 1 : 1.8)
  }
  for (let i = 0; i <= 4; ++i) {
    rect(c, i % 2 ? '#dac6c374' : '#ffd7a0', x + i * w / 4, y, i % 2 ? 1 : 1.5, h)
  }
  rect(c, '#c97232', x - 3, y - 2, 2.5, h)
  rect(c, '#fff2b4', x - 2, y - 2, w + 3, 2)
}

function cylinder(c, x, y, w, h) {
  rect(c, wash(c, y, y + h, '#ffefcb', '#e1ded5', '#69849d', '#1b2c41'), x, y, w, h)
  oval(c, '#47566a', x + w, y + h / 2, 4, h / 2)
  oval(c, '#f6dfbd', x, y + h / 2, 3, h / 2)
  for (const dx of [4, w - 6]) rect(c, '#35425ea3', x + dx, y + 1, 2, h - 1)
}

// Stylized silhouette. Position in the painting is not a tracking display.
export function station(c, t, height) {
  c.save()
  c.translate(544 + 34 * Math.sin(t / 8), 243 - height * .5 + 12 * Math.cos(t / 7))
  c.rotate(-.22 + .04 * Math.sin(t / 11))
  c.transform(1, 0, .18, .83, 0, 0)
  c.scale(1.05, 1.04)
  for (const side of [-1, 1]) {
    c.save()
    c.scale(side, 1)
    for (const dy of [-1, 1]) {
      // White thermal radiators, then four pairs of large solar arrays.
      c.save()
      c.scale(1, dy)
      for (let j = 0; j < 3; j++) {
        rect(c, '#8aa6bb', 75 + j * 18, 5, 16, 73)
        rect(c, '#f8e7c7', 75 + j * 18, 5, 4, 73)
      }
      for (const d of [153, 250]) {
        rect(c, shadow, d - 2, 0, 7, 182)
        rect(c, cream, d - 2, 2, 2, 180)
        wing(c, d - 40, 15, 33, 164)
        wing(c, d + 9, 15, 33, 164)
      }
      c.restore()
    }
    truss(c, 0, -7, 258, 16, 16)
    for (const x of [134, 150, 248]) cylinder(c, x, -10, 12, 22)
    c.restore()
  }
  cylinder(c, -75, 8, 135, 18)
  c.save()
  c.rotate(Math.PI / 2)
  for (const [x, y, w, h] of [[-104,-9,56,18],[-47,-18,65,36],[21,-15,47,30],[69,-12,43,23],[112,-9,32,18]]) {
    cylinder(c, x, y, w, h)
  }
  c.restore()
  cylinder(c, -58, 53, 96, 18)
  path(c, 'M32 0l32 -48 29 -5 19 21', null, cream, 4)
  oval(c, '#c5deed', -34, -40, 19, 12, -.6)
  oval(c, '#586984', -36, -44, 17, 6, -.6)
  lamp(c, 12, 33, 3.6)
  halo(c, -287, 177, 82, '255,205,115', .7)
  lamp(c, -287, 177, 5)
  c.restore()
}

export function goes(c, t) {
  c.save()
  c.translate(620 + Math.sin(t * .15) * 26, 227 + Math.sin(t * .23) * 14)
  c.rotate(-.38)
  truss(c, 4, -6, 131, 14, 7)
  for (let i = 0; i < 4; i++) wing(c, 116 + i * 45, -66, 40, 130)
  shape(c, '#84431d', [-58,-64,22,-64,68,-32,68,74,-17,74,-58,44])
  shape(c, '#ec9b3e', [-58,-64,-12,-30,-12,74,-58,44])
  shape(c, '#ffdc87', [-58,-64,22,-64,67,-32,-12,-32])
  for (let i = 0; i < 3; i++) {
    rect(c, '#f8bd6e', -11, i * 34 - 29, 76, 29)
    rect(c, '#a06435', 12, i * 34 - 29, 3, 29)
    rect(c, '#d57739', 54, i * 34 - 29, 5, 29)
  }
  rect(c, '#f3d7b5', -38, -93, 39, 29)
  cylinder(c, -63, -115, 54, 37)
  cylinder(c, -85, -25, 28, 35)
  line(c, cream, 5, [-28,55,-89,112])
  path(c, 'M-158 82 Q-58 40 -46 145 Q-96 146 -158 82Z', '#ddd5c6')
  oval(c, '#7e939e', -102, 114, 65, 14, .52)
  line(c, cream, 3, [-128,99,-145,167,-80,126])
  lamp(c, -145,167,5)
  lamp(c, 63,-29,4)
  c.restore()
}

export function plane(c, t) {
  c.save()
  c.translate(474 + 98 * Math.sin(.15 * t), 240 + Math.sin(.65 * t) * 10)
  c.rotate(-.102 + Math.sin(t * .25) * .034)
  c.scale(1.32,1.32)
  // Far wing and floats.
  path(c, 'M0 -17L136 -91Q148 -96 193 -88L75 -11Z', '#902d2e', shadow, 2)
  line(c, honey, 3, [28,-32,140,-90,180,-90])
  for (const y of [56,76]) {
    line(c, shadow, 6, [-60,y,-12,11,64,y,81,19])
    path(c, 'M-112 ' + y + 'h211l42 -6q-11 22 -56 22h-147z', wash(c,y,y+16,'#f3bd67',red,'#572337'),shadow,2)
  }
  // Tail and fuselage.
  path(c, 'M-153 -21 Q-142 -75 -175 -73 L-196 -72 L-199 -5 L-73 12 Q-44 30 95 28 Q145 28 145 -4 Q147 -28 92 -28 L60 -59 L-6 -59 L-39 -28Z',
    wash(c,-66,28,'#ff8747',red,'#a42624','#682329'),shadow,2)
  path(c, 'M-198 -16L-38 -17L97 -17 Q151 -17 139 8L-40 8Z', cream)
  path(c, 'M-75 5L122 -2L133 4L124 9Z', '#b9382b')
  path(c, 'M-180 -16l-65 12 -6 -10 54 -12z', red,shadow,2)
  line(c, cream, 6, [-194,-47,-157,-47])
  for (const x of [-26,2,30,58]) {
    const r = x===58 ? 31 : 21
    const l = x===-26 ? 15 : 0
    shape(c, ink, [x,-22,x+l,-51,x+21,-51,x+r,-22])
    shape(c, '#699da8', [x+l+1,-36,x+l+1,-49,x+19,-49,x+20,-43])
  }
  rect(c, shadow, 135,-22,13,44)
  oval(c, '#eeb459',151,0,10,9)
  oval(c, '#fff4da38',159,0,9,94)
  oval(c, '#23335180',159,0,3,95*Math.abs(Math.sin(13*t)))
  lamp(c, 110,14,4.5)
  // Struts and the nearer wing.
  line(c, shadow, 5, [-19,14,-90,34,34,4])
  path(c, 'M-38 -11L51 -5L-117 63 Q-130 70 -181 57 Q-192 52 -169 41Z',
    wash(c,-12,61,'#ffbc65','#e6552f','#8a2927'),shadow,2)
  shape(c, cream, [-135,29,-70,43,-95,54,-157,38])
  line(c,'#ffcf87',3, [-175,45,-38,-10,48,-5])
  lamp(c,-170,54,3)
  c.restore()
}

export function rail(c, t, beats) {
  const r = 48
  // Arched trestle.
  for (let i = -1; i < 10; i++) {
    const x = 84 + i * 113
    path(c, 'M'+(x-r)+' 620V355h113v265h-17V457a48 48 0 0 0 -96 0Z', shadow)
    path(c, 'M'+(x-r-6)+' 546v-87a54 54 0 0 1 108 0v87', null, '#774959', 2)
    rect(c, engine, x+51,380,6,147)
  }
  rect(c, '#212035',0,343,960,28)
  rect(c, '#f8a156',0,350,960,2)
  for (let j=0;j<960;j+=19) rect(c, shadow,j,325,3,23)
  line(c, ink, 2, [0,328,960,328])
  c.save()
  c.translate(694 + Math.sin(.14*t)*117,344)
  for (let k = 1; k <= 7; k++) {
    const x = -213 - k * 155
    rect(c, shadow, x, -13, 156,11)
    rect(c, red, x, -77, 148,64)
    rect(c, '#622036', x,-46,148,32)
    rect(c, '#262335',x-3,-81,154,12)
    rect(c, orange,x-3,-81,154,2)
    for(let i=0;i<8;i++) {
      const left=x+7+i*17
      rect(c,ink,left,-63,15,25)
      rect(c, cream,left+1,-60,12,18)
      rect(c, orange,left+1,-60,12,6)
      if (i % 2) oval(c,'#442336',left+8,-43,4,9)
    }
    for (const dx of [20,43,109,132]) oval(c,ink,x+dx,-7,11)
  }
  // Stack, cab, boiler and running gear.
  rect(c, shadow, -218,-91,83,80)
  rect(c, '#be3931', -212,-88,73,61)
  rect(c, shadow, -226,-102,96,16)
  rect(c, honey,-224,-100,88,3)
  rect(c, honey,-197,-80,39,37)
  rect(c, ink,-183,-80,3,37)
  oval(c,ink,-167,-51,6,12)
  path(c,'M-143 -60h103q23 0 23 20v22h-126Z',engine,shadow,4)
  rect(c,shadow,-203,-40,190,23)
  rect(c,red,-213,-30,208,7)
  for(const dx of [-121,-100,-79,-58]) rect(c,'#d18d4f',dx,-58,3,18)
  rect(c,ink,-115,-73,22,16)
  path(c,'M-63 -58v-20l-8 -14v-8h41v8l-10 14v20Z',ink)
  rect(c,orange,-70,-98,39,4)
  for(let i=0;i<4;i++){
    const x=-177+44*i
    oval(c,shadow,x,-20,21)
    oval(c,'#a74432',x,-20,16)
    for(let k=0;k<8;k++) {
      const a=TAU*k/8 + t*3
      line(c,shadow,3,[x,-20,x+Math.sin(a)*14,-20+Math.cos(a)*14])
    }
  }
  const dy=9*Math.sin(t*3)
  rect(c,'#998780',-180,-22+dy,138,5)
  shape(c,'#ffe8a336',[-15,-49,241,-95,241,-6])
  lamp(c,-15,-49,8)
  // Smoke follows the hand-keyed rhythm.
  for(let j=32;j>=0;j--){
    const f=((t*.285+j/33)%1)
    const swell=beats[j%beats.length]==='-' ? 1.3 : .94
    c.globalAlpha=.52*(1-f)
    oval(c, j%2?'#dda193':'#d8c1c7',-50-374*f,-102-146*Math.sqrt(f)+Math.sin(f*19)*7,9+f*58*swell,10+f*48)
  }
  c.restore()
}
