import { oval, star } from '../ink.js'
import { alaska, alaskaLife } from './alaska.js'
import { kentucky, oregon, cream, gold } from './wild-block.js'
import { wyoming, montana, dakota } from './wild-peaks.js'
import { minnesota, florida, maryland } from './wild-water.js'

/** @typedef {CanvasRenderingContext2D} C */
/** @typedef {{draw:(c:C)=>void, x:number, y:number, name:string, alt:string, hint:string, note:string, live?:(c:C,t:number)=>void}} Print */

/** @param {C} c @param {number} t */
function summerNight(c,t) {
  c.save()
  star(c,579,69,13+8*Math.sin(t*1.6),cream)
  for (let j=0;j<5;j++) {
    const u=t*1.2+2.3*j
    oval(c,cream,298+j*69+13*Math.sin(u),441-j*6,4+3.9*Math.cos(u),1.4)
  }
  c.restore()
}

/** @param {C} c @param {number} t */
function fireflies(c,t) {
  c.save()
  for(let j=0;j<6;j++) {
    const a=t*.7+j*1.77
    const x=619+25*j+17*Math.sin(a), y=336-10*j+18*Math.cos(a*1.4)
    const b=.6+.5*Math.cos(2*a)
    oval(c,'#ffcc463d',x,y,8*b)
    oval(c,gold,x,y,3*b)
    oval(c,cream,x,y,1.8*b)
  }
  c.restore()
}

// Coordinates mark the centre of the 42-unit hiding place, in the untrimmed print.
/** @type {Record<string, Print>} */
export const wild = {
  AK: {
    draw:alaska, x:668, y:468, name:'The First Salmon',
    alt:'A grizzly catches a red salmon above the rapids.',
    hint:'Follow the forked tail to a quiet patch of water.',
    note:'I paddled three laps of the eddy and got right back where I started.',
    live:alaskaLife
  },
  WY: {
    draw:wyoming, x:683, y:94, name:'Thunder in the Sage',
    alt:'A shaggy bison stands before Devils Tower as lightning forks across the prairie.',
    hint:'Try the highest flat seat on the prairie.',
    note:'I heard thunder in the clouds and an answer in the grass.'
  },
  MN: {
    draw:minnesota, x:141, y:504, name:'One More Passenger',
    alt:'A loon carries a chick across a lake beneath the northern lights.',
    hint:'Look for a little green raft below the long bill.',
    note:'I asked for a lift, but the little one had booked the whole loon.',
    live:summerNight
  },
  FL: {
    draw:florida, x:527, y:208, name:'Morning Grin',
    alt:'An alligator rests among hibiscus and palms with its jaws wide open.',
    hint:'Search the distant green bank above the spiny back.',
    note:'I smiled back and came up several teeth short.'
  },
  MT: {
    draw:montana, x:672, y:450, name:'Bugle Across the Lake',
    alt:'A bull elk calls across an alpine lake rimmed with golden larches.',
    hint:'Look down the slope between the golden trees.',
    note:'I tried a bugle and the mountains sent back a meow.'
  },
  KY: {
    draw:kentucky, x:295, y:232, name:'Run for Roses',
    alt:'A jockey in green silks rides a chestnut past the twin spires.',
    hint:'Find a patch of red behind the boot.',
    note:'I lost my hat at the first turn and beat it home by a whisker.'
  },
  OR: {
    draw:oregon, x:216, y:441, name:'The Night Builder',
    alt:'A beaver carries a leafy branch to a dam under a full moon.',
    hint:'Check the gap in the logs below the branch.',
    note:'I brought one twig and got promoted to assistant architect.',
    live:fireflies
  },
  SD: {
    draw:dakota, x:548, y:248, name:'Badlands Crown',
    alt:'A bighorn ram looks over striped bluffs and yellow prairie flowers.',
    hint:'Follow the ribs of the big spiral inward.',
    note:'I curled up in a curl and slept through the afternoon.'
  },
  MD: {
    draw:maryland, x:400, y:353, name:'A Sail Between Claws',
    alt:'A blue crab lifts its red-tipped claws around a distant skipjack.',
    hint:'Trace the claws back to the middle of the shell.',
    note:'I walked sideways to the dock and arrived at the fish market.'
  }
}
