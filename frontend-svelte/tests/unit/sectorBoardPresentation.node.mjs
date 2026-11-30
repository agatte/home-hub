import assert from 'node:assert/strict'
import { voterWeightLabel, lightPresentation } from '../../src/lib/components/sector-board/presentation.js'

assert.equal(voterWeightLabel('voter', { hasData: true, weight: 0 }), '0%*')
assert.equal(voterWeightLabel('voter', { hasData: true, weight: 0.5, stale: true }), 'Stale')
for (const weight of [undefined, null, NaN, Infinity, -0.1, 1.1, '0.5']) {
  assert.equal(voterWeightLabel('voter', { hasData: true, weight }), 'Unavailable')
}
assert.equal(voterWeightLabel('voter', { hasData: false, weight: 0 }), 'Unavailable')
assert.equal(voterWeightLabel('context', { hasData: true, weight: 0 }), null)
const on = { light_id: '1', reachable: true, on: true, bri: 150, colormode: 'hs', hue: 0, sat: 100 }
assert.equal(lightPresentation(on).status, 'On')
assert.match(lightPresentation(on).color, /^hsl/)
for (const light of [{ ...on, reachable: false }, { ...on, reachable: undefined }, { ...on, on: undefined }, { ...on, hue: NaN }]) {
  assert.equal(lightPresentation(light).color, 'rgba(80, 80, 90, 0.4)')
}
assert.equal(lightPresentation({ ...on, reachable: false }).status, 'Unreachable')
assert.equal(lightPresentation({ ...on, reachable: undefined }).status, 'Unknown')
assert.equal(lightPresentation({ ...on, on: undefined }).status, 'State unavailable')
assert.equal(lightPresentation({ ...on, on: false }).status, 'Off')

assert.equal(voterWeightLabel('voter', { hasData: 'true', weight: 0.5 }), 'Unavailable')
assert.equal(lightPresentation({ ...on, reachable: false }).reachable, false)
assert.equal(lightPresentation({ ...on, reachable: undefined }).reachable, null)
assert.equal(lightPresentation({ ...on, colormode: 'ct', ct: 250 }).color.startsWith('rgb('), true)
assert.equal(lightPresentation({ ...on, colormode: 'xy' }).color, 'rgba(80, 80, 90, 0.4)')
console.log('SectorBoard presentation assertions passed')
