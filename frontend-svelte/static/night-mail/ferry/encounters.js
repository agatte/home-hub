// Two Knocks. Coordinates are relative to the water. Phase is the one-shot
// action, time is the slow breeze and surface motion that continue afterwards.
import { amber, clamp, halo, honey, lerp, line, oval, random, shape, smooth, star, TAU, wash } from '../ink.js'

export const discoveries = ['shoal', 'lily', 'bow', 'whale']

const { sin, cos, PI } = Math
const ivory = '#fff3cc', deep = '#07172d', pool = '#86e5df', frost = '#d6fff0'
const teal = '86,229,237'
const ease = (a, b, p) => smooth((p - a) / (b - a))
const paths = new Map()

// Only fixed outlines go through this cache. Moving curves use the pen directly.
function paint(c, d, fill, stroke, weight = 1) {
  if (!paths.has(d)) paths.set(d, new Path2D(d))
  const p = paths.get(d)
  if (fill) {
    c.fillStyle = fill
    c.fill(p)
  }
  if (stroke) {
    c.strokeStyle = stroke
    c.lineWidth = weight
    c.stroke(p)
  }
  return p
}

function place(c, x, y, tilt = 0, sx = 1, sy = sx) {
  c.save()
  c.translate(x, y)
  c.rotate(tilt)
  c.scale(sx, sy)
}

function horizon(c) {
  c.save()
  c.beginPath()
  c.rect(-386, -301, 772, 304)
  c.clip()
}

function glint(c, x, y, r, gold = false) {
  halo(c, x, y, r * 3.6, gold ? amber : teal, .53)
  star(c, x, y, r, gold ? ivory : frost)
  oval(c, '#fffef3', x, y, r * .24)
}

// A broken reflection follows local capillary waves. Every piece has
// its own drift, while the vertical ordering of the colours stays intact.
function shimmer(c, t, x, width, light = pool) {
  const rand = random(714)
  halo(c, x, 9, width, teal, .23, .215)
  oval(c, '#081f3669', x, 6, width * .85, 14)
  for (let i = 0; i < 62; i++) {
    const d = rand() ** 1.55
    const y = 3 + 95 * d + 2 * sin(t * 1.4 + 21 * d)
    const u = rand(-1, 1) * (1 - d * .54)
    const j = sin(t * 1.9 + y * .16 + i)
    const a = x + width * u + 10 * j
    const w = width * rand(.025,.13) * (1 + .27 * j)
    const h = rand(.45, 2.2)
    const col = [light, '#a3edff9a', '#27517f', '#122845d9', '#9cb5dd85', '#ffd395b0'][i % 6]
    shape(c, col, [a-w,y, a+w*.47,y-h, a+w,y, a-.2*w,y+.45*h])
    if (i % 21 === 0) glint(c, a, y, 2.7 + 2 * j, i === 21)
  }
}

function wake(c, x, y, w, h, t, color = pool) {
  for (let i = 0; i < 3; i++) {
    const a = (t * .38 + i / 3) % 1
    c.save()
    c.globalAlpha *= sin(PI * a) * .83
    c.lineWidth = .65 + 1.3 * (1 - a)
    c.strokeStyle = color
    c.beginPath()
    c.rect(-390, -2, 780, 109)
    c.clip()
    c.beginPath()
    for (const start of [0, .65, 2.05, 2.9, 3.7, 5.5]) {
      const f = .36 + .63 * a
      c.moveTo(x + w * f * cos(start), y + h * f * sin(start))
      c.ellipse(x, y, w * f, h * f, 0, start, start + .33 + .1 * cos(start + t))
    }
    c.stroke()
    c.restore()
  }
}

// A crest with separate blue shadow, translucent blades and light-catching tips.
function crest(c, x, y, dir, scale, t) {
  if (scale < .015) return
  place(c, x, y, 0, dir * scale, scale)
  paint(c,'M-79 9Q-31 6 -50 -21Q-24 1 -21 -35Q-18 -21 -15 -33Q-2 -16 10 -58Q7 -24 54 -78Q23 -26 47 -39Q37 -27 45 -29Q78 -55 103 -43Q77 -46 71 -22Q87 -35 116 -27Q98 -27 94 -16Q135 -24 137 -13Q119 -21 116 -6L201 6Q104 17 46 10Q-7 7 -79 9',wash(c,-64,12,'#e9fff3','#72dde5','#278fba','#194b79'))
  paint(c,'M-65 10Q-11 6 -16 -16Q-7 -3 14 -23L6 -7Q26 -33 38 -37Q20 -8 52 -19Q49 -8 88 -25Q79 -7 98 -7Q121 -6 148 4L74 3Q67 5 78 7L5 4Z','#166293b8')
  paint(c,'M-66 9Q-11 5 -32 -13Q-19 -2 -13 -8Q6 -15 11 -39Q8 -17 19 -28M26 -31Q54 -47 54 -78M42 -27Q82 -55 102 -43M80 -23Q98 -34 113 -27M104 -6Q114 -18 135 -13M-70 10L3 6L-5 4L59 5M92 6L172 5',null,'#cdfaea',2.3)
  const rand = random(613)
  for (let i = 0; i < 40; i++) {
    const x0 = rand(-53, 143)
    const y0 = -rand(1, 26) * (1 - Math.abs(x0 - 38) / 115)
    oval(c,i%3 ? frost : '#90e5ee', x0, y0 + 3 * sin(t * 2 + i), rand(1, 7), rand(.6, 2.1), -.22)
  }
  c.restore()
}

