<script>
  import { Volume2 } from 'lucide-svelte'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import AmbientSettings from '$lib/components/AmbientSettings.svelte'
</script>

<SettingsSection
  title="Audio"
  description="Choose ambient sounds and volume levels for Sonos."
  icon={Volume2}
  flush
>
  <AmbientSettings />
</SettingsSection>
