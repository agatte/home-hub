import { almanac } from '../post/almanac.js'
import { encode } from '../post/code.js'
import { calendar, channels, details } from '../post/directory.js'
import { patterns, sights } from './crossing.js'

// Only the three fixed episodes are story progress. Never use a postmark,
// its pattern or the names drawn from a travel book as a save key.
export const chapters = [
  {
    title: 'The sixth letter', pattern: '12321',
    letter: 'Fig found another envelope in the lining of the bag. It says “Home.”\n\nI was quite pleased with myself until I looked it up.',
    author: 'Nell, at Gannet Light',
    route: 'Gannet Light to Home, KS',
    receipt: 'It’s a page from the book I used to read to my sister. Our beds were on opposite sides of a wall. Two knocks meant “Are you awake?”\n\nBea used the brass button on her cuff.',
    signed: 'June · Home, Kansas'
  },
  {
    title: 'A brass button', pattern: '32012',
    letter: 'June has sewn a brass button into the corner of the envelope. Fig has been at it with his teeth since Topeka.',
    author: 'Nell',
    route: 'Home, KS to Home, WA',
    receipt: 'Three knocks meant “Well, you are now.”\n\nJune always kept her finger on the page while I went down for a drink. Sometimes I’d be gone ages.',
    signed: 'Bea · Home, Washington'
  },
  {
    title: 'Where we left off', pattern: '32123',
    letter: 'No need to fold the next page over. They’ve both kept their place.',
    author: 'Nell',
    route: 'Home, WA to Home, KS',
    receipt: 'Captain, it’s half past nine in one room and half past seven in the other. For once in my life I’m going to ignore the clock.\n\nWould you do the honors?',
    signed: 'Nell, at the light'
  }
]

export const finds = {
  shoal: { name:'Silver shoal', how:'Keep one boat higher for the whole trip.' },
  lily: { name:'Moon lily', how:'Bring them level at least once. Never trade places.' },
  bow: { name:'Blue ribbon', how:'Swap which boat is higher exactly once.' },
  whale: { name:'Star whale', how:'Swap which boat is higher at least twice. Ties in between are fine.' }
}

export const letters = {
  water: 'Fig went right to the bottom of the bag after this one. He says he could smell the fish through the envelope.',
  air: 'A small plane dipped its wing as we passed. Fig put up a paw. They went on like that for some time.',
  station: 'We had to lift Fig off the wireless to hear your letter. He’s found somewhere else to sit. Kind regards from under a cat.',
  rail: 'Your rhythm came through the stove pipe first. Then all the little spoons joined in.',
  orbit: 'We put your letter on the windowsill. I thought I saw it wave at something passing overhead.',
  sun: 'The paper went all sorts of colors where I held it up to the light. I’ve put a bit aside for the tailor.'
}

export function localDate(clock) {
  return [clock.getFullYear(), clock.getMonth() + 1, clock.getDate()].map(n => String(n).padStart(2, '0')).join('-')
}

// A repeatable drawing seed. The exact encoded measurement, including a
// rhythm tapped by hand, helps choose the crossing. It never alters a reading.
function dye(text) {
  let n = 21367
  for (const x of text) n = Math.imul(n ^ x.charCodeAt(0), 16777619) >>> 0
  return n
}

const sky = (place, date) => date ? almanac(date, place.lat, place.lon) : null
const patternFor = seed => patterns()[seed % patterns().length]

// LP1 crossings use this edition's fixed ordered catalogue, independently
// of the local calendar, UI language, current readings and game progress.
export const cardPattern = record => patternFor(dye(encode(record)))

export function fromCard(index, record) {
  const place = index.get(record.site)
  const seed = dye(encode(record))
  const about = details(index, record)
  return {
    kind:'card', title:place.label, record, seed, pattern:patternFor(seed),
    date:record.date, sky:sky(place, record.date), place,
    route:[place.label, channels[record.kind].title, calendar(record.date)].filter(Boolean).join(' · '),
    receipt:letters[record.kind], signed:'Nell, at Gannet Light',
    fact:channels[record.kind].label + ' · ' + about.title + ' · ' + about.line
  }
}

function namePairs(index) {
  const names = new Map()
  for (const place of index.places) {
    if (place.region) continue
    if (!names.has(place.name)) names.set(place.name, [])
    names.get(place.name).push(place)
  }
  // Use the chart's order, independent of the device's locale.
  return [...names.values()].filter(([a,b,c]) => b && !c && a.state.ab !== b.state.ab)
}

const notes = [
  'One postmaster sent us the key. The other one sent the lock. I do wish they’d said what was inside.',
  'Those two kitchen clocks have disagreed for fourteen years. This morning they both struck breakfast at exactly the same moment.',
  'The same little red kite is missing in both places. We’ve let out a great deal of string.',
  'I wrote the name once and folded the paper in half while the ink was wet. Now both of them have replied.',
  'One half of your letter smelled of toast. The other half had the butter on it. An excellent arrangement.',
  'I’ve taken the two stamps off with steam. You can’t tell which is which until you hold them up to the light.',
  'One envelope contained a single blue sock. For the first time since we started this service I know exactly where the other one is.',
  'The bird on the sill sang the first line. A long way off, another bird got the last note exactly right.'
]

export function almanacRoutes(index) {
  const twins = namePairs(index)
  const home = twins.find(([a]) => a.name === 'Home')
  const [east, west] = [...home].sort((a,b) => b.lon - a.lon)
  function story(i) {
    const place = i === 1 ? west : east
    const record = index.tune(place.site, 'station')
    const info = details(index, record)
    return { ...chapters[i], kind:'story', chapter:i, seed:[11061,29170,41703][i], place,
      record, pair:[east, west], fact:place.label + ' · ' + info.title + ' · ' + info.line }
  }
  function daily(date, offset = 0) {
    const day = Math.floor(Date.parse(date + 'T12:00:00Z') / 86400000)
    // 137 and the atlas's 2,023 pairs are coprime. No pair repeats before
    // a full circuit. Use a civil date so DST never advances the deck.
    const n = (day + offset) * 137
    const pair = twins[(n % twins.length + twins.length) % twins.length]
    const [a, b] = pair
    const seed = dye([date, a.site, b.site].join('/'))
    return { kind:'twins', pair, title:a.name, place:a, seed, pattern:patternFor(seed),
      route:a.name + ' · ' + a.state.ab + ' to ' + b.state.ab,
      sky:sky(a,date), date, receipt:notes[seed % notes.length], signed:'Nell, at Gannet Light',
      fact:[a.state.name, b.state.name].join(' ↔ ') + ' · ' + calendar(date) }
  }
  return { story, daily, size:twins.length }
}

export function readProgress(raw) {
  if (Number.isInteger(raw?.chapters) && raw.chapters >= 0 && raw.chapters <= chapters.length &&
      Number.isInteger(raw.sights) && raw.sights >= 0 && raw.sights < 1 << sights.length) {
    return { chapters:raw.chapters, sights:raw.sights }
  }
  return { chapters:0, sights:0 }
}

export function remember(a, b) {
  const previous = readProgress(a)
  const latest = readProgress(b)
  return { chapters:Math.max(previous.chapters, latest.chapters), sights:previous.sights | latest.sights }
}
