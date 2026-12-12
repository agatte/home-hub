// Smoke tests against the live dashboard.
//
// Run locally with the FastAPI server up on :8000:
//   python run.py
// then in another shell:
//   cd frontend-svelte && npm run test:e2e
//
// Set PLAYWRIGHT_BASE_URL to target a different test environment.
//
// These tests are NOT in the GitHub Actions CI pipeline — running them
// requires a live backend, which CI doesn't currently spin up.

import { test, expect } from '@playwright/test'

test.describe('dashboard smoke', () => {
  test('home page loads with Home active in the primary navigation', async ({ page }) => {
    await page.goto('/')
    const nav = page.getByRole('navigation', { name: 'Primary navigation', exact: true })
    const home = nav.getByRole('link', { name: 'Home', exact: true })
    await expect(home).toBeVisible({ timeout: 10_000 })
    await expect(home).toHaveAttribute('href', '/')
    await expect(home).toHaveAttribute('aria-current', 'page')
    await expect(page.getByRole('main', { name: 'HomeHub Home', exact: true })).toBeVisible()
  })

  test('settings route renders', async ({ page }) => {
    await page.goto('/settings')
    const settings = page.getByRole('main', { name: 'HomeHub settings', exact: true })
    await expect(settings.getByRole('heading', { name: 'Settings', exact: true, level: 1 })).toBeVisible()
  })

  test('music route renders', async ({ page }) => {
    await page.goto('/music')
    const music = page.getByRole('main', { name: 'HomeHub Music', exact: true })
    await expect(music.getByRole('heading', { name: 'Music', exact: true, level: 1 })).toBeVisible()
  })

  test('analytics route renders', async ({ page }) => {
    await page.goto('/analytics')
    const insights = page.getByRole('main', { name: 'HomeHub Insights', exact: true })
    await expect(insights.getByRole('heading', { name: 'System analysis', exact: true, level: 2 })).toBeVisible()
  })

  test('/health returns JSON with status: healthy', async ({ request }) => {
    const res = await request.get('/health')
    expect(res.ok()).toBe(true)
    const body = await res.json()
    expect(body.status).toBe('healthy')
    // New fields shipped in def9606 — verify they survived deploy.
    expect(body).toHaveProperty('event_logger_drops')
    expect(body).toHaveProperty('event_logger_overflow')
    expect(body).toHaveProperty('event_logger_queue_depth')
  })
})