// Each bead follows a ballistic arc with a staggered launch. Fixed seeds
// keep the water coherent even when the animation skips frames.
function spray(c, x, dir, w, h, age, count, seed) {
  const rand = random(seed)
  for (let i = 0; i < count; i++) {
    const u = (age - rand(0, .25)) / rand(.59, 1)
    const dx = w * rand(-.2, 1)
    const dy = h * rand(.2, 1)
    const r = rand(.7, 3.4)
    if (u <= 0 || u >= 1) continue
    const a = x + dir * dx * u, b = -4 * dy * u * (1 - u)
    const angle = Math.atan2(4 * dy * (2 * u - 1), dir * dx)
    if (i % 9 === 0) glint(c, a, b, r * 2.5, true)
    else oval(c, i % 3 ? frost : pool, a, b, r * (1 + Math.abs(u - .5) * 5), r * .66, angle)
  }
}

function stars(c, points, t, k = 1) {
  line(c, '#ffdf9aa3', 1.25, points)
  for (let i = 0; i < points.length; i += 2) {
    const x = points[i], y = points[i+1]
    const sparkle = sin(t * 2 + x * .2)
    if (i % 4) oval(c, ivory, x, y, k * (2.2 + sparkle * .32))
    else glint(c, x, y, k * (6.5 + sparkle * 2), true)
  }
}

// The chart whale. Its rostrum, ventral folds, long scalloped flipper and
// paired flukes are drawn separately so the dive can finish tail-up.
function flukes(c, p, t) {
  const turn = ease(.57, .99, p)
  place(c, 231, -44, lerp(1.47, 1.06, turn) + .038 * sin(t * 2),
    .78 + .32 * turn, .88 + .13 * turn)
  for (const side of [-1, 1]) {
    place(c, 0, 0, side * .055 * sin(t + side), side, side > 0 ? 1 : .94)
    paint(c,'M-1 8Q23 7 53 -3C106 -20 132 -74 153 -104Q125 -78 94 -80L83 -76L74 -78Q62 -74 51 -76L42 -70Q28 -71 16 -64L8 -65L0 -52Z',
      wash(c,-96,7,'#89d1d5','#275985','#122853','#143655'),deep,2)
    paint(c,'M0 -46Q14 -66 35 -64L41 -67Q61 -66 83 -71Q105 -68 139 -90Q118 -65 103 -57L107 -63Q85 -43 51 -44L61 -51Q34 -46 17 -31L19 -38Z',
      wash(c,-86,-38,'#ffeac6','#abd9d5','#75a2b6'))
    paint(c,'M4 2C74 -20 117 -49 151 -103M5 -57Q31 -75 51 -74L66 -75L83 -77Q122 -73 151 -103',null,'#ccf0df',1.6)
    paint(c,'M12 -5Q92 -45 111 -68M35 -13Q85 -28 118 -70M62 -5L90 -29',null,'#64b0bf82',2)
    stars(c, [25,-23, 52,-37, 77,-31, 94,-48, 115,-52], t + side, .73)
    c.restore()
  }
  paint(c,'M-29 9Q-16 3 -37 -8L-1 -39L34 -9Q17 0 22 11Q-2 24 -29 9',wash(c,-34,14,'#305477','#17365a','#122944'))
  paint(c,'M-9 15Q3 1 0 -29Q8 -6 6 -4Q15 -10 20 -12L8 7Z','#6490aa68')
  c.restore()
}

