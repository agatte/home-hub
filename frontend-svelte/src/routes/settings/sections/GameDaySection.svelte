<script>
  import { Trophy } from 'lucide-svelte'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import GameDayTestGrid from '$lib/components/settings/GameDayTestGrid.svelte'
</script>

<SettingsSection
  title="Game Day"
  description="Each test sends a real event to HomeHub. Check the lights and sound in the room before running another test."
  icon={Trophy}
>
  <GameDayTestGrid />
</SettingsSection>
