import assert from 'assert/strict'
import { isBanditStatus } from '../src/lib/components/musicBanditStatus.js'

const arm = { title: 'Playlist', period: 'evening', alpha: 2.5, beta: 1, mean: 0.714 }
const status = { arm_count: 8, total_selections: 0, top_arms: { relax: { any: [arm] } } }
assert.equal(isBanditStatus(status), true)
assert.equal(isBanditStatus({ arm_count: 0, total_selections: 0, top_arms: {} }), true)
const invalid = [
  null, [], {},
  ...[-1, 1.5, Infinity, NaN, Number.MAX_SAFE_INTEGER + 1, '1'].map(arm_count => ({ ...status, arm_count })),
  ...[-1, 1.5, Infinity, NaN, Number.MAX_SAFE_INTEGER + 1, null].map(total_selections => ({ ...status, total_selections })),
  ...[null, [], { relax: null }, { relax: [] }, { relax: {} }, { relax: { any: null } },
    { relax: { any: [] } }, { relax: { any: Array(6).fill(arm) } },
    { relax: { any: [null] } }, { relax: { any: [[]] } }, { '': { any: [arm] } },
    { relax: { '': [arm] } }].map(top_arms => ({ ...status, top_arms })),
  ...[null, '', '  ', 3].flatMap(value => [
    { ...arm, title: value }, { ...arm, period: value },
  ]).map(row => ({ ...status, top_arms: { relax: { any: [row] } } })),
  ...[0, -1, Infinity, NaN, '1', null].flatMap(value => [
    { ...arm, alpha: value }, { ...arm, beta: value },
  ]).map(row => ({ ...status, top_arms: { relax: { any: [row] } } })),
  ...[-0.1, 1.1, Infinity, NaN, '0.5', null].map(mean => ({ ...status, top_arms: { relax: { any: [{ ...arm, mean }] } } })),
  { ...status, arm_count: 0 },
  { ...status, top_arms: {} },
]
for (const value of invalid) assert.equal(isBanditStatus(value), false, JSON.stringify(value))
console.log(`Bandit status: ${invalid.length + 2} assertions passed`)
