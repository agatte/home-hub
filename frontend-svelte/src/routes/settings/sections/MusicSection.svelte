<script>
  import { Music } from 'lucide-svelte'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import ModePlaylistMapper from '$lib/components/ModePlaylistMapper.svelte'
</script>

<SettingsSection
  title="Music"
  description="Choose Sonos favorites for each mode. Vibe tags help HomeHub choose between them. Auto allows playback when the mode changes."
  icon={Music}
  flush
>
  <ModePlaylistMapper />
</SettingsSection>