function whaleBody(c, t, pattern = '') {
  c.save()
  const skin = paint(c,'M-294 -170C-293 -191 -211 -210 -173 -220Q-144 -229 -101 -231L-94 -235Q-84 -236 -77 -232C0 -235 77 -192 111 -166Q128 -154 148 -161Q153 -161 147 -154Q142 -143 149 -133Q196 -67 238 -57L246 -27Q202 -25 150 -45C81 -63 24 -54 -49 -68C-156 -77 -251 -99 -286 -139Q-301 -153 -294 -170Z',
    wash(c,-235,-29,'#68a4bd','#27547d','#10294f','#0b1c3b','#214668'),deep,2.5)
  c.clip(skin)
  // Scattered dry pigment, warm moonlit planes and cool reflected colour.
  paint(c,'M-300 -184Q-166 -255 -33 -230Q31 -225 101 -177Q33 -214 -17 -211L40 -194Q-34 -210 -84 -208L-129 -204L-103 -212Q-173 -188 -230 -190L-263 -174Z','#6e9fb380')
  paint(c,'M-242 -168Q-130 -201 -80 -189L-120 -181Q-34 -204 42 -178L6 -183Q75 -166 133 -114C-10 -169 -70 -143 -106 -142Z','#1435609e')
  paint(c,'M-38 -77C62 -96 86 -75 179 -63Q192 -53 239 -43L178 -55Q93 -69 84 -63L56 -63L-64 -48Z','#397a91')
  const rand = random(2503)
  for (let i = 0; i < 205; i++) {
    const x = rand(-279, 213), y = rand(-233,-53)
    oval(c, ['#bce8eb23','#09163359','#66bee639','#9bd9ed21'][i%4],
      x,y,rand(.5,5.3),rand(.6,2.9),.32 + x * .0025)
  }
  // Pale pleated throat, sweeping back from the lower jaw.
  c.save()
  const belly = paint(c,'M-310 -169Q-265 -136 -168 -142C-103 -143 -48 -93 93 -70L166 -44L-72 -31L-315 -99Z',
    wash(c,-161,-52,'#76b1bd','#f9e8c7','#c6e1d9','#62a4b7'))
  c.clip(belly)
  for (let i = 0; i < 12; i++) {
    const x = -300 + i * 7, y = -159 - i * .6
    c.beginPath()
    c.moveTo(x, y)
    c.bezierCurveTo(-265 + i*8, -106 - i*2.7, -153 + i*9,-92 - i*2.1, 86 + i*11,-54 - i*.22)
    c.lineWidth = 1.44 - .048*i
    c.strokeStyle = '#2d516b99'
    c.stroke()
  }
  for(let i=0;i<46;i++){
    const x = rand(-297,29), y = rand(-139,-65)
    oval(c, '#fff2c153', x, y, rand(.6, 4), rand(.6, 2.7), .4)
  }
  c.restore()
  paint(c,'M-301 -179Q-240 -131 -169 -149Q-148 -152 -121 -146Q-226 -121 -306 -157Z','#aacfc7')
  paint(c,'M-299 -174Q-231 -137 -167 -150Q-145 -156 -133 -151',null,deep,4)
  paint(c,'M-296 -170Q-249 -138 -185 -145',null,ivory,2.7)
  paint(c,'M-264 -197C-158 -240 -54 -239 40 -210Q84 -190 125 -156Q75 -191 37 -202Q-90 -250 -264 -197Z','#fadcb4ab')
  c.restore()
  paint(c,'M-291 -177Q-231 -218 -177 -218M-149 -226Q-123 -231 -99 -230L-92 -234L-77 -231C-7 -234 64 -204 109 -166M113 -164Q129 -155 147 -160',null,'#ffdda4',2.2)
  // Knuckles along the jaw, barnacles and blowhole.
  const dots = random(629)
  for (let j=0;j<3;j++) for (let i=0;i<8-j;i++) {
    const x = -286 + i*14 + j*9 + dots(-4,4)
    const y = -178 - 4.8*i + .51*i*i + j*8 - 9*Math.sqrt(i) + dots(-2.25,2.25)
    const r = dots(1.5,4.4)
    oval(c,'#183659a3',x,y,r+1,r*.73)
    oval(c,i%3===0?'#c3dbd1':'#6896ad',x,y-1.6,r,r*.56)
    oval(c,ivory,x-1,y-2.2,r*.46,.95)
    if(i%2===0) oval(c,'#8cbaa8',x+3,y+1,1.25)
  }
  for(let i=0;i<22;i++){
    const x = dots(-284,-208), u=x+282
    const y = -149 + u * .38 - u*u * .002 + dots(-4,4)
    oval(c, i%3?'#22507799':'#edd09c',x,y,dots(.6,3),dots(.5,1.7),.4)
  }
  paint(c,'M-103 -224Q-91 -234 -75 -225L-87 -227Z',deep)
  // Eye and ear crease in the shelter of the jaw.
  paint(c,'M-150 -158Q-133 -174 -110 -162Q-131 -165 -144 -153M-134 -144Q-118 -151 -103 -147Q-117 -146 -134 -139','#102443')
  oval(c, '#63869c',-134,-155,10,6,-.21)
  oval(c, deep,-134,-156,9.5,6,-.21)
  oval(c,'#f9c481',-135,-155,4.1)
  oval(c,deep,-136,-156,3)
  oval(c, ivory,-137,-157,1.55)
  if(pattern) {
    // The flying post office wears the five lights of its current crossing.
    const points = Array.from(pattern,(a,i)=>[-110+49*i,-189+(Number(a)-2)*10+i*i*2.98]).flat()
    stars(c,points,t,1.42)
  }else{
    stars(c,[-121,-189, -86,-198, -64,-181, -36,-186, -11,-171, 18,-181, 48,-151, 86,-137, 111,-108, 143,-91],t)
    stars(c,[-36,-186, -21,-210, 11,-205, 18,-181],t,.79)
  }
  for (let j=0;j<48;j++) {
    const x=dots(-148,111), y= -215 + (x+45)**2 * .0029 + dots(3, 50)
    oval(c,j%3?'#b8e6e9bb':honey,x,y,dots(.43,1.5))
  }
}

function flipper(c, a) {
  place(c,-65,-124,a)
  paint(c,'M-12 6Q-9 -10 12 -10C80 -4 126 67 197 75C182 90 147 97 109 85L98 85Q86 78 78 81L69 75L58 73L47 64L39 62L34 54L27 51L23 44Q4 29 -12 6',
    wash(c,-11,85,'#28537d','#102347','#2d597b','#9fded7'),deep,2.1)
  paint(c,'M-10 5Q-1 18 11 17L8 12Q28 27 42 33L39 27Q90 68 122 72L107 63Q157 87 191 77Q171 93 132 89L101 84L81 80L60 71L41 61L25 46L10 32Z',
    wash(c,11,85,'#7cb9bf','#fff2cc','#a4d8d6'))
  paint(c,'M12 -8Q51 -7 88 29Q58 11 27 9L38 13L-4 0Z','#377794')
  paint(c,'M18 36Q36 55 45 51L38 43Q83 86 114 78M135 87Q159 91 191 78',null,ivory,2)
  const rand=random(781)
  for(let i=0;i<28;i++){
    const x=rand(21,173)
    const y=58 + 21*sin((x-84)/46) + rand(-19,1)
    oval(c,i%3?'#163054a1':'#bce8dfbf',x,y,rand(1,4.6),rand(.7,2),.43)
  }
  c.restore()
}

