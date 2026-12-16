import { chromium } from '@playwright/test'
import assert from 'node:assert/strict'

const browser = await chromium.launch(process.env.PREVIEW_BROWSER ? { channel: process.env.PREVIEW_BROWSER } : {})
try {
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } })
  const origin = 'http://127.0.0.1:4176'
  const unexpected = []
  page.on('pageerror', error => unexpected.push(error.message))
  page.on('console', msg => { if (msg.type() === 'error') unexpected.push(msg.text()) })
  page.on('websocket', socket => {
    if (!socket.url().startsWith('ws://127.0.0.1:4176/?')) unexpected.push(socket.url())
  })
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin !== origin || /^\/(api|ws|health|static)\b/.test(url.pathname) ||
        /\/(init\.js|sonos\.js|api\.js|HueAppHold\.svelte|hueAppHold\.js)$/.test(url.pathname)) {
      unexpected.push(url.pathname)
      return route.abort()
    }
    return route.continue()
  })
  page.setDefaultTimeout(5000)
  const click = name => page.getByRole('button', { name, exact: true }).click()
  try {
    await page.goto(origin)
    await click('Turn on')
    await page.getByText('6 of 6 lights on').waitFor()
    await page.getByRole('combobox').selectOption('kitchen')
    await click('Both off')
    await page.getByText('4 of 6 lights on').waitFor()
    await click('Individually')
    assert.equal(await page.getByRole('button', { name: 'Turn on' }).count(), 2)
    await page.getByLabel('Online').uncheck()
    await page.getByText(/HomeHub is disconnected/).waitFor()
    await click('Reset lights')
    await page.getByText('5 of 6 lights on').waitFor()
    await click('Music')
    const firstTrack = page.getByRole('button', { name: /^Open music player: Afterglow\b/ })
    const nextTrack = page.getByRole('button', { name: /^Open music player: Northbound\b/ })
    const player = page.getByRole('dialog', { name: 'Music player' })
    const volume = player.getByRole('slider')
    await firstTrack.click()
    await player.waitFor()
    assert.equal(await volume.inputValue(), '36')
    await click('Play')
    await click('Pause')
    await click('Next')
    await player.getByRole('heading', { name: 'Northbound' }).waitFor()
    await volume.press('ArrowRight')
    await page.keyboard.press('Escape')
    await player.waitFor({ state: 'hidden' })

    // Reopen to verify the command changed the store, not just the slider DOM.
    await nextTrack.click()
    assert.equal(await volume.inputValue(), '37')
    await player.getByRole('button', { name: 'Close music player' }).click()
    await page.getByLabel('Online').uncheck()
    await page.getByRole('button', { name: /^Open music player:/ }).waitFor({ state: 'hidden' })
    await page.getByLabel('Online').check()
    await click('Reset music')
    await firstTrack.click()
    await player.getByRole('button', { name: 'Play', exact: true }).waitFor()
    assert.equal(await volume.inputValue(), '36')
    await page.keyboard.press('Escape')
    await click('Lighting')
    await page.getByText('5 of 6 lights on').waitFor()
    await page.setViewportSize({ width: 1280, height: 800 })
    await click('Wide')
    await page.getByRole('combobox').selectOption('plant')
    await page.getByText(/holds are unavailable/).waitFor()
    await page.reload()
    await page.getByRole('heading', { name: 'Bedroom', exact: true }).waitFor()
  } finally {
    assert.deepEqual(unexpected, [])
  }
} finally {
  await browser.close()
}
