// Fig - The Harbor Post
import { clamp, lerp, smooth, oval, path, star, wash } from '../ink.js'

const black = '#061021', fur = '#58505a', sky = '#8c8082', glint = '#d5cabc'
const cream = '#ffebbf', warm = '#b39577', gold = '#ffb241', red = '#ef4826'
const rust = '#9b2330', white = '#fff9dc'

// Each row is time, then hip, shoulder, head and tilt. All coordinates are
// relative to the seat. Leave translation through the air to the boat.
const sit = [-8,-21, 1,-48, 5,-87,-.045]
const spine = [
  [0,...sit],
  [.12, -12,-18, 4,-32, 11,-68,.09],
  [.21, -7,-27, 6,-58, 17,-94,-.17],
  [.29, -19,-40, 10,-64, 28,-92,-.19],
  [.49, -27,-54, 8,-62, 29,-81,-.065],
  [.64, -26,-57, 8,-51, 29,-68,.085],
  [.71, -22,-50, 7,-43, 29,-61,.14],
  [.78, -11,-32, 6,-39, 18,-68,.16],
  [.82, -10,-18, 5,-31, 13,-65,.12],
  [.91, -8,-21, 0,-49, 4,-89,-.065],
  [1,...sit]
]
const feet = [-19,-6, 21,-6, 0,-6]
const toes = [
  [0,...feet], [.13,...feet],
  [.21, -19,-6, 37,-31, 26,-23],
  [.29, -44,-20, 59,-32, 50,-45],
  [.49, -56,-30, 55,-30, 70,-43],
  [.64, -55,-35, 48,-20, 65,-28],
  [.71, -37,-30, 39,-13, 57,-17],
  [.78, -16,-19, 21,-6, 8,-10],
  [.805,...feet], [1,...feet]
]

/** @param {number} t @param {number[][]} keys */
function joints(t, keys) {
  let i = 0
  while (i < keys.length - 2 && t > keys[i + 1][0]) i++
  const a = keys[i], b = keys[i + 1], dt = b[0] - a[0], u = (t - a[0]) / dt
  // A monotonic cubic keeps planted toes flat between equal keys.
  return a.slice(1).map((v,k) => {
    const j = k + 1, d = (b[j] - v) / dt
    const l = keys[i - 1], r = keys[i + 2]
    const m = l ? (v - l[j]) / (a[0] - l[0]) : 0
    const n = r ? (r[j] - b[j]) / (r[0] - b[0]) : 0
    return lerp(v,b[j],smooth(u)) + dt * u * (1-u) * (
      (m*d > 0 ? 2*m*d/(m+d) : 0) * (1-u) - (n*d > 0 ? 2*n*d/(n+d) : 0) * u)
  })
}

/** @param {CanvasRenderingContext2D} c @param {number} t Seconds
 * @param {number} pose One jump, 0..1. Hold at either end for idle. */
