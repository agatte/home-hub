// A letter hangs halfway between two vessels. Heights are doubled so even
// the two in-between positions can be compared without rounding.
export const sights = ['shoal', 'lily', 'bow', 'whale']

export function height(pair) {
  return pair[0] + pair[1]
}

export function reachable(previous, boat, berth) {
  return Number.isInteger(berth) && berth >= 0 && berth <= 2 &&
    (!previous || Math.abs(previous[boat] - berth) <= 1)
}

export function wake(course) {
  let side = 0, crossings = 0, met = false
  for (const [a, b] of course) {
    const now = Math.sign(a - b)
    if (!now) met = true
    else {
      if (side && now !== side) crossings++
      side = now
    }
  }
  if (crossings >= 2) return 'whale'
  if (crossings === 1) return 'bow'
  return met ? 'lily' : 'shoal'
}

function pairs(previous) {
  const options = []
  for (let a = 0; a < 3; a++) {
    if (!reachable(previous, 0, a)) continue
    for (let b = 0; b < 3; b++) {
      if (reachable(previous, 1, b)) options.push([a, b])
    }
  }
  return options
}

// Five piers, never a running clock. Enumerate only the complete ways
// home. The same small list guides Fig, the gallery and the bank warning.
export function crossings(pattern) {
  if (!/^[0-4]{5}$/.test(pattern)) return []
  const solutions = []
  function step(course) {
    if (course.length === 5) {
      solutions.push({ course, sight: wake(course) })
      return
    }
    for (const next of pairs(course.at(-1))) {
      if (height(next) === Number(pattern[course.length])) step([...course, next])
    }
  }
  step([])
  return solutions
}

const same = (a, b) => a[0] === b[0] && a[1] === b[1]
export function follows(route, prefix) {
  return prefix.length <= route.length && prefix.every((pair, i) => same(pair, route[i]))
}

// Hand-picked story strips can include the tricky narrow approach.
// A postcard always admits all four sightings and at least three
// different heights. Only the short strip strings survive generation.
let catalogue
export function patterns() {
  if (!catalogue) {
    const out = []
    // A route with a shoal never meets, so 00 and 22 cannot be forced.
    for (let n = 0; n < 3 ** 5; n++) {
      const key = n.toString(3).padStart(5, '0').replace(/./g, digit => String(Number(digit) + 1))
      if (new Set(key).size < 3 || /(.)\1\1/.test(key)) continue
      const possible = new Set(crossings(key).map(option => option.sight))
      if (sights.every(sight => possible.has(sight))) out.push(key)
    }
    catalogue = Object.freeze(out)
  }
  return catalogue
}

export function crossing(pattern) {
  const routes = crossings(pattern)
  if (!routes.length) throw new Error('No passage through those lights')
  const available = sights.filter(name => routes.some(route => route.sight === name))
  let course = [], boats = [1, 1]

  function state() {
    const step = course.length
    const finished = step === pattern.length
    const aligned = !finished && height(boats) === Number(pattern[step])
    const blocked = aligned && !routes.some(route => follows(route.course, [...course, boats]))
    return { pattern, course, boats, step, finished, aligned, blocked, available,
      sight: finished ? wake(course) : null }
  }
  function move(boat, berth) {
    if (course.length === 5 || ![0, 1].includes(boat) || !reachable(course.at(-1), boat, berth)) return false
    boats = boat === 0 ? [berth, boats[1]] : [boats[0], berth]
    return true
  }
  function send() {
    const { aligned, blocked } = state()
    if (!aligned || blocked) return false
    course = [...course, boats]
    return true
  }
  function back() {
    if (!course.length) return false
    boats = course.at(-1)
    course = course.slice(0, -1)
    return true
  }

  // Prefer the fewest edits to the present moorings. A special request
  // may need an earlier choice. Preview that rewind before taking it.
  function hint(sight = '') {
    const options = routes.filter(route => !sight || route.sight === sight)
    if (!options.length) return null
    let at = Math.min(course.length, 4)
    while (at && !options.some(route => follows(route.course, course.slice(0, at)))) at--
    const matches = options.filter(route => follows(route.course, course.slice(0, at)))
    let choice, score = Infinity
    for (const route of matches) {
      const [a, b] = route.course[at]
      const effort = Math.abs(boats[0] - a) + Math.abs(boats[1] - b)
      if (effort < score) {
        choice = [a, b]
        score = effort
      }
    }
    return choice ? { at, boats: choice } : null
  }
  function help(sight = '') {
    const h = hint(sight)
    if (!h) return
    course = course.slice(0, h.at)
    boats = h.boats
    return h.at
  }
  return { state, move, send, back, hint, help }
}
