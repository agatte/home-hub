import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
const component = readFileSync(new URL('../src/lib/components/ApartmentViz.svelte', import.meta.url), 'utf8')
const route = readFileSync(new URL('../src/routes/quiet-atlas/household/+page.svelte', import.meta.url), 'utf8')
for (const id of ['1', '2', '3', '4', '5', '6']) assert.match(component, new RegExp(`'${id}': \\{ x:`))
for (const text of ['stroke-dasharray={state.on === null', 'aria-label="Fixture states"', 'Preview entries are desired', '{#if tryItActive}', 'LIVE TRY']) assert.ok(component.includes(text), text)
assert.ok(!component.includes('{ on: false }'))
assert.ok(route.includes('$connected && $deviceStatus.hue'))
assert.ok(route.includes('<ApartmentViz />'))
assert.ok(!route.includes('Missing values may appear unlit'))
console.log('apartment component and route source: passed')