export function postcat(c, t, pose) {
  const p = clamp(pose)
  const [hx,hy,sx,sy,x,y,tilt] = joints(p,spine)
  const [bx,by,fx,fy,wx,wy] = joints(p,toes)
  const air = smooth((p-.14)/.19) * smooth((.81-p)/.14)
  const crouch = Math.max(0,1-Math.abs(p-.12)/.12,1-Math.abs(p-.82)/.075)
  const idle = 1-smooth(p/.12)*smooth((1-p)/.12)
  const breath = Math.sin(2.44*t)*idle, wave = Math.sin(t*1.76)
  const angle = Math.atan2(sx-hx,hy-sy)
  const length = Math.hypot(sx-hx,sy-hy)
  /** @param {string} d @param {string|CanvasGradient} [fill] @param {string} [edge] */
  const cut = (d,fill,edge,w=1) => path(c,d,fill,edge,w)

  c.save()
  c.lineJoin = c.lineCap = 'round'
  // A hooked tip unfurls a beat after launch. Keep it low under the scarf.
  const [lo,mid,tx,ty,bend] = joints(p,[
    [0,-8,-18,-66,-41,-8], [.13,-8,-18,-69,-59,-9],
    [.25,-18,-21,-74,-33,2], [.38,-40,-34,-75,-36,2],
    [.48,-55,-47,-74,-35,-3], [.56,-56,-54,-74,-64,-1], [.66,-60,-71,-67,-101,-3],
    [.78,-42,-63,-58,-92,-12], [.95,-10,-22,-73,-39,-3],
    [1,-8,-18,-66,-41,-8]
  ])
  const tip = tx+(1-air)*wave*3.5, wag = ty+Math.sin(2.1*t)*4
  const flex = smooth((p-.25)/.16)*smooth((.56-p)/.09)
  const tail = `M${hx} ${hy} C${hx-20} ${lo+2} -55 ${lo+5} -65 ${mid}
    S${tip+bend} ${wag-5+8*flex} ${tip} ${wag}`
  cut(tail,undefined,black,15)
  c.save()
  c.translate(0,-2)
  cut(tail,undefined,fur,10)
  c.translate(0,-1.4)
  c.setLineDash([7,6])
  cut(tail,undefined,sky,6)
  c.setLineDash([])
  c.translate(0,-1.5)
  cut(tail,undefined,glint,1.8)
  c.restore()

  /** @param {number} ax @param {number} ay @param {number} px
   * @param {number} py @param {number} bow */
  function leg(ax,ay,px,py,bow,near=false) {
    const dx = px-ax, dy = py-ay
    const d = Math.max(1,Math.hypot(dx,dy))
    const knee = `M${ax} ${ay} Q${ax+dx*.54+dy*bow/d} ${ay+dy*.54-dx*bow/d} ${px} ${py-1.8}`
    cut(knee,undefined,black,15)
    cut(knee,undefined,fur,11)
    if (near) cut(knee,undefined,sky,2.4)
    c.save()
    oval(c,black,px+1,py,9.6,6.2)
    c.translate(px,py)
    c.rotate(-Math.atan2(dx,dy)*.76)
    if (near) cut('M-6 0L-6 -11L-3 -10L-2 -13L3 -10L5 -12L6 0Z',sky)
    c.restore()
    oval(c,fur,px+1,py-.5,8,5)
    oval(c,near?warm:sky,px+1,py-1.3,7.7,4)
    c.save()
    c.translate(px,py)
    cut('M-2 4Q-3 1 -1 -2L-.5 4M4 4Q3 1 4 -2L5.5 4',black)
    cut('M-5-3Q-2-6 2-5L-2-3L-1-4L-4-2',near?cream:glint)
    c.restore()
  }

  // The far foot unweights first and folds toward the belly.
  const [kx,ky] = joints(p,[[0,8,-6],[.18,8,-6],[.21,6,-9],[.29,-24,-14],
    [.49,-34,-25],[.64,-35,-30],[.71,-19,-26],[.78,1,-19],[.805,8,-6],[1,8,-6]])
  leg(hx+3,hy,kx,ky,10)
  leg(hx-9,hy-1,bx,by,-6)
  leg(sx+11,sy,fx,fy,-5)

  // The thorax turns about the hip while the near leg moves independently.
  c.save()
  c.translate(hx,hy)
  c.rotate(angle)
  c.scale(1,length/32)
  cut('M-16 3C-26-11-27-37-9-49Q5-60 19-45C31-36 27-15 14 3Q-4 20-16 3',black,black,3)
  cut('M-19-4Q-30-51-1-49L-4-43L2-45Q-15-34-16-6L-18-15Z',fur)
  cut('M-19-34Q-28-14-15-5L-17-14L-19-9M-15-32L-21-17L-20-28',sky)
  cut('M-3-44Q3-31 7-23L8-27L14-9L16-13L19-11Q30-25 22-46Z',warm)
  cut('M-3-38L10-32L9-36L16-31L24-36Q28-27 19-14L18-20L15-14L11-26L9-23Z',cream)
  cut('M14-32L19-27L23-34L21-24L19-26L18-21Z',white)
  c.restore()

  c.save()
  c.translate(hx-8+air*3,hy+2-air)
  c.rotate(-.44*air)
  cut('M-19 6Q-23-10-13-15Q9-26 15-2Q18 13 2 15L-8 15Q-16 14-19 6',black,black,2)
  cut('M-18 5Q-22-17-5-15Q11-15 12-4L8-8L10-1Q-1-6-3 9L-5 6L-10 12Q-17 10-18 5',fur)
  cut('M-18 3Q-21-17-3-15L-9-12L-1-12L-13-7L-5-9L-14-4L-10-5L-16 2L-16-2Z',sky)
  cut('M-18-1Q-17-13-8-13Q-15-10-18-1M-14-4L-7-9L-12-7',glint)
  cut('M-14 2L-10-2L-10 0L-13 3M-13 5L-9 1L-10 4M-12 8L-8 4L-9 6M5-8L11-5L9-8L5-9',sky)
  c.restore()
  leg(sx-6,sy+5,wx,wy,-7+air*18,true)
  c.save()
  c.translate(sx-6,sy+4)
  c.rotate(-Math.atan2(wx-sx+6,wy-sy-4))
  cut('M-7 0Q-12 8-8 16L-7 12L-4 18L-5 10L-2 15L-2 9L2 11L6 1Z',fur)
  cut('M-8 10Q-12-1-2 1L-7 3L-3 4L-7 6L-3 6L-6 10L-7 6M-8 11L-5 16L-6 12M-2 7L-2 11L0 10Z',sky)
  cut('M-8 4Q-7 1-2 1L-6 3L-5 3L-8 6Z',glint)
  c.restore()

  // Kerchief streamer. Its tip lags takeoff and floats up on landing.
  const [wind] = joints(p,[[0,5],[.12,-4],[.26,20],[.48,-2],[.65,-3],[.8,-15],[.94,10],[1,5]])
  const nx = x-3-air*13, ny = y+26-7*air-breath
  const left = nx-20, h = ny-air*13
  const tipX = -60-air*13+wave*2
  const tipY = h+wind+Math.sin(t*3.5)*4
  const fold = (left+tipX)/2
  cut(`M${left+5} ${h} Q${fold} ${h-20} ${tipX} ${tipY-7}
    l10 5 -7 10 Q${fold} ${h-4} ${left} ${h+6}Z`,rust,black,2)
  cut(`M${left} ${h} C${fold} ${h+10} ${fold} ${tipY-7} ${tipX-2} ${tipY+3}
    l10 4 -4 11 C${fold} ${tipY+10} ${fold} ${h+19} ${left+4} ${h+6}Z`,red,black,2)
  cut(`M${left} ${h+2} C${fold} ${h+12} ${fold} ${tipY-3} ${tipX+2} ${tipY+3}
    Q${fold} ${tipY-7} ${left} ${h+2}`,'#ff9b53')
  c.save()
  c.translate(tipX,tipY)
  c.rotate(-.012*wind)
  cut('M14 5L10 11L12 7M17 5L13 11L15 7M20 5L16 11L18 7M23 5L19 11L21 7',rust)
  c.restore()
  c.save()
  c.translate(nx,ny)
  c.rotate(air*.66-.095)
  cut('M-25-10Q0-4 22-12Q28-8 23 2Q13 11-5 10Q-25 9-25-10',rust,black,2)
  cut('M-23-10Q-1-4 23-11L24-6L18-2L24-4Q14 8-8 7Q-22 6-23-10',red)
  cut('M-17 0Q1 4 20-5Q5 6-17 0M-14 4L-4 6L-11 6','#ff9151')
  cut('M-16-7L-12 0L-19 9Q-31 6-28-4L-23-9Z',red,black,1.8)
  cut('M-27 1L-23 4L-21 0L-18 3L-14-1L-19 8Z',rust)
  oval(c,black,-17,2,5.8)
  oval(c,gold,-17,2,4.3)
  star(c,-17,2,4,white)
  c.restore()

  // Gold-green eyes look ahead of the leap. A short blink is reserved for idle.
  c.translate(x,y-breath*1.4)
  c.rotate(tilt+breath*.018)
  const tw = smooth(1-Math.abs((t%6.3)-2.4)/.18)*idle
  for (const side of [-1,1]) {
    c.save()
    c.scale(side,1)
    c.translate(22,-17)
    c.rotate(side>0 ? .17*air : .32*air-.24*tw)
    cut('M-16-3Q-10-12 8-21Q12-23 12-17Q13 2 9 11Z',black,cream,1.2)
    cut('M-10-4L8-17L5 5Z',rust)
    cut('M-6-4L8-17L4-5L3-11L0-4L0-8Z','#f4774c')
    cut('M-7-6L7-17L-2-7L4-11L0-5L1-9Z',gold)
    cut('M7-7L9-16L9-5L7 1Z',sky)
    c.restore()
  }
  cut('M-32-11Q-21-27-9-25L-12-28L1-25L-2-28L9-25Q28-25 34-8Q36-6 37 1L40 0L36 9L39 8Q32 26 1 26Q-21 26-36 15L-33 15L-40 5L-36 6Q-36-4-32-11Z',
    wash(c,-26,6,sky,fur,'#433b45'),black,1.7)
  cut('M-32-13Q-20-28-6-24L-16-22L-4-22L-16-19L-7-17L-19-15L-26-13L-23-16Z',sky)
  cut('M-28-17Q-19-25-11-24L-22-20L-16-21L-25-17M-13-19L-6-21L-9-19M-34-1L-24-3L-29-4L-23-6L-30-5Z',glint)
  cut('M-35 3L-28 2L-32 5L-23 2L-28 6L-21 4L-19 9L-26 11L-19 12L-9 16L-19 16L-27 13L-22 18L-31 13L-34 8L-33 11L-37 7L-31 9Z',fur)
  cut('M-28-15L-23-17L-27-17L-19-20M-28-13L-25-15L-22-15',glint)
  cut('M-31-9L-19-7L-24-10L-17-10L-26-13M-37 4L-27 1L-35 6M-35 9L-22 6L-32 10M-30 12L-24 12L-25 14M32-10L27-9L30-12M34-6L30-5L33 0L34-4M32 7L31 4L36 3',sky)
  cut('M-37 6L-31 14L-34 10L-30 12L-32 8M35-2L36 4L38 2L34 9L33 5',gold)
  cut('M0-18L5-13L12-17L8-10L12-4L7 5L4 3L1-6L3-4Z',fur)

  cut('M-13-24L-6-17L-3-22L1-12L5-24L9-14L16-24L10-9L5-14L0-7L-4-13L-6-10M-30-12L-20-4L-34-7M-36-4L-21 1L-37 0M-36 3L-15 8L-33 8M29-9L34-12L35-7M29 5L37 0L35 6M24 11L36 8L32 13','#2c2633')
  cut('M-15 11L-3 8L15 8L29 10L19 16L22 16L13 21L10 20L6 24L0 21L-6 21L-11 16L-17 15Z','#d7c4a3')
  const blink = smooth(1-Math.abs((t%4.7)-3.78)/.136)*idle
  for (const [ex,r] of [[-9,1],[21,.89]]) {
    c.save()
    c.translate(ex,-1)
    c.scale(r,r)
    cut('M-13-6Q-2-19 11-10Q18 0 9 10L-4 12Q-14 9-13-6',black)
    cut('M-11-11Q-6-17 4-15L-6-12L1-13L-4-11L-8-11Z',sky)
    if (blink > .15) {
      c.save()
      c.globalAlpha *= blink
      cut('M-10 1Q0-6 10 1Q0-2-10 1',glint)
      c.restore()
    }
    c.scale(1,Math.max(.01,1-blink-.13*crouch))
    oval(c,wash(c,-9,10,'#93854a','#e8db88','#f7fcba'),0,0,9.9,10.2)
    cut('M-9-1L-6 0L-9 0M-8 4L-5 3L-7 5M-6 7L-3 5L-5 8M0 10L0 7L1 10M8 5L6 3L9 4M9-3L7-2L9-1','#957a45')
    const gaze = 1.55+air*.9, up = -.64+Math.sin(2*t)*.42
    oval(c,black,gaze,up,5.7,8.4)
    oval(c,white,gaze+2.8,up-4.3,2.4)
    star(c,gaze+2.8,up-4.3,3.8,white)
    oval(c,glint,gaze-2,up-1.8,1.15)
    c.restore()
  }
  cut('M0 15Q7 26 15 14',warm)
  cut('M7 6C-6 4-13 13-7 17Q-2 21 7 16Q16 21 21 15Q24 6 7 6',cream)
  cut('M-6 10Q-1 5 6 7L1 9L-1 8ZM11 7L17 8L20 12L15 9',white)
  cut('M2 6Q6 3 12 5Q13 7 7 10Z','#cc705c',black,1.65)
  cut('M7 10V13Q4 17 0 16M7 13Q10 17 14 15',undefined,black,1.5)
  cut('M-4 12Q-24 5-47 7M-4 14Q-26 12-43 18M-7 17L-24 23M18 12Q32 6 48 4M19 14Q32 12 45 15',undefined,cream,1.2)
  c.restore()
}
