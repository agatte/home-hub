<script>
  import { onMount } from 'svelte'
  let opened = false
  let message = ''
  onMount(() => {
    let active = true
    let pending = false
    async function check() {
      if (pending || document.hidden) return
      pending = true
      try {
        const response = await fetch('/api/guest/bar/menu', { cache: 'no-store', signal: AbortSignal.timeout(8000) })
        if (!response.ok) throw new Error()
        const menu = await response.json()
        if (!active) return
        if (menu.active === true) opened = true
        message = menu.active === true && menu.last_call ? 'Last call · The bar is closing soon' :
          opened && menu.active === false ? 'The bar has closed · Thanks for joining us!' : ''
      } catch { message = '' }
      finally { pending = false }
    }
    void check()
    const timer = setInterval(check, 12000)
    document.addEventListener('visibilitychange', check)
    return () => { active = false; clearInterval(timer); document.removeEventListener('visibilitychange', check) }
  })
</script>
{#if message}<div role="status"><a href="/guest/bar">{message} →</a></div>{/if}
<style>
  div {position:sticky;top:8px;z-index:3;margin-bottom:16px}
  a {display:block;padding:15px 18px;background:#fff0cb;color:#61350f;font-weight:650;border-radius:14px}
</style>