// Free-swimming pose, centred on the back rather than the surface.
export function skyWhale(c,t,pattern) {
  place(c,0,150)
  place(c,-78,-101,.17+.14*cos(t*1.6),.93,.89)
  paint(c,'M-9 13Q42 53 161 97Q66 111 8 62L-18 31Z','#396680',deep,2)
  paint(c,'M16 55Q64 96 158 97Q90 117 15 66Z','#76b4b7')
  c.restore()
  whaleBody(c,t,pattern)
  flukes(c,.79+.17*sin(t*1.37),t)
  flipper(c,.12+.21*sin(t*1.62))
  c.restore()
}

function whale(c,p,t) {
  const rise = ease(.10,.62,p), dive = ease(.64,1,p)
  const x = lerp(95,-28,rise) - 5*dive
  const y = 371*(1-rise) + 139*dive + 2*sin(t*1.5)
  const tilt = .42*(1-rise) - 1.16*dive + .02*cos(t*2)
  const wakeX = 109 - 115*dive
  shimmer(c,t,35,303)
  wake(c,0,11,348,66,t)
  crest(c,-172,3,-1,sin(PI*rise)*.62,t)
  crest(c, 62,0,1,1.03*ease(.09,.43,p)*(1-.6*dive),t)
  spray(c,125,1,224,226,(p-.32)*1.65,58,177)
  spray(c,-121,-1,235,214,(p-.18)*1.57,38,124)
  horizon(c)
  place(c,x,y,tilt)
  place(c,-72,-115,.44 - .27*rise,.8,.85)
  paint(c,'M-9 13Q42 53 161 97Q66 111 8 62L-18 31Z','#396680',deep,2)
  paint(c,'M16 55Q64 96 158 97Q90 117 15 66Z','#76b4b7')
  c.restore()
  whaleBody(c,t)
  flukes(c,p,t)
  flipper(c,.23 + .11*cos(7*p) + .39*dive + .025*sin(t*2.4))
  c.restore()
  c.restore()
  // Threads of water shed from the lifted flukes, broken by the wind.
  if(dive > .42) {
    c.save()
    c.globalAlpha *= ease(.42,.95,dive)
    const drips=random(7016)
    for(let i=0;i<22;i++){
      const a=drips(-104,111), h=53+Math.abs(a)*.4
      const u=(t*.86+drips())%1, y0=-h*(1-u*u)
      oval(c,i%3?pool:ivory,a + 4*sin(u*3+i),y0,drips(.55,1.15),drips(1.5,6.3),-.09)
    }
    c.restore()
  }
  const crash = sin(PI*ease(.68,1,p))
  spray(c,-101,-1,266,229,(p-.67)*2.45 + .012*sin(t*1.6),56,470)
  spray(c,45,1,245,207,(p-.7)*2.6 + .013*cos(t*1.6),41,594)
  crest(c,wakeX-48,6,-1,(.44+.48*crash)*ease(.07,.35,p),t)
  crest(c,wakeX+29,7,1,(.84+.48*sin(p*5)**2)*ease(.12,.42,p),t+.6)
  wake(c,wakeX,9,212,28,t+.63,frost)
  wake(c,-147,5,178,27,t+.3)
}

// Lantern shoal. Faster scouts clear the wave before the larger silvers
// arrive. Their long lower tail lobes scull the water before they glide.
function sail(c, tilt, height, rear) {
  place(c, 12, -1, tilt, 1, height)
  paint(c,'M0 0C-7 -13 -27 -41 -80 -60Q-70 -52 -72 -47Q-65 -42 -66 -33L-55 -22L-53 -16Q-38 -5 -29 -6Q-22 -1 0 0',
    wash(c,-60,0,rear?'#d2fff3':'#fff6d4','#8cedf3cc','#64b9e399','#224c8499'),'#1e5375',1.6)
  paint(c,'M-1 0Q-29 -38 -79 -59M-3 -2L-70 -47M-6 -3L-65 -33M-6 -2L-54 -19M-7 -1L-42 -9',null,'#edffe4b8',1.3)
  paint(c,'M-13 -7C-37 -41 -64 -41 -80 -60L-72 -45L-65 -34Q-67 -45 -52 -34Z','#c4fdf74a')
  c.restore()
}

function silver(c, x, y, rotation, size, u, t) {
  place(c,x,y,rotation,size)
  const beat=sin(t*6 + x*.014)
  const flex=sin(u*18 + t*1.5)
  sail(c, -.06 + .13*beat, .86 + .14*cos(u*11), true)
  place(c,-55,4,.23*flex)
  paint(c,'M6 0Q-26 -9 -46 -17Q-42 -4 -26 3Q-43 16 -59 33Q-17 26 6 5Z',
    wash(c,-17,31,'#fffacb','#36a1c0','#74d8e0','#fff1bf'),deep,1.6)
  paint(c,'M-5 2L-40 -13M-5 3L-48 28M-7 5L-44 18', null, '#dbfff5',1)
  c.restore()
  paint(c,'M-10 -6Q-28 -21 -48 -18L-45 -10L-34 -6Z M-12 8Q-23 25 -57 22L-34 10',
    '#70ceda',deep,1.4)
  paint(c,'M-61 0Q-13 -21 25 -17Q48 -15 65 -2C57 12 27 19 6 17Q-24 15 -60 9Z',
    wash(c,-17,17,'#83e7ee','#155488','#59bbcc','#fff6c8','#f7bc95'),'#0b243e',1.55)
  paint(c,'M-55 0Q18 -26 54 -7Q22 -13 10 -7L17 -8Q-3 -2 -22 -3L-17 -5Q-26 -6 -55 0Z','#20548b')
  paint(c,'M-68 3Q-11 -4 35 -1M19 -16Q46 -13 62 -3',null,frost,1.7)
  paint(c,'M-60 6Q-17 2 17 5L4 6L28 7Q-26 10 -60 6','#b8feeb')
  paint(c,'M65 -2L54 1Q51 3 45 2M32 -10Q21 2 32 11',null,'#204965',1.5)
  oval(c,ivory,44,-5,6)
  oval(c,deep,44,-5,4.8)
  oval(c,'#ffcf6a',45,-4,2.5)
  oval(c,ivory,43,-6,1.55)
  for(let j=0;j<7;j++)oval(c, j%3 ? '#ecfff8' : honey,25-j*6,-7-.8*cos(j),1.6,1,.29)
  sail(c, -.25 + .075*beat, -.68 + .19*beat, false)
  glint(c,11,-1,5.3)
  c.restore()
}

