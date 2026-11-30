import assert from 'node:assert/strict'
import { apartmentFixture as fixture } from '../src/lib/components/apartmentPresentation.js'

assert.equal(fixture('1', {}, null).status, 'Unknown')
assert.equal(fixture('1', { 1: { reachable: false, on: true } }, null).status, 'Unreachable')
assert.equal(fixture('1', { 1: { on: true } }, null).on, null)
assert.equal(fixture('1', { 1: { reachable: true } }, null).status, 'State unavailable')
assert.equal(fixture('1', { 1: { reachable: true, on: false } }, null).status, 'Off')
const on = { reachable: true, on: true, bri: 100, colormode: 'ct', ct: 300 }
assert.match(fixture('1', { 1: on }, null).color, /^rgb\(/)
assert.match(fixture('1', { 1: { ...on, colormode: 'hs', hue: 100, sat: 120 } }, null).color, /^hsl\(/)
for (const color of [{ ct: 900 }, { bri: NaN }, { colormode: 'hs', hue: 100, sat: undefined }]) {
  assert.equal(fixture('1', { 1: { ...on, ...color } }, null).color, 'rgba(80, 80, 90, 0.4)')
}
assert.equal(fixture('1', {}, { 1: { on: true, ct: 300 } }).status, 'On')
assert.equal(fixture('1', {}, { 1: { on: false } }).source, 'Preview')
assert.equal(fixture('1', { 1: on }, {}).source, 'Reported')
assert.equal(fixture('1', {}, {}).status, 'Unknown')
assert.equal(fixture('1', { 1: on }, { 1: null }).status, 'Unknown')
assert.equal(fixture('1', { 1: { ...on, bri: undefined } }, null).appearanceKnown, false)
assert.equal(fixture('1', { 1: { ...on, colormode: 'xy', hue: 20, sat: 50 } }, null).appearanceKnown, false)
assert.equal(fixture('1', {}, { 1: { on: true, ct: 300, bri: 150 } }).appearanceKnown, true)
assert.equal(fixture('1', {}, { 1: { on: true, ct: 300 } }).brightness, null)
assert.equal(fixture('1', { 1: on }, { 1: { on: false } }).on, false)
console.log('apartment presentation: passed')
