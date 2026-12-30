<script>
  import { onMount, tick } from 'svelte'
  import { ArrowLeft, ArrowRight, Check, Music, Wine } from 'lucide-svelte'
  import { reportedCount } from '$lib/barSummary.js'

  const receiptKey = 'homehub.guest.bar.order'
  const labels = {
    pending: 'Order received',
    making: 'Being made',
    ready: 'Ready for pickup',
    delivered: 'Enjoy your drink!',
    cancelled: 'Order cancelled'
  }
  /** @typedef {{id:number,name:string,category?:string,glass_type?:string}} Drink */
  /** @type {{active:boolean,session_id:number,name:string,last_call:boolean,recipes:Drink[]} | null} */
  let menu = null
  /** @type {{total_bottles?:number,makeable_count?:number,suggested?:{name?:string}} | null} */
  let summary = null
  /** @type {Drink | null} */
  let selected = null
  /** @type {{id:number,recipe_name:string,status:string} | null} */
  let order = null
  let receipt = 0
  let search = ''
  let name = ''
  let notes = ''
  let sending = false
  let expired = false
  let error = ''
  let notice = ''
  let version = 0
  /** @type {ReturnType<typeof setTimeout>} */
  let timer
  /** @type {HTMLElement} */
  let top
  $: matches = (menu?.recipes ?? []).filter(drink =>
    [drink.name, drink.category, drink.glass_type].join(' ').toLowerCase().includes(search.trim().toLowerCase()))

  // Save just the numeric order reference. The gateway checks ownership on every read.
  function remember(id) {
    receipt = id
    try { sessionStorage.setItem(receiptKey, String(id)) } catch { /* Optional across visits. */ }
  }

  function expire() {
    expired = true
    selected = order = menu = summary = null
    notes = name = search = notice = error = ''
    remember(0)
  }

  async function request(path, options = {}) {
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 9000)
    try {
      const res = await fetch('/api/guest/bar' + path, { cache: 'no-store', signal: controller.signal, ...options })
      if (!res.ok) throw res
      return await res.json()
    } finally {
      clearTimeout(timeout)
    }
  }

  function validOrder(value) {
    return Number.isSafeInteger(value?.id) && value.id > 0 &&
      typeof value.recipe_name === 'string' && Object.hasOwn(labels, value.status)
  }

  function schedule() {
    clearTimeout(timer)
    if (expired || document.hidden || sending) return
    timer = setTimeout(refresh, receipt ? 5000 : 15000)
  }

  async function refresh() {
    if (sending || expired || document.hidden) return
    clearTimeout(timer)
    const epoch = ++version
    try {
      if (receipt) {
        const progress = await request('/orders/' + receipt)
        if (epoch !== version) return
        if (!validOrder(progress) || progress.id !== receipt) throw new Error()
        order = progress
      } else {
        // The LAN preview has only the read-only card. Never open a host URL.
        const next = await request('/menu').catch(reason => {
          if (reason.status !== 403) throw reason
          return null
        })
        if (epoch !== version) return
        if (typeof next?.active !== 'boolean') {
          const { bar_summary } = await request('')
          if (epoch !== version) return
          if (!bar_summary || typeof bar_summary !== 'object' || Array.isArray(bar_summary)) throw new Error()
          summary = bar_summary
          menu = selected = null
        } else {
          if (next.active && (!Number.isSafeInteger(next.session_id) || !Array.isArray(next.recipes))) throw new Error()
          if (!next.active || menu?.session_id !== next.session_id ||
              (selected && !next.recipes.some(drink => drink.id === selected?.id))) {
            selected = null
            search = notes = ''
          }
          menu = next.active ? next : { ...next, recipes: [] }
          summary = null
        }
      }
      error = ''
    } catch (reason) {
      if (epoch !== version) return
      const code = reason instanceof Response ? reason.status : 0
      if (code === 401 || code === 403) expire()
      else if (code === 404 && receipt) {
        remember(0)
        order = null
        notice = 'That order is no longer available. Check with your host.'
        return void refresh()
      } else {
        error = code === 429 ? 'Give it a moment. We’ll check again soon.' :
          receipt ? 'Unable to update your drink. Reconnecting…' : 'The menu is unavailable. Reconnecting…'
      }
    } finally {
      if (epoch === version) schedule()
    }
  }

  onMount(() => {
    try {
      const saved = Number(sessionStorage.getItem(receiptKey))
      if (Number.isSafeInteger(saved) && saved > 0) receipt = saved
    } catch { /* Storage is optional. */ }
    function visibility() {
      clearTimeout(timer)
      if (!document.hidden) void refresh()
    }
    document.addEventListener('visibilitychange', visibility)
    void refresh()
    return () => {
      version++
      clearTimeout(timer)
      document.removeEventListener('visibilitychange', visibility)
    }
  })

  async function show(drink) {
    selected = drink
    notes = notice = ''
    await tick()
    top.focus()
  }

  function backToMenu() {
    remember(0)
    order = selected = menu = null
    notice = error = ''
    void refresh()
    top.focus()
  }

  async function submit() {
    if (!selected || !menu?.active || !name.trim() || error || sending || receipt) return
    sending = true
    notice = ''
    clearTimeout(timer)
    const epoch = ++version
    try {
      const result = await request('/orders', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: menu.session_id,
          recipe_id: selected.id,
          guest_name: name.trim(),
          notes: notes.trim() || null
        })
      })
      if (!validOrder(result)) throw new Error()
      // A switch to Music & lights can unmount this page during the POST.
      // Preserve the ticket for the return visit without touching the old DOM.
      remember(result.id)
      if (epoch !== version) return
      order = result
      menu = selected = null
      notes = search = ''
      top.focus()
    } catch (reason) {
      if (epoch !== version) return
      const code = reason instanceof Response ? reason.status : 0
      if (code === 401 || code === 403) expire()
      else if (code === 409) {
        selected = menu = null
        sending = false
        notice = 'The menu changed. Please choose again.'
        void refresh()
      } else {
        notice = code === 429 ? 'Please wait a few seconds before sending another order.' :
          'We couldn’t confirm your order. Check with your host before trying again.'
      }
    } finally {
      if (epoch === version) {
        sending = false
        schedule()
      }
    }
  }