// start x, landing x, apex, cast-off phase, flight length, scale
const school = [
  [89,306,223,.23,.84,.57],
  [-244,104,251,.15,.92,.54],
  [-296,-22,130,.36,.91,.87],
  [-87,228,87,.455,.68,.66],
  [-70,298,135,.17,.754,.97],
  [-193,210,177,.29,.87,1.19],
  [-270,-85,89,.56,.69,.5],
  [58,278,91,.56,.63,.57],
  [-294,17,178,.81,.53,.86],
  [-293,-153,82,.867,.53,.59],
  [-159,206,230,.76,.57,1.04],
  [-2,264,209,.724,.585,.66]
]

function shoal(c,p,t) {
  shimmer(c,t,0,302,'#a7fef0')
  for (const [i, [start, end, h, delay, duration, size]] of school.entries()) {
    const descent=i===2 ? .16 : i===0 || i===5 || i>=8 ? 0 : .36
    const u=(p-delay)/duration + descent * ease(.65,1,p)
    if(u<-.17 || u>1.18)continue
    c.save()
    c.globalAlpha *= ease(-.17,-.01,u)*(1-ease(1.02,1.18,u))
    const span=end-start
    const drift=sin(t*2.2+i)
    const x=start+u*span
    const y=-4*h*u*(1-u) + 2*drift
    const rise = sin(PI*clamp(.25+u*1.55))
    if(rise>.01) {
      wake(c,start,3,77*size,23*size,t+i)
      crest(c,start,0,-1,rise*.32*size,t+i)
      spray(c,start,-1,Math.min(90,340+start),h*.44,u*2+.26,14,123+i)
    }
    if(u>.65) {
      const f=sin(PI*clamp((u-.65)/.66))
      wake(c,end,6,87*size,22*size,t+i)
      crest(c,end,5,1,f*.35*size,t+i)
      spray(c,end,1,72,h*.34,u*2.5-2.1,22,134+i)
    }
    horizon(c)
    const rand=random(431+i)
    for(let j=0;j<28;j++){
      const k=u-rand(.11,.44)
      const a=start+k*span + rand(-12,12)
      const b=-4*h*k*(1-k) + rand(-16,16) + drift*2
      if(k<=0 || k>=1)continue
      if(j%5===0) glint(c,a,b,rand(4,8)*size,j===7)
      else oval(c,j%5?frost:honey,a,b,rand(.55,2)*size)
    }
    if(u>-.17 && u<1.18) {
      const tilt=.75*Math.atan2(4*h*(2*u-1),span) + drift*.026
      halo(c,x,y,91*size,teal,.24,.65)
      silver(c,x,y,tilt,size,u,t)
    }
    c.restore()
    c.restore()
  }
}

// Moon lily. The sepals peel back before the inner petals and stamens.
function pad(c, x, y, scale, yaw, t) {
  place(c,x,y + 2*sin(t+x), yaw, scale, Math.abs(scale)*.305)
  oval(c,'#0819299c',0,12,109,81)
  paint(c,'M-100 10C-104 -44 -58 -91 9 -84Q69 -83 94 -36Q109 -6 94 19L90 17C81 47 56 63 47 66L5 5L23 76Q-29 82 -71 53L-80 41L-84 42Q-98 24 -100 10',
    wash(c,-84,78,'#87baa4','#377a7b','#16475c','#0f334a'),'#09243a',3.8)
  for(let i=0;i<14;i++){
    const a=-PI+i*.43
    if(a>.94&&a<1.34)continue
    const dx=cos(a)*86, dy=sin(a)*62
    line(c,'#a4dbad79',1.7,[0,2,.45*dx,dy*.6,dx,dy])
    line(c,'#a4dbad52',1.2,[.65*dx,dy*.75,dx-10*sin(a),dy+8*cos(a)])
  }
  paint(c,'M-98 -13C-71 -107 61 -96 88 -43M-81 -25Q-69 -41 -51 -51M21 72L0 0L46 65',null,'#c5e6b8',3.1)
  const beads = scale>0 ? [[-49,16,7],[-38,22,3],[34,-26,4]] : [[-56,-18,4],[17,-51,2],[59,2,7],[71,-13,3]]
  for(const [x0,y0,r] of beads) {
    oval(c,'#0b324a',x0,y0+4,r*1.2,r*2)
    oval(c,'#8adcd3',x0,y0,r,r*1.95)
    oval(c,ivory,x0-r*.37,y0-r,r*.52,r*.9)
  }
  c.restore()
}

