import { defineConfig } from 'vitest/config'
import { svelte } from '@sveltejs/vite-plugin-svelte'
import path from 'node:path'

export default defineConfig({
  plugins: [svelte({ hot: false })],
  resolve: {
    alias: {
      // Match the SvelteKit alias so imports like '$lib/foo' resolve in tests.
      $lib: path.resolve('./src/lib'),
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./tests/unit/setup.js'],
    include: ['tests/unit/**/*.test.{js,ts,svelte.test.js}'],
    // Don't try to scan the e2e folder.
    // Browser-runtime mount tests run separately via vitest.hue-browser.config.js.
    // Keep existing suites on their established SSR resolution semantics.
    exclude: ['tests/e2e/**', 'node_modules/**', 'build/**', '.svelte-kit/**', 'tests/unit/components/HistoryDrawer.test.js', 'tests/unit/components/NarrativeCard.test.js', 'tests/unit/components/HueAppHold.test.js', 'tests/unit/components/PiholeCard.test.js', 'tests/unit/components/RemediationStatusCard.test.js', 'tests/unit/quietAtlasSceneTools.test.js', 'tests/unit/quietAtlasCustomSceneEditor.test.js', 'tests/unit/quietAtlasSettingsDisclosure.test.js', 'tests/unit/guestOwnerReturn.test.js', 'tests/unit/listeningChoices.test.js', 'tests/unit/classicBookmark.test.js', 'tests/unit/householdAppAccess.test.js', 'tests/unit/guestWelcome.test.js', 'tests/unit/journalWorkspace.test.js', 'tests/unit/personalizationWorkspace.test.js', 'tests/unit/brightnessAcceptanceFeedback.test.js', 'tests/unit/components/DashboardModalAvailability.test.js', 'tests/unit/components/GuestWifiWidget.test.js', 'tests/unit/components/SceneBrowser.test.js', 'tests/unit/components/PrepareSonosAction.test.js', 'tests/unit/components/AssistedPlayAction.test.js'],
  },
})