</script>

<svelte:head><title>The bar — HomeHub</title></svelte:head>

<main class="guest-page">
  <header class="guest-header">
    <h1 bind:this={top} tabindex="-1">The bar.</h1>
    <a href="/guest/vibe"><Music size={16} /> Music &amp; lights</a>
  </header>

  {#if expired}
    <p role="alert">Guest access has ended. Ask your host for a new invitation.</p>
  {:else}
    {#if error}<p role="alert">{error} <button class="link" on:click={refresh}>Retry</button></p>{/if}
    {#if notice}<p role="status">{notice}</p>{/if}
    {#if order}
      <section class="guest-card ticket" role="status">
        <p class="eyebrow">Your order</p>
        <h2>{order.recipe_name}</h2>
        <strong>{labels[order.status]}</strong>
        {#if order.status === 'ready'}
          <p>Come pick it up at the bar.</p>
        {:else if order.status === 'pending' || order.status === 'making'}
          <p>We’ll update this page when your drink is ready.</p>
        {/if}
        {#if order.status === 'delivered' || order.status === 'cancelled'}
          <button class="primary" on:click={backToMenu}>Back to menu <ArrowRight size={18} /></button>
        {/if}
      </section>
    {:else if menu?.active}
      {#if menu.last_call}<p class="last" role="status">Last call · Place your final order soon.</p>{/if}
      {#if selected}
        <form class="guest-card ticket" on:submit|preventDefault={submit}>
          <button type="button" class="link" disabled={sending} on:click={() => show(null)}><ArrowLeft size={16} /> All drinks</button>
          <h2>{selected.name}</h2>
          <label>Your name
            <input bind:value={name} maxlength="80" autocomplete="given-name" required disabled={sending} />
          </label>
          <label>Requests (optional)
            <textarea bind:value={notes} rows="2" placeholder="Less sweet, extra ice…" maxlength="300" disabled={sending}></textarea>
          </label>
          <button class="primary" disabled={!name.trim() || sending || !!error}>
            {#if sending}Sending…{:else}<Check size={18} /> Place order{/if}
          </button>
        </form>
      {:else}
        <section class="guest-card list">
          <p class="eyebrow">{menu.name || 'Tonight’s menu'}</p>
          <h2>Choose a drink</h2>
          {#if menu.recipes.length > 8}
            <input type="search" aria-label="Find a drink" placeholder="Find a drink…" bind:value={search} />
          {/if}
          {#each matches as drink (drink.id)}
            <button class="drink" on:click={() => show(drink)} disabled={!!error}>
              <span>{drink.name}<small>{[drink.category, drink.glass_type].filter(Boolean).join(' · ')}</small></span>
              <ArrowRight size={18} />
            </button>
          {:else}
            <p class="muted">{search ? 'No matches. Try another name.' : 'Your host is preparing the menu.'}</p>
          {/each}
        </section>
      {/if}
    {:else if menu}
      <section class="guest-card ticket">
        <Wine size={24} />
        <h2>The bar is closed</h2>
        <p>The menu will appear here when your host opens the bar.</p>
      </section>
    {:else if summary}
      <section class="guest-card ticket">
        <h2>Behind the bar</h2>
        <p><strong>{reportedCount(summary.total_bottles) ?? '—'}</strong> bottles ·
          <strong>{reportedCount(summary.makeable_count) ?? '—'}</strong> drinks you can make</p>
        {#if summary.suggested?.name}<p>Try {summary.suggested.name}</p>{/if}
        <p>Open your host’s guest invitation on your phone to order.</p>
      </section>
    {:else if !error}
      <p role="status">{receipt ? 'Checking your order…' : 'Checking the menu…'}</p>
    {/if}
  {/if}
</main>

<style>
  .guest-page {max-width:540px;overflow-wrap:anywhere}
  .guest-header {display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
  h1,h2 {font-family:var(--font-display);font-weight:400;letter-spacing:-.035em;line-height:1.06;margin:0}
  h1 {font-size:clamp(36px,8vw,58px);outline:none}
  h2 {font-size:clamp(28px,6vw,38px)}
  p {margin:0;line-height:1.55;color:var(--guest-muted)}
  .eyebrow {font-size:11px;letter-spacing:.15em;text-transform:uppercase;font-weight:700;color:var(--guest-gold)}
  .guest-card {background:radial-gradient(ellipse at top right,#53352a6b,transparent 50%),linear-gradient(145deg,#382d26,#222b24)}
  .ticket {display:grid;gap:16px;grid-template-columns:minmax(0,1fr)}
  button,a {display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;color:var(--guest-gold);
    font:inherit;font-weight:600;background:none;border:none;padding:0;text-decoration:none;cursor:pointer}
  a,.link {font-size:14px;justify-self:start}
  button:disabled {cursor:default;opacity:.6}
  .primary {background:var(--guest-gold);color:#263027;border-radius:14px;min-height:52px}
  .last {border-left:3px solid var(--guest-gold);padding:8px 14px;color:var(--guest-gold);background:#e4c99e11}
  .drink {width:100%;justify-content:space-between;text-align:left;border-top:1px solid var(--guest-line);padding:16px 0}
  .drink span {font:400 22px/1.2 var(--font-display);color:var(--guest-ink);min-width:0}
  .drink :global(svg) {flex-shrink:0}
  small {display:block;text-transform:capitalize;font:400 13px/1.35 var(--font-body);color:var(--guest-muted);margin-top:4px}
  .list h2 {margin:6px 0 20px}
  .list input {margin-bottom:16px}
  label {font-size:14px;display:grid;gap:7px}
  input,textarea {font:400 16px/1.4 var(--font-body);display:block;width:100%;min-width:0;box-sizing:border-box;
    padding:12px;border-radius:12px;background:#131a17;color:var(--guest-ink);border:1px solid #e4c99e5e}
  input::placeholder,textarea::placeholder {color:var(--guest-muted)}
  input:focus,textarea:focus {outline:2px solid var(--guest-gold);outline-offset:2px}
</style>