function petal(c, angle, length, width, rank, flip) {
  place(c,0,0,angle,flip*width, length)
  const palette=[
    ['#fff6da','#f5b2b4','#ae6184','#3c3d66'],
    ['#fffcef','#ffeab6','#ea8d92','#59386e'],
    ['#fff0b3','#ffe9c9','#ffbb95','#ae6089'],
    ['#ffedcc','#ffb6a4','#ae577e','#464170']
  ][rank]
  paint(c,'M0 0C-55 -46 -45 -110 -23 -141Q-3 -166 2 -196Q5 -178 24 -148C67 -94 35 -29 0 0',
    wash(c,-196,0,...palette), '#ffdabbce',1.25)
  paint(c,'M1 -3C-15 -98 -7 -147 2 -195Q-6 -170 -24 -138Q-57 -67 1 -3',
    wash(c,-184,0,'#fffde296','#fff6d249','#6d39732a'))
  paint(c,'M1 -7Q23 -76 12 -127L18 -92Q23 -130 8 -174C47 -113 49 -60 1 -7', '#ab4f861f')
  paint(c,'M-1 -2Q-32 -91 3 -185M-3 -7Q-42 -85 -21 -133M9 -15Q39 -91 16 -151',null,'#fff4cd7a',1.25)
  paint(c,'M-34 -109Q-30 -128 -15 -151Q-1 -177 2 -195M11 -170L27 -142',null,'#fffce6',2.1)
  c.restore()
}

function fireflies(c,p,t) {
  const rand=random(3675)
  for(let i=0;i<24;i++){
    const a=rand(0,TAU), rate=rand(.5,1.4)
    const d=rand(.55,1) * (.32 + .68*ease(.12,.71,p))
    const x=323*d*cos(a)+16*cos(t*rate+i)
    const y=-36 - d*234*Math.abs(sin(a)) + 10*sin(t*rate*1.42+a)
    const pulse=.5+.5*cos(3.7*t+i*5)
    const r=rand(1.4,3.7)*(.5+.72*pulse)
    halo(c,x,y,r*8,amber,.83)
    if(i%3===0) {
      const wing=sin(t*15+i)*.52
      oval(c,'#fff5bdab',x-3,y-4,4,1.8,.8+wing)
      oval(c,'#fff5bdab',x+3,y-4,4,1.8,-.8-wing)
    }
    oval(c,honey,x,y,r)
    oval(c,'#fffdd6',x,y-1,r*.7)
  }
}

function lily(c,p,t) {
  const lift=ease(.05,.36,p)
  const opening=ease(.17,.66,p)
  const breath=sin(t*1.57)
  shimmer(c,t,0,281,'#ffcf97')
  wake(c,0,9,343,53,t)
  halo(c,0,5,267,'251,144,154',.42,.23)
  for (const side of [-1,1]) {
    pad(c,side*(120+75*opening),-6+side*4,(1+.11*side)*side,-side*.06,t)
    pad(c,side*(145+123*opening),19+side*6,(.67-.076*side)*side,side*.22,t)
  }
  halo(c,0,-104,218,'255,167,118',.17+.42*opening)
  horizon(c)
  place(c,0,166*(1-lift)+3+1.6*breath,.018*sin(t*.87))
  // Offset each ring by half a petal, with a different opening at the base.
  for (let rank=0;rank<2;rank++) {
    const extent=rank===0 ? 5 : 4
    for(let j=-extent;j<=extent;j++) {
      const u=j/extent
      const side=j<0 ? -1 : 1
      const aim=rank===0 ? 1.32 : 1.14
      const a=ease(.21+.085*rank-.064*Math.abs(u),.65+.053*rank-.04*Math.abs(u),p)
      const angle=u*(.16+(aim-.16)*a)+.013*sin(t+j*.9)
      const length=(rank===0 ? 1.13 : .88) * (.82+.18*a) * (1+.049*sin(7*j+rank))
      petal(c,angle,length,1.14-.24*rank,rank,side)
    }
  }
  // Warm anthers open in groups at unequal heights.
  halo(c,0,-92,129,'255,162,47',.81*opening)
  c.save()
  c.globalAlpha *= ease(.32,.55,p)
  const rand=random(382)
  for(let i=0;i<32;i++){
    const x=rand(-73,73)*opening
    const y=-43-rand(38,97)*opening+Math.abs(x)*.34+1.6*sin(1.7*t+i)
    c.beginPath()
    c.moveTo(x*.25,-23)
    c.quadraticCurveTo(x*.55,y*.9,x,y)
    c.strokeStyle = i%2 ? '#fdab3d' : '#ffe570'
    c.lineWidth = 2.8
    c.stroke()
    oval(c, '#e8752f',x,y,3.7,7,x*.009)
    oval(c, honey,x-.7,y-1,3,5,x*.009)
    oval(c, ivory,x-1.5,y-3,1.6,2.6)
  }
  c.restore()
  halo(c,1,-88,91,'255,208,70',.71*opening)
  for(const side of [-1,1]) {
    for(let k=0;k<3;k++){
      const spread=ease(.15+k*.048,.52+k*.065,p)
      const up=side*(.24 + (1.09-k*.28)*spread)
      petal(c,up,.89-k*.15-.19*k*spread*.35,1.16 - k*.08,k===0?3:2,side)
    }
  }
  petal(c,.05*cos(t),.78-.51*opening,.85,3,1)
  c.restore()
  c.restore()
  // Front leaves overlap the flower's waterline.
  pad(c,-104,18,.86,.12,t)
  pad(c,78,26,-.89,-.09,t)
  c.save()
  c.globalAlpha *= lift
  paint(c,'M-95 2Q-36 3 -7 14Q19 12 75 1Q40 -5 0 4Q-30 1 -95 2Z',wash(c,-1,15,'#bc7690','#45365a'))
  paint(c,'M-91 2Q-49 6 -8 3M-28 12L29 12M4 6Q27 3 59 2',null,'#ffd69b',1.75)
  halo(c,1,14,116,'255,177,115',.58,.18)
  c.restore()
  wake(c,5,27,233,32,t+1,ivory)
  fireflies(c,p,t)
  c.save()
  c.globalAlpha *= opening
  for(let j=0;j<23;j++){
    const a=(t*.16+j*.346)%1
    const x=46*sin(36*j)+26*sin(6*a+j)
    c.globalAlpha *= .98
    const y=-67-181*a
    if(j%6===0)glint(c,x,y,8*sin(PI*a),true)
    else oval(c,honey,x,y,2*sin(PI*a))
  }
  c.restore()
}

