import { reportedCount } from '../../src/lib/barSummary.js'

for (const [value, expected] of [[0, 0], [7, 7], [-1, null], [1.5, null], [NaN, null], [Infinity, null], ['2', null], [null, null], [undefined, null]]) {
  if (!Object.is(reportedCount(value), expected)) throw new Error(`Unexpected count for ${String(value)}`)
}
console.log('barSummary count checks passed')
