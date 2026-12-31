<script>
  import '$lib/styles/global.css'
  import '$lib/styles/homehub-surface.css'
  import { page } from '$app/stores'
  import GuestPartyNotice from '$lib/components/GuestPartyNotice.svelte'
  import GuestOwnerReturn from '$lib/components/GuestOwnerReturn.svelte'
  import GuestBottomNav from '$lib/components/GuestBottomNav.svelte'

  /** @type {any} */
  export let data = undefined
  /** @type {any} */
  export let params = undefined
  data; params;

</script>

<div class="guest-shell">
  <div class="guest-frame">
    <GuestOwnerReturn />
    <header class="guest-brand">
      <a href="/guest" aria-label="HomeHub guest welcome">Home<span>Hub</span></a>
      <span class="guest-edition">Guest guide</span>
    </header>
    {#if !$page.url.pathname.startsWith('/guest/bar')}<GuestPartyNotice />{/if}
    <slot />
  </div>
  <GuestBottomNav />
</div>

<style>
  .guest-shell {
    --guest-canvas:#141b18;--guest-surface:linear-gradient(145deg,#26312b,#202823);
    --guest-ink:#f5f0e6;--guest-muted:#c3c9bd;--guest-gold:#e4c99e;
    --guest-line:rgba(229,220,197,.17);--guest-display:Georgia,"Times New Roman",serif;
    --font-display:var(--guest-display);--font-body:system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;
    --accent:var(--guest-gold);--text-primary:var(--guest-ink);--text-secondary:var(--guest-muted);--text-muted:var(--guest-muted);
    --bg-primary:var(--guest-canvas);--bg-secondary:#202823;--bg-card:#26312b;--border:var(--guest-line);
    min-height:100vh;min-height:100dvh;width:100%;color:var(--guest-ink);font-family:var(--font-body);
    background:radial-gradient(ellipse at 80% 0%,rgba(125,133,88,.15),transparent 45%),var(--guest-canvas);
    padding:clamp(18px,4vw,42px) max(14px,env(safe-area-inset-right)) calc(112px + env(safe-area-inset-bottom)) max(14px,env(safe-area-inset-left));
    box-sizing:border-box;
  }
  .guest-frame {max-width:1000px;margin:0 auto;min-width:0;}
  .guest-brand {display:flex;align-items:center;justify-content:space-between;gap:10px;padding:5px 2px 19px;}
  .guest-brand a {display:inline-flex;align-items:center;min-height:44px;color:var(--guest-ink);font-size:19px;font-weight:650;letter-spacing:-.04em;text-decoration:none;}
  .guest-brand a span {color:var(--guest-gold);}
  .guest-edition {color:var(--guest-gold);font-size:10px;letter-spacing:.15em;text-transform:uppercase;font-weight:750;}
  .guest-shell :global(a:focus-visible),.guest-shell :global(button:focus-visible) {outline:3px solid var(--guest-gold);outline-offset:3px;}
  :global(body) {margin:0;}

  .guest-frame > :global(.guest-page) {
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 18px;
  }
  .guest-frame :global(.guest-header) { text-align: left; margin-bottom: 4px; padding: 4px 2px 8px; }
  .guest-frame :global(.guest-subtitle) {
    font-size: 14px;
    color: var(--guest-muted);
    margin: 0;
  }
  .guest-frame :global(.guest-card) {
    border: 1px solid var(--guest-line);
    border-radius: 20px;
    padding: clamp(17px, 4vw, 26px);
    backdrop-filter: blur(12px);
  }
  .guest-frame :global(:where(.guest-card) > .card-head) {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 14px;
    color: var(--guest-ink);
  }
  .guest-frame :global(:where(.guest-card) > .card-head > h2) {
    font-family: var(--font-display);
    font-size: 22px;
    margin: 0;
    letter-spacing: 0.04em;
    color: var(--guest-ink);
    flex: 1;
  }
  .guest-frame :global(:where(.guest-card) > .muted) {
    font-size: 14px;
    color: var(--guest-muted);
    margin: 0;
  }
</style>