// Two swallows lift one length of blue satin. Their beaks meet above
// the knot, then part along the moving outer folds as the loops tighten.
function swallow(c, t) {
  const wingBeat = sin(8.2*t + .44*sin(t*4))
  place(c,46,-8,-.37+.18*wingBeat,.82,.60 + .215*cos(t*8.2))
  paint(c,'M3 7Q-12 -38 55 -94Q25 -38 45 -17L27 1L19 -4L18 2Z',
    wash(c,-91,3,'#cbdade','#435785','#0a2040'),deep,2)
  paint(c,'M-3 -3Q-6 -51 55 -94Q12 -53 9 -17Z','#679bb4')
  c.restore()
  place(c,72,1,.105*sin(t*3))
  paint(c,'M-13 -8Q9 -4 76 -31Q53 -14 27 -1Q54 10 79 39Q33 10 -12 9Z',
    wash(c,-28,18,'#5586a3','#142c54','#12223b'),deep,1.5)
  paint(c,'M2 -1L42 -13L21 -1L38 11L12 5Z','#bbdad3')
  paint(c,'M25 -10L76 -31M20 9Q52 17 79 39',null,'#9ddbdc',1.2)
  c.restore()
  paint(c,'M1 0L13 -6Q21 -27 39 -18Q60 -10 81 -7L87 7Q70 10 56 18Q34 29 17 5Z',
    wash(c,-21,23,'#3a6892','#0e2345','#152848','#b15b46'),deep,1.8)
  paint(c,'M24 8Q41 -2 54 0L82 6Q74 7 52 18Q34 25 24 8Z',
    wash(c,3,23,'#faab67','#fff1c6','#ffdeb0'))
  paint(c,'M12 -5Q21 -14 29 -12L25 -9L15 -3L29 -3Q23 1 33 4L23 7L17 4Z','#ed7b4c')
  paint(c,'M0 0L15 -4L19 0Z',honey)
  paint(c,'M14 -8Q22 -21 36 -18M33 -4L41 -7M64 12L75 7',null,ivory,1.3)
  oval(c,honey,28,-6,3.3)
  oval(c,deep,28,-6,2.8)
  oval(c,ivory,27,-6,1.3)
  place(c,46,-1,.36*wingBeat,1,.515+.435*cos(8.2*t+.29))
  paint(c,'M-5 5Q-4 -30 22 -44Q39 -55 87 -76C68 -57 51 -29 51 -17L42 -13L44 -10L33 -7L31 -3L17 0Q8 6 -5 5',
    wash(c,-77,6,'#4d799d','#182f59','#112647','#274977'),deep,1.8)
  paint(c,'M-1 -5Q5 -35 32 -44L82 -73L57 -52L62 -53L20 -26L23 -27Z','#3d638b')
  paint(c,'M10 -9L65 -54M14 -6L54 -38M24 -6L49 -24',null,'#5782a5',1.7)
  paint(c,'M-4 -3Q-2 -30 24 -45L87 -76',null,'#b2e6e8',2.2)
  c.restore()
}

function streamer(c,t,loose,side) {
  const roll = sin(3*t + .6*side)
  // Three folds rotate successively. The loose cut end lags the knot.
  place(c,0,0,loose*.41+.057*roll)
  paint(c,'M-6 2C23 19 32 111 93 102Q116 98 130 75L118 46Q73 70 45 20L14 -15Z',
    wash(c,3,101,'#142149','#336fc0','#58c9eb','#1b4e9b'),deep,2.3)
  paint(c,'M10 13C26 45 46 105 92 101M27 -4Q70 72 108 56',null,'#b6f5ff',2)
  paint(c,'M37 38L62 62Q96 84 118 48L107 84L80 98Q74 72 37 38','#103a7f99')
  place(c,95,77,-.105*cos(t*2.7+side))
  paint(c,'M-22 23Q-10 34 9 22Q46 -3 49 -13Q54 -32 26 -28Q-2 -18 -22 23',
    wash(c,-22,28,'#122148','#234e96','#286baf'),deep,1.7)
  paint(c,'M-18 23Q-8 -9 20 -25Q62 -50 113 -8L88 1L105 27Q75 17 48 15Q15 11 -18 23',
    wash(c,-33,24,'#8ddfff','#3f9ce2','#194996','#142757'),deep,2)
  paint(c,'M-15 19Q29 -58 111 -8M-8 18Q35 -9 99 23',null,'#a6e6ed',1.45)
  paint(c,'M3 2Q51 -39 92 -9Q55 -20 25 -3L32 -9Z','#bbfbf861')
  for(let j=0;j<8;j++)oval(c,honey,j*9+16,9*sin(j*.4-3)-4,.96)
  c.restore()
  c.restore()
}

