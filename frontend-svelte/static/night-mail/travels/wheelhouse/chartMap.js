import { names, direction } from './route.js'

export function mapDrawing(run) {
  // Authored map. Never interpolate trip labels, messages or radio text into SVG.
  const { x, z, head, seen } = run
  const boat = (28 + (x + 49) * 2).toFixed(1) + ' ' + (392 + z * 1.6).toFixed(1)
  const symbol = (i) => (seen & (1 << i) ? names[i] : '?')
  return `<svg viewBox="0 0 254 440" role="img" aria-label="Moth on an invented river. West Mill on the left, the railway in the middle and two receiving docks to the north.">
 <rect width="254" height="440" rx="9" fill="#0c1f2f"/>
 <path fill="#1b4053" d="M30 29Q83 38 125 24T224 35V168L206 205L224 235V412L34 415L27 331L51 289L31 244Z"/>
 <ellipse cx="126" cy="230" rx="18" ry="20" fill="#0b2235"/>
 <g stroke="#ffe0a3" stroke-width="4">
 <path d="M54 50h48M148 50h48M50 271v33m161-101v31"/>
 <path d="M12 181H242M12 175H242" stroke="#a47d61"/>
 </g>
 <g fill="#97f1e4"><circle cx="80" cy="62" r="3"/><circle cx="174" cy="62" r="3"/><circle cx="62" cy="287" r="3"/></g>
 <g fill="#fff1cf" font-size="13" font-family="system-ui" text-anchor="middle">
 <text x="126" y="17">N ↑</text>
 <text x="79" y="43">${symbol(0)}</text><text x="174" y="43">${symbol(1)}</text>
 <text x="126" y="163">Railway</text>
 <text x="172" y="222">Shed</text><text x="91" y="272">Mill</text>
 <text x="126" y="431">Home pier</text></g>
 <g transform="translate(${boat}) rotate(${(head * 180) / Math.PI})"><circle r="13" fill="#ffbc7345"/><path d="M0-10L7 8L0 5L-7 8Z" fill="#ffd18b" stroke="#411e11"/></g>
 </svg>`
}
export function skyCard(trip) {
  const n = trip.focus
  const sky = n
    ? n.name + ' stood ' + Math.round(n.alt) + '° high toward ' + direction((n.az * Math.PI) / 180) + '.'
    : ''
  return [trip.stamp, trip.phase, sky, trip.fact, 'Calculated sky · illustrated river.']
    .filter(Boolean)
    .join('  ')
}

// A view facing up, with east on the left. Use the very same coordinates as
// the world spheres. No decorative stars or generated alignments on this print.
export function skyDrawing(trip) {
  const point = (star) => {
    const direction = (star.az * Math.PI) / 180
    const r = ((90 - star.alt) / 90) * 63
    return [(80 - Math.sin(direction) * r).toFixed(2), (80 - Math.cos(direction) * r).toFixed(2)]
  }
  const [x, y] = point(trip.focus)
  const stars = (trip.stars || [])
    .filter((star) => star.alt >= 0)
    .map((star) => {
      const [cx, cy] = point(star)
      return `<circle cx="${cx}" cy="${cy}" r="${star.bright ? 1.7 : 1}"/>`
    })
  return `<svg role="img" aria-label="Saved sketch of the visible stars. The star you found is circled." viewBox="0 0 160 160">
 <circle cx="80" cy="80" r="64" stroke="#efc788" fill="#102637"/>
 <g fill="none" stroke="#6f919b" opacity=".55">
 <path d="M16 80H144M80 16V144"/>
 <circle cx="80" cy="80" r="41"/>
 <circle cx="80" cy="80" r="21"/>
 </g>
 <g fill="#ffe9bf" font-size="10" text-anchor="middle">
 <text x="80" y="11">N</text><text x="8" y="84">E</text><text x="151" y="84">W</text><text x="80" y="157">S</text>
 ${stars.join('')}
 </g>
 <circle cx="${x}" cy="${y}" r="6" stroke-width="1.4" stroke="#88f7da" fill="none"/>
 </svg>`
}
