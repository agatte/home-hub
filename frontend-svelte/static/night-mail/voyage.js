import { clamp } from './ink.js'

// The five wet envelopes. A neighbour always has a hint if you knock at the wrong door.
export const letters = [
  {
    port: 'Millwick', time: 'Dusk', colour: '#a14226',
    text: 'Could you do six of those little rolls with the star cut in the top? Leave one in a minute too long. There’s someone coming who likes the burnt edges.',
    sign: 'Nell, at the light',
    people: ['Miller', 'Baker', 'Innkeeper'], to: 1,
    hints: ['“I can get you as far as flour. Try next door.”', '', '“Our guests eat them by the basketful. Follow the smell.”'],
    reply: 'The baker counts out seven rolls. She slips the darkest one into your pocket. “That’s between us,” she says. Fig immediately puts a paw in your pocket.',
    stars: [.5, .13, .82, .42, .89]
  },
  {
    port: 'Ribbon Narrows', time: 'Moonrise', colour: '#485477',
    text: 'I’ve sent my old blue coat. Cut it into triangles and run them up on one long string. Mind the left pocket. I think my good scissors are still in there.',
    sign: 'Nell',
    people: ['Ropemaker', 'Bridge tender', 'Tailor'], to: 2,
    hints: ['“I supplied the string. You want the one who sews.”', '“I’ll hang it here as soon as it’s stitched.”', ''],
    reply: 'The tailor pulls out a string of blue flags. From the very last scrap she’s made Fig a bow tie. He bears it with considerable dignity.',
    stars: [.81, .22, .6, .05, .74]
  },
  {
    port: 'Glassmere', time: 'Midnight', colour: '#136961',
    text: 'Has the white one opened yet? If it has, could we borrow it for the table? Pot and all, please. Last time we cut it, it folded up before anyone got a look.',
    sign: 'Nell',
    people: ['Gardener', 'Glassblower', 'Potter'], to: 0,
    hints: ['', '“I made the windows. Try the one who waters what’s inside.”', '“I know the pot. I don’t know much about what grows in it.”'],
    reply: 'The gardener carries out a moon lily. It’s as big as a dinner plate. When you set it down in the cabin, the whole boat smells of lemons.',
    stars: [.08, .86, .28, .7, .12]
  },
  {
    port: 'North Dial', time: 'Small hours', colour: '#594578',
    text: 'Every winter you tell me exactly when the silver shower will start. This time, put the charts away and come see it from down here. We’ve saved you the chair that leans back.',
    sign: 'Nell',
    people: ['Clockmaker', 'Astronomer', 'Weather clerk'], to: 1,
    hints: ['“I can tell you when it’s four. I couldn’t tell you when the stars fall.”', '', '“No rain on my charts. Ask the person with the long brass telescope.”'],
    reply: 'The astronomer steps aboard with two empty hands and a telescope sticking out of his hat. “Just the little one,” he says.',
    stars: [.25, .87, .09, .57, .94]
  },
  {
    port: 'Gannet Light', time: 'First light', colour: '#a04b33',
    text: 'I’ve crossed the islands with you all night, tucked inside a waxed bag. You gave the cat half your roll, even the good burnt bit. There’s only one person left who hasn’t had any mail.',
    sign: 'In Nell’s handwriting',
    people: ['Light keeper', 'Fig', 'You'], to: 2,
    hints: ['“Look at the handwriting. I rarely write to myself.”', 'Fig sniffs the letter. He’s much more interested in the person who shared breakfast with him.', ''],
    reply: 'Dear Captain,\n\nThe flags are up. The kettle’s on. For once, leave the bag on the hook and come sit with us. You’ve brought a little bit of home to every island out here. It’s your turn.\n\nWelcome home.\nNell & everyone at the light',
    stars: [.5, .93, .06, .84, .32]
  }
]

export const lights = [.19, .345, .5, .655, .81]
export const duration = 23
export const saveKey = 'night-mail.v1'
export const count = mask => lights.filter((_, i) => mask & (1 << i)).length