function loop(c,t,width,side) {
  place(c,0,0,.053*cos(t+side),width,.64+.36*width)
  paint(c,'M4 5Q126 -6 152 -54Q193 5 137 28Q102 44 5 13Z',
    wash(c,-35,35,'#061932','#132c65','#235393','#4596da'),deep,2.4)
  paint(c,'M22 11Q121 26 154 -15Q154 -1 141 9L148 7Q132 29 67 21Z','#0e2245')
  paint(c,'M10 10Q91 33 121 25Q149 19 160 2',null,'#a0d7ec',1.8)
  paint(c,'M6 -18C40 -31 96 -84 132 -70Q165 -65 164 -12C148 -45 81 6 8 15Z',
    wash(c,-71,17,'#82d9f6','#378fdf','#286cca','#173a8e'),deep,2.2)
  paint(c,'M18 -6Q85 -62 128 -63Q101 -54 86 -36L102 -38Q64 -31 40 -14L76 -25Q49 -3 24 -2Z','#b1eeff61')
  paint(c,'M98 -54Q120 -73 141 -63L157 -35Q132 -54 129 -28L106 -24Z','#85d9f582')
  paint(c,'M19 -19C67 -48 98 -79 136 -67M23 9Q107 -20 127 -22Q156 -30 163 -13',null,'#ccf6ef',2.1)
  paint(c,'M30 -21Q79 -45 93 -54M87 -15L123 -26',null,honey,1.5)
  for(let i=0;i<11;i++) oval(c,honey,25+10*i,-13-i*3.6+2*cos(i*.64),1.2,.92)
  star(c,108,-43,7,ivory)
  c.restore()
}

function bow(c,p,t) {
  const rise = ease(.03,.39,p)
  const weave = ease(.28,.61,p)
  const pull = sin(PI*ease(.52,.81,p))
  const y = 108 - 234*rise + 4*sin(t*1.6) + 6*pull
  shimmer(c,t,0,241,'#79bffd')
  wake(c,8,11,316,48,t)
  for(const side of [-1,1]) {
    spray(c,side*126,side,156,129,(p-.12)*1.6,36,side+412)
    crest(c,side*126,0,side,.52*sin(PI*ease(.08,.69,p)),t+side)
  }
  horizon(c)
  place(c,5*sin(.92*t),y,.04*sin(t*1.8))
  halo(c,0,0,218,'51,175,244',.37,.6)
  for(const side of [-1,1]){
    const tilt = side*.069 + .043*sin(t*1.5+side)
    place(c,0,0,tilt*side,side,1)
    const width = .20+weave*.77+pull*.10+.02*sin(t*1.8+side)
    const approach = 1-ease(.06,.30,p)
    streamer(c,t+side,1-weave,side)
    loop(c,t,width,side)
    const reach = width*128+approach*142
    const h = -(.64+.36*width)*69-approach*38
    if (approach>0) {
      // Slack rises out of the water and is drawn through the first fold.
      c.save()
      c.globalAlpha *= smooth(approach*5)
      c.beginPath()
      c.moveTo(0,9)
      c.bezierCurveTo(74,99+23*sin(t),reach-8,66+side*16,reach,h)
      for(const [ink,w] of [[deep,17],['#2783c9',14],['#72cefb',5],[ivory,1.5]]){
        c.strokeStyle = ink
        c.lineWidth = w
        c.stroke()
      }
      c.restore()
    }
    const trail=random(838+side)
    for(let j=0;j<23;j++){
      const u=trail()
      const x=reach*u+trail(-8,8)
      const y=h*u-71*sin(u*PI)+trail(-10,10)+7*cos(t*2+j)
      if(j%9===0)glint(c,x,y,4+sin(t+j)*2,true)
      else oval(c,j%3?ivory:pool,x,y,trail(.5,1.6))
    }
    place(c,reach,h,.10*sin(t*2+side)+side*.076+.121, side===1 ? .85 : .90, .77)
    swallow(c,t+side*.47)
    c.restore()
    c.restore()
  }
  // The last tuck carries a tiny gilded mail charm.
  place(c,0,0,.04*cos(t),.25+.75*weave)
  line(c,honey,2,[0,9,5*sin(t),42])
  paint(c,'M-17 -21Q3 -26 21 -18Q16 2 22 19Q6 25 -17 20Q-24 -3 -17 -21',
    wash(c,-21,22,'#9ce9f2','#288fed','#194796'),deep,2)
  paint(c,'M-13 -19Q-18 -2 -13 16M13 -17L15 19',null,honey,1.8)
  glint(c,0,-1,13,true)
  place(c,6*sin(t),48,.14*sin(t))
  paint(c,'M-15 -9L14 -9L14 9L-15 9Z',ivory,'#8b5135',1.3)
  paint(c,'M-15 -9L0 2L14 -9M-15 9L-4 0M14 9L4 0',null,'#a36d42',1.4)
  oval(c,'#c54f34',0,1,3.3)
  c.restore()
  c.restore()
  c.restore()
  c.restore()
}

export function encounter(c, kind, phase, time) {
  const p = clamp(phase)
  if (p <= 0 || !discoveries.includes(kind)) return
  c.save()
  c.lineJoin = c.lineCap = 'round'
  c.beginPath()
  c.rect(-385, -300, 770, 408)
  c.clip()
  c.globalAlpha *= ease(0, .22, p)
  if (kind === 'whale') whale(c, p, time)
  if (kind === 'shoal') shoal(c, p, time)
  if (kind === 'lily') lily(c, p, time)
  if (kind === 'bow') bow(c, p, time)
  c.restore()
}
