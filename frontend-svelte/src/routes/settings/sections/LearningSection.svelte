<script>
  import { Brain } from 'lucide-svelte'
  import SettingsSection from '$lib/components/settings/SettingsSection.svelte'
  import LearnedLightingCard from '$lib/components/LearnedLightingCard.svelte'
  import LearnedRulesCard from '$lib/components/LearnedRulesCard.svelte'
  import RuleSuggestionHistoryCard from '$lib/components/RuleSuggestionHistoryCard.svelte'
  import RemediationStatusCard from '$lib/components/RemediationStatusCard.svelte'
</script>

<SettingsSection
  title="Learning"
  description="Stored lighting preferences, learned routines, and suggestion history."
  icon={Brain}
  flush
>
  <div class="learning-stack">
    <LearnedLightingCard />
    <LearnedRulesCard />
    <RuleSuggestionHistoryCard />
    <RemediationStatusCard />
  </div>
</SettingsSection>

<style>
  .learning-stack {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
</style>
