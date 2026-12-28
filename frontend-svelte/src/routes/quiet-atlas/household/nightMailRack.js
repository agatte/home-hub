// Read the original game's five-mask checkpoint, never the Listening Post book.
// Keep this tiny projection in step with static/night-mail/voyage.js in the tests.
const ports = ['Millwick', 'Ribbon Narrows', 'Glassmere', 'North Dial', 'Gannet Light']
const isMask = n => Number.isInteger(n) && n >= 0 && n < 32
const masks = list => Array.isArray(list) && list.length <= ports.length && list.every(isMask)

export function letterRack(book) {
  const valid = masks(book?.stamps) && (book.dock === null ||
    (book.stamps.length < ports.length && isMask(book.dock)))
  const stamps = valid ? book.stamps : []
  const collection = masks(book?.collection) ? book.collection : []
  const delivered = stamps.length
  const waiting = valid && book.dock !== null
  const caption = delivered === ports.length ? 'Five letters delivered. The kettle’s still warm.'
    : waiting ? 'A letter waits at ' + ports[delivered] + '.'
    : delivered ? 'Next stop, ' + ports[delivered] + '.'
    : 'Sail with Fig to five harbours.'
  return {
    caption, delivered,
    kept: Math.max(delivered, collection.length),
    // A perfect crossing can come from an earlier voyage. Never combine partial runs.
    perfect: ports.every((_, i) => stamps[i] === 31 || collection[i] === 31)
  }
}

export function readLetterRack() {
  try {
    const raw = localStorage.getItem('night-mail.v1')
    if (raw && raw.length <= 512) return letterRack(JSON.parse(raw))
  } catch { /* Storage may be disabled. Leave the original game link available. */ }
  return letterRack(null)
}