// Save at the pier only. A crossing interrupted at sea starts again at the last pier.
export function readBook(value) {
  const valid = n => Number.isInteger(n) && n >= 0 && n < 2 ** lights.length
  if (Array.isArray(value?.stamps) && value.stamps.length <= letters.length &&
    value.stamps.every(valid) && (value.dock === null ||
      (value.stamps.length < letters.length && valid(value.dock)))) {
    return { stamps: [...value.stamps], dock: value.dock }
  }
  return { stamps: [], dock: null }
}

// A second window may have advanced since this one opened. Prefer the
// furthest dock unless the player has explicitly requested a fresh trip.
// Stars belong to a particular crossing, so never add two partial runs.
export function checkpoint(log, collection, saved, restart = false) {
  const other = readBook(saved)
  const best = readBook({ stamps: saved?.collection, dock: null }).stamps
  for (const scores of [other.stamps, collection, log.stamps]) {
    scores.forEach((mask, i) => {
      if (i >= best.length || count(mask) > count(best[i])) best[i] = mask
    })
  }
  const stage = book => 2 * book.stamps.length + Number(book.dock !== null)
  const trip = !restart && stage(other) > stage(log) ? other : log
  return { ...trip, collection: best }
}

export function tally(stamps) {
  const n = stamps.reduce((sum, mask) => sum + count(mask), 0)
  return n === 25 ? 'Every star aboard.' : n + ' of 25 stars aboard.'
}

export function voyage(book) {
  const log = readBook(book)
  return {
    log, phase: 'cover', leg: 0, seconds: 0, mask: 0,
    depth: .54, aim: .54, lean: 0, missed: [], age: 0
  }
}

export function next(run) {
  const n = run.log.stamps.length
  if (n === letters.length) {
    run.phase = 'finish'
    run.leg = n - 1
    run.mask = run.log.stamps[n - 1]
  } else {
    run.leg = n
    run.mask = run.log.dock ?? 0
    run.phase = run.log.dock === null ? 'sail' : 'letter'
  }
  run.seconds = 0
  run.missed = []
  run.age = 0
  run.aim = run.depth = .54
  run.lean = 0
}

export function choose(run, index) {
  const letter = letters[run.leg]
  if (run.phase !== 'letter' || !Number.isInteger(index) || !letter.people[index]) return
  if (index !== letter.to) {
    if (!run.missed.includes(index)) run.missed.push(index)
    return
  }
  run.log.stamps.push(run.mask)
  run.log.dock = null
  run.age = 0
  run.phase = 'reply'
}

// Uniform cruising speed with a short, continuous acceleration into and out of harbour.
export function progress(seconds) {
  const x = clamp(seconds / duration)
  const ramp = .105
  if (x < ramp) return x * x / (2 * ramp * (1 - ramp))
  if (x > 1 - ramp) return 1 - (1 - x) ** 2 / (2 * ramp * (1 - ramp))
  return (x - ramp / 2) / (1 - ramp)
}

export function bearing(run) {
  if (run.phase === 'cover') return 0
  if (run.phase === 'sail') return run.leg + progress(run.seconds)
  return run.leg + 1
}

export function dock(run) {
  if (run.phase !== 'sail') return
  run.phase = 'letter'
  run.age = 0
  run.log.dock = run.mask
  run.depth = run.aim = .54
  run.lean = 0
}

export function advance(run, delta, direction, guide) {
  run.age += delta
  if (run.phase !== 'sail') return
  const old = progress(run.seconds)
  run.seconds = Math.min(duration, run.seconds + delta)
  const pos = progress(run.seconds)
  const depths = letters[run.leg].stars
  const upcoming = lights.findIndex(k => k >= old)
  if (guide && upcoming !== -1) run.aim = depths[upcoming]
  else if (direction) run.aim = clamp(run.aim + direction * delta * 1.15)
  if (pos > .88) run.aim = .54
  const distance = run.aim - run.depth
  run.lean += (distance - run.lean) * (1 - Math.exp(-delta * 7))
  run.depth += distance * (1 - Math.exp(-delta * 6))
  // The window is measured in route distance, independent of the screen width.
  let found
  lights.forEach((k, i) => {
    const bit = 1 << i
    if (!(run.mask & bit) && old <= k + .017 && pos >= k - .012 && Math.abs(depths[i] - run.depth) < .18) {
      run.mask |= bit
      found = i
    }
  })
  if (run.seconds >= duration) dock(run)
  return found
}
