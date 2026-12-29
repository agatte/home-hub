// A wool appliqué for the fold of Same Sky.
import { clamp, smooth, path, oval, wash, star } from '../ink.js'

const night = '#080f24', blue = '#50495b', sea = '#82737a', sky = '#cabba9'
const floss = '#ffe1a5', milk = '#fff2cf', brass = '#ef9954'
const poppy = '#e74427', berry = '#942036'

/** @param {number} reach Place the thread first so it passes behind Fig. */
export function stitchHook(reach) {
  const u = clamp(reach)
  return { x: 9 + 8.5*Math.sin(Math.PI*u) + 2*u, y: -15-98*u }
}

/**
 * The returned needle point follows the little notch between Fig's toes.
 * All distances are local to the center of his seat.
 * @param {CanvasRenderingContext2D} c
 * @param {number} time Seconds
 * @param {number} reach From seated (0) to full reach (1)
 * @param {boolean} glad
 */
export function stitchCat(c, time, reach, glad) {
  const u = clamp(reach), lean = smooth(u / .61), lift = smooth((u-.22) / .78)
  const breath = Math.sin(2.28*time)
  const nod = glad ? 1.4*Math.sin(time*4.2) : 0
  const cx = -4-20*lean, cy = -63-11*lift + .75*breath + nod
  const { x,y } = stitchHook(u)
  /** @param {string} d @param {string|CanvasGradient|null} [fill] @param {string} [edge] */
  const sew = (d,fill,edge,w=1) => path(c,d,fill,edge,w)
  /** @param {string} d @param {string} color */
  function chain(d,color,w=1.1) {
    c.setLineDash([2.5,3.2])
    sew(d,null,color,w)
    c.setLineDash([])
  }

  c.save()
  c.lineJoin = c.lineCap = 'round'
  c.setLineDash([])
  c.lineDashOffset = 0

  // Curl the tail away from the moving foreleg.
  const wag = 4*Math.sin(1.66*time)
  const tail = `M4-15C24-6 53-6 55-25 Q56 ${-46+wag} ${45+wag} ${-39+wag}`
  sew(tail,null,floss,16)
  sew(tail,null,night,13.4)
  sew(tail,null,blue,7)
  chain(tail,sea,2.1)
  sew('M30-9L32-6L34-10M36-10L38-7L40-11M42-12L45-9L46-14',null,sea,1.3)

  // Rump, chest and stationary foot.
  const neck = cx+6, collar = cy+22
  const body = `M-27-4Q-38-8-32-24L${neck-16} ${collar}
    Q${neck} ${collar-18} ${neck+17} ${collar}
    Q32-14 19-4Q15-1 1-1L-22-1Z`
  sew(body,night)
  c.save()
  c.clip(new Path2D(body))
  sew('M15-29Q24-18 21-10Q19-4 11-4L4-6L2-10L6-8L3-14L10-11L8-18L13-15Z',blue)
  chain('M16-24Q27-4 8-6',sky,1.4)
  sew('M-1-5L9-11M0-9L8-5M-1-13L3-11M9-16L13-14',null,sea,1.25)
  c.restore()
  sew(body,null,floss,1.55)
  c.save()
  c.translate(neck,collar)
  c.rotate(-lean*.24)
  c.scale(1.1,1.2)
  sew('M-10 0Q-8 15 2 24L3 21L6 23Q18 10 14 1Z',brass)
  sew('M-9 5L-4 10L-4 7L3 10L7 8L6 10L14 7Q12 16 3 21L2 17L1 20Z',milk)
  sew('M1 12L4 15L7 12M2 16L4 18L6 16',null,brass,.81)
  c.restore()
  sew('M-30-7Q-39-26-23-30Q-10-31-11-16Q-13-5-25-5Z',blue)
  chain('M-28-8Q-36-26-23-27Q-16-28-15-21',sky)
  sew('M-25-11L-29-19L-23-16L-27-22L-22-20L-24-24Q-16-21-17-16L-20-18L-18-13Z',sea)
  sew(`M${neck-10} ${collar+5} Q-16-22 -9-8`,null,night,14)
  sew(`M${neck-13} ${collar+5} Q-17-24 -11-8`,null,blue,5)
  oval(c,night,-10,-6.8,10,6.6)
  oval(c,sea,-10,-7,8.4,5.1)
  sew('M-19-6Q-13-12-4-9L-3-5L-7-3L-8-7L-9-3H-13L-13-7L-15-4Z',blue)
  sew('M-18-3Q-13 0-3-2',null,floss,1.4)

  // Keep the near shoulder behind the scarf.
  const elbow = `M${neck+11} ${collar+2} Q${18+14*lean} ${-21-22*lift} ${x} ${y+6}`
  sew(elbow,null,floss,17)
  sew(elbow,null,night,14)
  sew(elbow,null,blue,8)
  chain(elbow,sea,1.7)

  // Scarf and tiny flower clasp.
  c.save()
  c.translate(cx,cy+20)
  c.rotate(-.09 + .14*lean)
  c.save()
  c.translate(-17,3)
  c.rotate(-.10 + Math.sin(time*3)*.1 - .77*lean)
  sew('M1 0Q-13-11-37-1L-30 1L-31 8Q-23 3 0 9Z',berry,floss,1.3)
  chain('M-28-1Q-18-6-6-2',brass,1)
  sew('M1 2Q-17 8-34 5L-27 12L-31 18Q-11 22 6 7Z',poppy,floss,1.3)
  sew('M-24 8L-20 11M-23 12L-20 7M-15 7L-12 10M-15 11L-12 7',null,berry,1.3)
  chain('M-26 15Q-14 18-1 7',floss)
  c.restore()
  sew('M-21-5Q3 0 18-8Q23-3 19 4Q-1 17-21 8Z',poppy,night,2)
  sew('M-19 5Q-3 11 20 1L19 5Q-3 17-20 7Z',berry)
  chain('M-20 5Q-4 12 17 3',floss)
  oval(c,berry,-17,6,8.2)
  oval(c,poppy,-17,6,6.7)
  for (const a of [0,1,2]) oval(c,floss,-17,6,1.2,5.25,a*Math.PI/3)
  oval(c,berry,-17,6,1.75)
  oval(c,brass,-17,6,.94)
  c.restore()

  // The sky reflects in two French knots.
  c.save()
  c.translate(cx,cy)
  c.rotate(-.04-.15*lean+.024*breath)
  const mask = 'M-25-11Q-29-31-24-30Q-16-28-10-22Q1-25 12-22Q25-34 26-28Q28-23 25-9C43 20 11 23 0 23C-18 23-40 14-25-11Z'
  sew(mask,wash(c,-24,9,'#a28d85','#716575',blue),floss,1.7)
  for (const side of [-1,1]) {
    c.save()
    c.scale(side,1)
    sew('M14-20L24-28L23-14Z',berry)
    sew('M15-20L23-26L22-18L21-21L20-18L19-20L18-18Z','#f07948')
    chain('M15-21L23-26L23-16',floss,.9)
    chain('M24-6Q34 11 18 16',sky)
    sew('M27-8L19-5L28-4M30-1L18 3L29 3M29 5L16 9L25 9',night)
    sew('M21 6L24 1L24 4L26 1L24 7L19 10L22 6Z',sea)
    c.restore()
  }
  chain('M-13-18Q-3-23 12-19',sky)
  chain('M-25 13Q0 29 24 13',sea)
  sew('M-17-13Q-14-17-9-15M8-16Q12-18 17-14',null,sky,1.25)
  sew('M-22-10L-19-13M-21-6L-17-10M21-10L19-13M22-6L20-10',null,sea,1.1)
  sew('M-7-18L-2-15L0-18L3-15L7-18L4-12L1-14L0-10L-2-14L-4-12Z',night)
  for (const eye of [-10,12]) {
    c.save()
    c.translate(eye,-3.5)
    if (glad) {
      sew('M-8 1Q0-7 8 1',null,floss,2.5)
      sew('M-7 5L-3 4M-2 6L2 5M4 5L7 4',null,poppy,1.3)
    } else {
      oval(c,night,0,0,10,11)
      oval(c,wash(c,-9,8,'#917734','#e1dc8e','#fafaad'),0,0,8.1,8.9)
      const aim = .68 + u*1.52
      oval(c,night,aim,-3.36,4.95,5.9)
      oval(c,milk,aim+1.35,-5.2,1.8)
      star(c,aim+1.35,-5.2,3,milk)
      oval(c,sky,aim-1.9,-3,.88)
      sew('M-6 3L-4 3L-6 4M-4 6L-3 4L-3 7M0 8L0 6L1 8M4 7L4 5L5 6M7 3L5 3L7 2',brass)
    }
    c.restore()
  }
  oval(c,brass,2,13,6,4.8)
  sew('M2 4C-5 3-14 9-9 14Q-4 17 2 13Q11 17 14 12Q16 6 2 4',milk)
  sew('M-2 4Q2 2 6 4L2 7Z','#f1855b',night,1.2)
  sew('M2 8V10Q-1 14-4 13M2 10Q5 14 8 12',null,night,1.4)
  for (const k of [-1,1]) {
    oval(c,brass,2+6*k,8,.75)
    oval(c,brass,2+8*k,10,.77)
  }
  sew('M-5 9Q-21 3-38 5M-6 12Q-24 9-35 15M-8 14L-24 22M10 9Q27 4 38 6M11 12Q26 10 35 15M11 14L26 22',null,floss,1.1)
  c.restore()

  // The palm turns toward us at the top of the reach.
  c.save()
  c.translate(x,y)
  const palm = smooth((u-.25)/.61)
  c.scale(1,1+palm*.32)
  sew('M0 0Q-6-5-7 2Q-12 2-10 8Q-8 14 0 14Q8 14 10 8Q12 2 7 2Q6-5 0 0Z',sky,night,1.3)
  sew('M-10 7Q-6 14 10 7Q8 14 0 14Q-8 14-10 7',sea)
  sew('M-5 4L-7 2M0 4V0M5 4L7 2',null,blue,1.15)
  if (palm) {
    c.globalAlpha *= palm
    sew('M-5 9Q0 1 5 9Q3 12 0 10Q-3 12-5 9','#ca6551')
    for (const side of [-1,1]) {
      oval(c,'#e9805c',side*3,1.9,1.5,1.8,.25*side)
      oval(c,'#e9805c',side*7.2,5.75,1.4,1.55,.42*side)
    }
  }
  c.restore()
  c.restore()
  return { x,y }
}
