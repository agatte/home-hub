// The two enamel lenses frame the same face as the radio portrait.
import { line, oval, path, rect, star, TAU, wash } from '../ink.js'
import { printHead } from '../watch/tabby.js'
import { ink, cream, gold, copper, ember, mint, teal, cut } from './portrait-sky.js'

/** @typedef {CanvasRenderingContext2D} Press */
const black='#050f21'

/** @param {Press} c @param {number} x @param {number} y @param {number} s @param {number} side */
function lens(c,x,y,s,side) {
  c.save()
  c.translate(x,y)
  c.rotate(-.13)
  c.scale(s,s*.94)
  oval(c,black,0,3,90,90)
  oval(c,'#70332a',0,0,85)
  oval(c,wash(c,-80,81,'#d57835','#7b362f','#4e2630','#231b2c'),0,0,81)
  oval(c,black,0,-3,76)
  oval(c,wash(c,-76,70,'#fff5bc',gold,copper,'#86432a',gold),0,-3,72)
  oval(c,cream,0,-4,64)
  oval(c,ink,0,-3,61)
  c.save()
  oval(c,wash(c,-56,54,'#112940','#157185','#3eaaae','#a7e2bd'),0,-3,54)
  c.clip()
  if(side>0) oval(c,cream,26+side*9,16,25)
  else star(c,19,-7,9,cream)
  path(c,'M-70 23L-17 2L-2 16L12 9L30 23L67 8V69H-65',teal)
  path(c,'M-69 10L-26 30L-3 19L27 34L65 9V61H-69',ink)
  path(c,'M-48 -16L-16 -49L0 -52L-42 -4M-35 1L11 -54L20 -54L-32 13','#a9faf1a8')
  if(side<0) {
    path(c,'M-13 5L-1 -3L4 2L12 -9L15 -1L26 -13L19 6L5 11L-4 9Z',cream)
    cut(c,mint,-24,13,53,-4,3,-3)
  }
  cut(c,cream,-7,-22,53,-4,3,2)
  cut(c,mint,-34,36,71,-1,2.6,3)
  c.restore()
  for(let i=0;i<12;i++){
    const a=TAU*i/12
    oval(c,ink,68*Math.cos(a),68*Math.sin(a)-3,2.7)
    oval(c,cream,68*Math.cos(a),68*Math.sin(a)-4,1.3)
  }
  star(c,45,-55,12,'#fffae0')
  c.restore()
}

/** @param {Press} c @param {number} count */
function goggles(c,count) {
  c.save()
  c.translate(414,242)
  c.rotate(-.114)
  path(c,'M-250 -20Q-44 -45 200 -14L210 35L-250 37Z','#762e28',black,9)
  path(c,'M-248 -7L202 -5M-243 26L204 22',null,gold,3)
  for(let i=0;i<42;i++)line(c,copper,2,[-237+i*10,6,-232+i*10,6])
  for(const x of [-221,184]) {
    rect(c,ink,x-5,-22,23,58)
    rect(c,gold,x,-17,13,48)
    oval(c,ink,x+6,7,4)
  }
  path(c,'M-35 6C-33 -39 37 -40 38 7L21 15Q-1 -10 -20 16Z',gold,ink,5)
  path(c,'M-18 -10Q-1 -25 18 -11',null,cream,3)
  c.restore()
  lens(c,321,253,1,-1)
  lens(c,507,232,.94,1)
  if(count>=36) {
    // The enamel envelope carries exactly the three feather silhouette of the Starling.
    c.save()
    c.translate(415,282)
    c.rotate(-.105)
    for(const d of [-1,1]){
      c.save()
      c.scale(d,1)
      path(c,'M19 -12Q59 -9 102 -31L89 -7L70 -3L75 2L50 13L49 19L19 20Z',gold,ink,3.5)
      path(c,'M27 -3L89 -20M34 7L68 -3M30 16L48 11',null,copper,3)
      cut(c,cream,33,-5,58,-18,4,4)
      star(c,72,-9,9,cream)
      c.restore()
    }
    path(c,'M-31 -19H31V21H-31Z',gold,ink,5)
    path(c,'M-27 -15H27V15H-27Z',cream)
    line(c,copper,3,[-25,-11,0,5,25,-11])
    oval(c,ember,0,6,9)
    star(c,0,5,6,cream)
    c.restore()
  }
}

/** @param {Press} c @param {number} count */
export function mascot(c,count) {
  c.save()
  c.translate(416,399)
  c.rotate(-.098)
  c.scale(2.48,2.22)
  printHead(c,{gaze:.34})
  c.restore()
  goggles(c,count)
}
