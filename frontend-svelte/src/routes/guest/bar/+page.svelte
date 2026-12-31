<script>
  import { onMount, tick } from 'svelte'
  import { ArrowLeft, ArrowRight, Check, Music, Wine } from 'lucide-svelte'
  import { reportedCount } from '$lib/barSummary.js'

  const receiptKey = 'homehub.guest.bar.order'
  const stages = ['pending', 'making', 'ready', 'delivered']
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
  /** @type {{total_bottles?:number,makeable_count?:number,suggested?:{name?:string},stale?:boolean} | null} */
  let summary = null
  /** @type {Drink | null} */
  let selected = null
  /** @type {{id:number,recipe_name:string,status:string} | null} */
  let order = null
  let receipt = 0
  let mocktails = false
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
    (!mocktails || drink.category === 'mocktail') &&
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

  function refusedMenu(value) {
    return value?.stale === true || (value?.status !== undefined && value.status !== 'ok')
  }

  function validOrder(value) {
    return Number.isSafeInteger(value?.id) && value.id > 0 &&
      typeof value.recipe_name === 'string' && Object.hasOwn(labels, value.status)
  }

  function schedule() {
    clearTimeout(timer)
    if (expired || document.hidden || sending) return
    timer = setTimeout(refresh, receipt ? 5000 : 8000)
  }

  async function refresh() {
    if (sending || expired || document.hidden) return
    clearTimeout(timer)
    const epoch = ++version
    try {
      if (receipt) {
        const progress = await request('/orders/' + receipt)
        if (epoch !== version) return
        if (!validOrder(progress) || progress.id !== receipt || progress.stale === true) throw new Error()
        order = progress
        // Tickets do not include party state. A menu failure must never discard a receipt.
        const state = await request('/menu').catch(reason => {
          if (epoch === version && [401, 403].includes(reason.status)) expire()
          return null
        })
        if (epoch !== version || expired) return
        if (!refusedMenu(state) && (state?.active === false ||
            (state?.active === true && Number.isSafeInteger(state.session_id) && state.session_id > 0))) {
          menu = state
        } else {
          menu = null
          error = 'Party status unavailable. Checking again soon.'
          return
        }
      } else {
        // The LAN preview has only the read-only card. Never open a host URL.
        const next = await request('/menu').catch(reason => {
          if (reason.status !== 403) throw reason
          return null
        })
        if (epoch !== version) return
        if (refusedMenu(next)) throw new Error()
        if (typeof next?.active !== 'boolean') {
          const { bar_summary, status } = await request('')
          if (epoch !== version) return
          if (status !== undefined && status !== 'ok') throw new Error()
          if (!bar_summary || typeof bar_summary !== 'object' || Array.isArray(bar_summary)) throw new Error()
          summary = bar_summary
          menu = selected = null
        } else {
          if (next.active && (!Number.isSafeInteger(next.session_id) || next.session_id <= 0 || !Array.isArray(next.recipes))) throw new Error()
          if (!next.active || menu?.session_id !== next.session_id ||
              (selected && !next.recipes.some(drink => drink.id === selected?.id))) {
            selected = null
            mocktails = false
            search = notes = ''
            if (menu?.session_id !== next.session_id) name = ''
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
        order = menu = selected = null
        error = ''
        notice = 'That order is no longer available. Check with your host.'
        return void refresh()
      } else {
        error = code === 429 ? 'Give it a moment. We’ll check again soon.' :
          receipt ? 'Unable to update your drink. Reconnecting…' :
          summary ? 'The bar report couldn’t refresh. Ask your host what’s available.' :
          'The menu is unavailable. Reconnecting…'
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
      selected = null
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

<main class="guest-page bar-menu">
  <header class="guest-header">
    <h1 bind:this={top} tabindex="-1">Home Bar</h1>
    <a href="/guest/vibe"><Music size={16} /> Music &amp; lights</a>
  </header>

  {#if expired}
    <p role="alert">Guest access has ended. Ask your host for a new invitation.</p>
  {:else}
    {#if error}<p role="alert">{error} <button class="link" on:click={refresh}>Retry</button></p>{/if}
    {#if notice}<p role="status">{notice}</p>{/if}
    {#if !error && menu?.active && menu.last_call}
      <p class="last" role="status"><strong>Last call</strong> · The bar is closing soon. {order ? 'Check your ticket for pickup.' : 'Place your final order now.'}</p>
    {:else if !error && menu && !menu.active && order}
      <p class="last" role="status"><strong>The bar is closed</strong> · Thanks for joining us! Unfinished orders have been cancelled.</p>
    {/if}
    {#if order}
      <section class="guest-card ticket" role="status">
        <p class="eyebrow">{error ? 'Last reported order' : 'Your order'}</p>
        <h2>{order.recipe_name}</h2>
        {#if order.status !== 'cancelled'}
          <ol aria-label="Drink progress">
            {#each stages as stage, i}
              <li class:reached={i <= stages.indexOf(order.status)}
                aria-current={stage === order.status ? 'step' : undefined}>{['Sent', 'Making', 'Ready', 'Served'][i]}</li>
            {/each}
          </ol>
        {/if}
        {#if !error}<strong>{labels[order.status]}</strong>{/if}
        {#if error}
          <p>Check with your host for the latest status.</p>
        {:else if menu?.active === false}
          <p>Ordering has ended.</p>
        {:else if order.status === 'ready'}
          <p>Come pick it up at the bar.</p>
        {:else if order.status === 'pending' || order.status === 'making'}
          <p>We’ll update this page when your drink is ready.</p>
        {/if}
        {#if order.status === 'delivered' || order.status === 'cancelled'}
          <button class="primary" on:click={backToMenu}>Back to menu <ArrowRight size={18} /></button>
        {/if}
      </section>
    {:else if error && menu}
      <p>The menu may have changed. Refresh before ordering.</p>
    {:else if menu?.active}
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
        <section class="list">
          <div class="banner">
            <p class="eyebrow">{menu.name || 'Tonight’s menu'}</p>
            <h2>Choose a drink</h2>
            <svg aria-hidden="true" viewBox="0 0 110 120">
              <path d="M8 119Q40 35 94 6" stroke="#efc181" stroke-width="2" fill="none"/>
              <path d="M36 69Q7 44 41 4Q58 40 36 69M54 44Q83 11 109 33Q82 55 54 44" fill="#739579"/>
              <circle cx="73" cy="80" r="32" fill="#e89c48" stroke="#ffd081" stroke-width="4"/>
              <circle cx="73" cy="80" r="27" fill="none" stroke="#ffdda1" stroke-width="2"/>
              <path d="M73 53v54M46 80h54M54 61l38 38M54 99l38-38" stroke="#ffdda1" stroke-width="2"/>
            </svg>
          </div>
          {#if menu.recipes.length}
            <div class="filters">
              <input type="search" aria-label="Find a drink" placeholder="Find a drink…" bind:value={search} />
              {#if mocktails || menu.recipes.some(drink => drink.category === 'mocktail')}
                <button aria-pressed={mocktails} on:click={() => mocktails = !mocktails}>Mocktails</button>
              {/if}
            </div>
          {/if}
          <div class="cards">
            {#each matches as drink (drink.id)}
              <button class="drink" on:click={() => show(drink)} disabled={!!error}>
                <i class:fresh={drink.category === 'mocktail'} aria-hidden="true"><Wine size={26} /></i>
                <span>{drink.name}<small>{[drink.category, drink.glass_type].filter(Boolean).join(' · ')}</small></span>
                <ArrowRight size={18} />
              </button>
            {:else}
              {#if menu.recipes.length}
                <p role="status">No matching drinks. <button class="link" on:click={() => { search = ''; mocktails = false }}>Clear filters</button></p>
              {:else}
                <p role="status">Your host is preparing the menu.</p>
              {/if}
            {/each}
          </div>
        </section>
      {/if}
    {:else if menu}
      <section class="guest-card ticket" role="status">
        <Wine size={24} />
        <h2>The bar is closed</h2>
        <p>Ordering has ended. Thanks for joining us!</p>
      </section>
    {:else if summary && (summary.stale === true || error)}
      <section class="guest-card ticket">
        <h2>Last bar report</h2>
        <p><strong>{reportedCount(summary.total_bottles) ?? '—'}</strong> bottles</p>
        {#if !error}<p role="status">The bar couldn’t refresh. Ask your host what’s available.</p>{/if}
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
  :global(.app-shell .app:has(.guest-shell main.bar-menu)) {padding:0;background:#faf6ee;max-width:none}
  :global(.app-shell .app .guest-shell:has(main.bar-menu)) {
    --guest-ink:#362330;--guest-muted:#685855;--guest-gold:#80521f;--guest-line:#e5dacf;
    background:#faf6ee;color-scheme:light;
  }
  :global(.guest-shell:has(.bar-menu) .guest-nav) {
    --guest-ink:#fff9ec;--guest-muted:#f1e7dc;--guest-gold:#ffda97;background:#362331;
  }
  .bar-menu {max-width:880px;overflow-wrap:anywhere;--guest-ink:#362330;--guest-muted:#685855;--guest-gold:#80521f;color:var(--guest-ink);background:#faf6ee}
  .guest-header,.filters {display:flex;align-items:center;justify-content:space-between;gap:10px}
  .guest-header {flex-wrap:wrap}
  h1,h2 {font:400 30px/1.12 var(--font-display);letter-spacing:-.025em;margin:0}
  h1 {font-size:25px;outline:none}
  p {margin:0;line-height:1.5;color:var(--guest-muted)}
  .eyebrow {font-size:12px;letter-spacing:.12em;text-transform:uppercase;font-weight:700;color:var(--guest-gold)}
  .banner {position:relative;background:linear-gradient(110deg,#362331,#643947);color:#fff9ec;border-radius:22px;padding:26px 100px 26px 20px;overflow:hidden}
  .banner svg {position:absolute;right:0;top:50%;transform:translateY(-50%);width:100px}
  .banner .eyebrow {color:#ffda97;margin-bottom:7px}
  .banner h2 {font-size:clamp(29px,5vw,46px)}
  .ticket,.drink {border-radius:18px;background:#fffefa;border:1px solid #e5dacf;box-shadow:0 4px 14px #482e2010}
  .ticket {display:grid;gap:16px;grid-template-columns:minmax(0,1fr);width:min(100%,510px);box-sizing:border-box;margin:auto}
  button,a {display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:46px;color:#14645b;
    font:inherit;font-weight:600;background:none;border:none;padding:0;text-decoration:none;cursor:pointer}
  a,.link {font-size:14px;justify-self:start}
  button:disabled {cursor:default;opacity:.6}
  .filters {margin:16px 0}
  .filters button {flex:none;border:1px solid #c9bbac;border-radius:14px;padding:0 12px;font-size:14px}
  .filters [aria-pressed=true],.primary {background:#14645b;color:white;border-radius:14px}
  .primary {min-height:52px}
  .last {position:sticky;top:8px;z-index:3;border-radius:12px;background:#ffebc3;color:#6a3714;padding:12px}
  .cards {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,330px),1fr));gap:12px}
  .drink {width:100%;gap:13px;text-align:left;padding:12px 16px 12px 12px}
  .drink:hover {border-color:#ae783b}
  .drink span {font:400 22px/1.15 var(--font-display);color:var(--guest-ink);min-width:0;flex:1}
  .drink :global(svg) {flex-shrink:0}
  i {display:grid;place-items:center;width:48px;height:56px;border-radius:12px;color:#8b5022;background:#ffebcd}
  i.fresh {color:#14645b;background:#dceee4}
  small {display:block;text-transform:capitalize;font:400 13px/1.35 var(--font-body);color:var(--guest-muted);margin-top:5px}
  label {font-size:15px;display:grid;gap:7px}
  input,textarea {font:400 16px/1.4 var(--font-body);display:block;width:100%;min-width:0;box-sizing:border-box;
    padding:12px;border-radius:14px;background:#fffefa;color:var(--guest-ink);border:1px solid #c9bbac}
  input::placeholder,textarea::placeholder {color:var(--guest-muted)}
  input:focus,textarea:focus {outline:2px solid var(--guest-gold);outline-offset:2px}
  ol {display:flex;gap:5px;text-align:center;font-size:13px;color:var(--guest-muted);list-style:none;margin:0;padding:0}
  li {flex:1;border-top:5px solid #e5dacf;padding-top:8px}
  li.reached {color:#14645b;border-color:#14645b;font-weight:700}
  .ticket > strong {color:#14645b;font-size:20px}
</style>
