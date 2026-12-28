// @vitest-environment node
// @ts-ignore -- This frontend project does not include the Node type declarations.
import { readFileSync } from 'node:fs'
import { expect, it } from 'vitest'

it('ships the advertised install icons and uses one for the Apple touch icon', () => {
  const manifest = JSON.parse(readFileSync('static/manifest.json', 'utf8'))
  const html = readFileSync('src/app.html', 'utf8')
  for (const size of [192, 512]) {
    const icon = manifest.icons.find(item => item.sizes === `${size}x${size}`)
    expect(icon.type).toBe('image/png')
    const png = readFileSync(`static${icon.src}`)
    expect(png.subarray(0, 8).toString('hex')).toBe('89504e470d0a1a0a')
    expect([png.readUInt32BE(16), png.readUInt32BE(20)]).toEqual([size, size])
  }
  const touch = html.match(/rel="apple-touch-icon" href="%sveltekit\.assets%([^"]+)"/)?.[1]
  expect(manifest.icons.map(item => item.src)).toContain(touch)
})
