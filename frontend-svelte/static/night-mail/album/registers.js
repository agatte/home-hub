import { beacon } from './beacon.js'
import { garden } from './garden.js'
import { graver } from './graver.js'
import { land } from './land.js'
import { transit } from './transit.js'
import { wild } from './wild.js'

const tints = {
  '#a53525':'AZ MS KY ME PA WA OR IA',
  '#095c5d':'CA ND RI VT FL NC VA CO',
  '#13416a':'AL UT IL ID TX MD GA MI MA',
  '#532a49':'AR NY MN NH HI MO WY OH KS',
  '#843332':'IN NE NM AK SD OK TN CT DC',
  '#174947':'SC WV LA NJ MT DE NV WI'
}

export const designs = { ...beacon, ...garden, ...graver, ...land, ...transit, ...wild }
export const ribbons = Object.fromEntries(Object.entries(tints)
  .flatMap(([shade, codes]) => codes.split(' ').map(code => [code, shade])))

// Never pass a card to the printing press. In particular there is no city,
// date, code, site ID, route order or count encoded in a souvenir sheet.
export function editions(index, cards) {
  const keys = cards.map(card => index.get(card.site).state.ab)
  const inBook = new Set(keys)
  const all = index.states.map((state, i) => ({
    ...designs[state.ab],
    number: i + 1, ab: state.ab, ink: ribbons[state.ab],
    title: state.ab === 'DC' ? 'Washington, D.C.' : state.name,
    kept: inBook.has(state.ab)
  }))
  return { all, book: all.filter(print => print.kept), latest: keys.at(-1) }
}
