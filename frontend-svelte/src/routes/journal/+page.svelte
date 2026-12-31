<script>
  import { onMount } from 'svelte'
  import JournalTimeMachine from '$lib/components/JournalTimeMachine.svelte'
  import { BookOpen, CalendarDays, Lightbulb, Music, Activity, RefreshCw, ChevronLeft, ChevronRight } from 'lucide-svelte'
  import { apiGet, apiPost } from '$lib/api.js'
  import { requestDetail } from '$lib/requestErrors.js'
  import { JOURNAL_DAYS, JOURNAL_FEEDS, journalLocalDate, shiftJournalDate, journalYesterday, journalDateLabel, journalMomentTime, journalDayBounds, compareJournalInstants, readJournalDay } from '$lib/quietAtlas/journalMoments.js'

  /** @type {{date:string,size_bytes:number,modified_utc:string}[]} */
  let entries = []
  let today = journalLocalDate(Date.now())
  let activeDate = today
  let markdown = ''
  let listError = ''
  let loadError = ''
  let listLoading = true
  let loading = false
  let regenerating = false
  let momentsLoading = true
  let alive = false
  let filter = 'all'
  let visibleLimit = 12
  let momentsRequest = 0
  let momentsReadAt = 0
  let summaryRequest = 0
  /** @type {ReturnType<typeof setTimeout> | undefined} */
  let midnightTimer
  /** @type {Awaited<ReturnType<typeof readJournalDay>>[]} */
  let feeds = []
  const filters = [{id:'all',label:'All moments'},{id:'activity',label:'Activity'},{id:'lights',label:'Lighting'},{id:'sonos',label:'Music'}]
  const icons = {activity:Activity,lights:Lightbulb,sonos:Music}
  const coverageLabels = {bounded:'Bounded result',partial:'Incomplete',unavailable:'Unavailable'}
  let recentDates = recentJournalDates(today)
  $: dates = [...new Set([...recentDates,...entries.map(e=>e.date),activeDate])].sort().reverse()
  $: activeIndex = dates.indexOf(activeDate)
  $: hasSummary = entries.some(e=>e.date===activeDate)
  $: inRecentWindow = recentDates.includes(activeDate)
  $: visibleFeeds = feeds.filter(feed=>filter==='all'||feed.kind===filter)
  $: moments = visibleFeeds.flatMap(feed=>feed.items).sort((a,b)=>compareJournalInstants(b,a)||a.key.localeCompare(b.key))
  $: busy = listLoading || loading || regenerating

  onMount(() => {
    alive = true
    syncCalendar(true)
    void loadEntries().then(()=>{if(alive)void loadSummary(activeDate)})
    document.addEventListener('visibilitychange', handleVisibility)
    return () => {
      alive = false
      clearTimeout(midnightTimer)
      document.removeEventListener('visibilitychange', handleVisibility)
    }
  })

  /** @param {string} date */
  function recentJournalDates(date) {
    return Array.from({length:JOURNAL_DAYS}, (_, index) => shiftJournalDate(date, -index))
  }

  function handleVisibility() {
    if (document.visibilityState === 'visible') syncCalendar()
  }

  function syncCalendar(refresh = false) {
    const now = Date.now()
    const currentDate = journalLocalDate(now)
    const dateChanged = currentDate !== today
    if (dateChanged) {
      today = currentDate
      recentDates = recentJournalDates(today)
    }
    clearTimeout(midnightTimer)
    midnightTimer = setTimeout(() => syncCalendar(), journalDayBounds(today).end - now)
    if (dateChanged || refresh) void loadMoments(activeDate)
  }

  /** @param {unknown} value */
  function validDate(value) {
    if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false
    const d=new Date(value+'T12:00:00Z')
    return Number.isFinite(d.getTime())&&d.toISOString().slice(0,10)===value
  }

  async function loadEntries() {
    listLoading=true;listError=''
    try {
      const data=/** @type {any} */(await apiGet('/api/journal/entries'))
      if((data?.status!==undefined&&data.status!=='ok')||!Array.isArray(data?.entries)||data.entries.some((/** @type {any} */ e)=>!e||!validDate(e.date)))throw Error('Invalid journal list')
      if(alive)entries=data.entries
    } catch (error) {
      const reason = requestDetail(error, 'The list of dates could not be verified.')
      if(alive){listError=reason;entries=[]}
    } finally {
      if(alive)listLoading=false
    }
  }

  /** @param {string} date */
  async function loadMoments(date) {
    const request = ++momentsRequest
    const current = () => alive && request === momentsRequest
    feeds=[]
    momentsLoading=recentDates.includes(date)
    if(!momentsLoading)return
    const bounds = journalDayBounds(date)
    momentsReadAt = Date.now()
    const reports = await Promise.all(JOURNAL_FEEDS.map(feed=>readJournalDay(apiGet,feed.kind,bounds,current)))
    if(current()){feeds=reports;momentsLoading=false}
  }

  /** @param {string} date */
  async function selectDate(date) {
    if(!validDate(date))return
    activeDate=date;filter='all';visibleLimit=12
    void loadMoments(date)
    await loadSummary(date)
  }

  /** @param {string} date */
  async function loadSummary(date) {
    const request = ++summaryRequest
    const current = () => alive && request === summaryRequest
    markdown='';loadError=''
    if(!entries.some(e=>e.date===date)){loading=false;return}
    loading=true
    try {
      const data=/** @type {any} */(await apiGet(`/api/journal/${date}`))
      if(data?.date!==date||typeof data.markdown!=='string'||(data.status!==undefined&&data.status!=='ok'))throw Error('Invalid journal entry')
      if(current())markdown=data.markdown
    } catch (error) {
      const reason = requestDetail(error, 'Check the selected date and refresh.')
      if(current())loadError='Saved summary unavailable. ' + reason
    } finally {
      if(current())loading=false
    }
  }

  /** @param {string} date */
  async function generateDate(date) {
    if(listLoading||loading||regenerating||!validDate(date))return
    regenerating=true;loadError=''
    try {
      const result = await apiPost(`/api/journal/generate/${date}`)
      if (result?.status !== 'ok' || result.date !== date) throw new Error()
      if(!alive)return
      await loadEntries()
      if(alive){
        if(listError||!entries.some(e=>e.date===date))loadError='The saved summary could not be verified. Refresh the archive before generating again.'
        else await selectDate(date)
      }
    } catch (error) {
      const reason = requestDetail(error, 'Check the archive for the requested date before generating again.')
      if(alive)loadError='Summary generation unconfirmed. ' + reason
    } finally {if(alive)regenerating=false}
  }

  function regenerateActive(){return generateDate(activeDate)}
  function generateYesterday(){return generateDate(journalYesterday())}
  /**
   * Tiny markdown renderer for the journal output. The journal generator
   * controls the input format (see backend/services/journal_service.py)
   * so we don't need a full CommonMark parser.
   * @param {string} text
   */
  function renderMarkdown(text) {
    if (!text) return ''
    const lines = text.split(/\r?\n/)
    /** @type {string[]} */
    const out = []
    /** @type {boolean} */
    let inList = false
    const flushList = () => {
      if (inList) {
        out.push('</ul>')
        inList = false
      }
    }
    const inline = (/** @type {string} */ s) =>
      escapeHtml(s)
        .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
        .replace(/(^|\s)_([^_]+)_(\s|$|[.,;!?])/g, '$1<em>$2</em>$3')
    for (const raw of lines) {
      const line = raw
      if (!line.trim()) { flushList(); continue }
      const m1 = line.match(/^# (.+)$/)
      const m2 = line.match(/^## (.+)$/)
      const ml = line.match(/^- (.+)$/)
      if (m1) {
        flushList()
        out.push(`<h1>${inline(m1[1])}</h1>`)
      } else if (m2) {
        flushList()
        out.push(`<h2>${inline(m2[1])}</h2>`)
      } else if (ml) {
        if (!inList) { out.push('<ul>'); inList = true }
        out.push(`<li>${inline(ml[1])}</li>`)
      } else {
        flushList()
        out.push(`<p>${inline(line)}</p>`)
      }
    }
    flushList()
    return out.join('\n')
  }

  /** @param {string} s */
  function escapeHtml(s) {
    return s
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
  }


</script>

<svelte:head><title>Activity journal | HomeHub</title></svelte:head>

<main class="journal-workspace" aria-label="HomeHub activity journal">
  <header class="workspace-head">
    <p class="eyebrow">HOMEHUB / HISTORY</p>
    <h1>Activity journal</h1>
    <p>Revisit the moments that shaped your apartment, one day at a time.</p>
  </header>

  <section class="day-header" aria-label="Journal day">
    <div class="day-heading">
      <p class="eyebrow"><CalendarDays size={14} aria-hidden="true"/> {activeDate===today?'TODAY':'APARTMENT HISTORY'}</p>
      <h2>{journalDateLabel(activeDate)}</h2>
      <p>Indianapolis local time · Recorded events, not verified presence</p>
    </div>
    <div class="day-controls">
      <button type="button" class="icon-button" aria-label="Older journal day" disabled={busy||activeIndex>=dates.length-1} on:click={()=>selectDate(dates[activeIndex+1])}><ChevronLeft size={20} aria-hidden="true"/></button>
      <div class="date-field"><label for="journal-date">Choose a date</label><select id="journal-date" value={activeDate} disabled={busy} on:change={(event) => selectDate(event.currentTarget.value)}>
        {#each dates as date}<option value={date}>{journalDateLabel(date)}{entries.some(e=>e.date===date)?' · Summary':''}</option>{/each}
      </select></div>
      <button type="button" class="icon-button" aria-label="Newer journal day" disabled={busy||activeIndex<=0} on:click={()=>selectDate(dates[activeIndex-1])}><ChevronRight size={20} aria-hidden="true"/></button>
    </div>
  </section>

  {#if inRecentWindow && !momentsLoading}
    {#key momentsRequest}
      <JournalTimeMachine date={activeDate} {feeds} {momentsReadAt}/>
    {/key}
  {/if}

  <section class="moments-section" aria-labelledby="moments-title" aria-busy={momentsLoading}>
    <div class="section-head"><div><p class="eyebrow">RECORDED HISTORY</p><h2 id="moments-title">Moments of the day</h2></div>
      {#if inRecentWindow}<button class="rail-action" type="button" disabled={momentsLoading} on:click={()=>syncCalendar(true)}><RefreshCw size={15} aria-hidden="true"/> Refresh</button>{/if}
    </div>
    {#if !inRecentWindow}
      <p class="notice">Recent event details are available for the latest seven calendar dates. The saved summary below is your archive for older days.</p>
    {:else if momentsLoading}
      <p class="notice" role="status">Reading recorded moments…</p>
    {:else}
      <p class="coverage">Counts show moments found in the recent logs. Even a bounded result can miss records as logs change or age out.</p>
      <p class="coverage">Recorded modes may differ from the effective house state or activity. Light settings show recorded values only.</p>
      <div class="moment-counts">
        {#each feeds as feed, index (feed.kind)}
          <div class="count-card"><span>{JOURNAL_FEEDS[index].label}</span><strong>{feed.coverage==='bounded'||feed.items.length ? feed.items.length : '—'}</strong><small>{coverageLabels[feed.coverage]}</small></div>
        {/each}
      </div>
      {#each feeds as feed, index (feed.kind)}
        {#if feed.issue}<p class="notice warning" role="status">{JOURNAL_FEEDS[index].label} · {feed.issue}</p>{/if}
      {/each}
      <div class="filters" role="group" aria-label="Filter moments">
        {#each filters as item}<button type="button" aria-pressed={filter===item.id} class:active={filter===item.id} on:click={()=>{filter=item.id;visibleLimit=12}}>{item.label}</button>{/each}
      </div>
      {#if moments.length}
        <ol class="timeline">
          {#each moments.slice(0,visibleLimit) as item (item.key)}
            <li data-palette={item.palette}>
              <time datetime={new Date(item.at).toISOString()}>{journalMomentTime(item.at)}</time>
              <span class="moment-icon"><svelte:component this={icons[/** @type {'activity'|'lights'|'sonos'} */(item.kind)]} size={18} aria-hidden="true"/></span>
              <div class="moment-copy">
                <strong>{item.title}</strong>
                {#if item.detail}<p>{item.detail}</p>{/if}
                <small>{item.kind==='activity'?'Source · ':item.kind==='lights'?'Recorded trigger · ':''}{item.source}</small>
                {#if item.settings}
                  {#if item.settings.length}
                    <dl class="light-settings" aria-label="Recorded light settings">
                      {#each item.settings as setting (setting.label)}
                        <div><dt>{setting.label}</dt><dd>Before {setting.before ?? 'not recorded'} · After {setting.after ?? 'not recorded'}</dd></div>
                      {/each}
                    </dl>
                  {:else}
                    <p>Before and after settings were not recorded.</p>
                  {/if}
                {/if}
              </div>
            </li>
          {/each}
        </ol>
        {#if moments.length>visibleLimit}<button type="button" class="rail-action latest" on:click={()=>visibleLimit+=12}>Show more moments ({moments.length-visibleLimit} remaining)</button>{/if}
      {:else}
        {#if visibleFeeds.every(feed=>feed.coverage==='unavailable')}
          <p class="notice">Moment history unavailable for this date and filter.</p>
        {:else if visibleFeeds.some(feed=>feed.coverage!=='bounded')}
          <p class="notice">No moments found in the available results. History is incomplete for this date and filter.</p>
        {:else if visibleFeeds.some(feed=>feed.recorded>0)}
          <p class="notice">The bounded results contain records without displayable moments.</p>
        {:else}
          <p class="notice">No records for this date and filter in the bounded results.</p>
        {/if}
      {/if}
    {/if}
  </section>

  <article class="journal-page" aria-label="Daily summary" aria-busy={busy}>
    <div class="section-head">
      <div><p class="eyebrow"><BookOpen size={14} aria-hidden="true"/> THE LOGBOOK</p><h2>Daily summary</h2></div>
      <div class="summary-actions">
        <button type="button" class="rail-action" on:click={generateYesterday} disabled={busy}>{regenerating?'Generating…':'Generate yesterday'}</button>
        {#if hasSummary}<button type="button" class="rail-action" on:click={regenerateActive} disabled={busy}>Regenerate</button>{/if}
      </div>
    </div>
    <p class="coverage">Nightly summaries are generated from recorded modes, lights, music and scenes. Mode durations may include estimates; they do not confirm your activity, presence or sleep.</p>
    {#if listError}<p class="notice warning" role="status">The summary archive is unavailable. {listError} <button type="button" class="rail-action" disabled={busy} on:click={async()=>{await loadEntries();if(alive)await selectDate(activeDate)}}>Retry</button></p>{/if}
    {#if loadError}<p class="notice warning" role="status">{loadError}</p>{/if}
    {#if listLoading||loading}<p class="notice" role="status">Reading summary…</p>
    {:else if markdown}<div class="journal-content">{@html renderMarkdown(markdown)}</div>
    {:else if !listError&&!loadError}<p class="notice">{hasSummary?'This saved summary is empty.':'No saved summary for this date yet. The nightly job is scheduled for 2 am.'}</p>{/if}
    {#if entries.length>0&&entries[0].date!==activeDate}<button type="button" class="rail-action latest" disabled={busy} on:click={()=>selectDate(entries[0].date)}>Read latest saved summary</button>{/if}
  </article>
</main>

<style>
  .journal-workspace{max-width:1080px;min-width:0;margin:0 auto;padding:clamp(18px,3vw,42px) var(--hh-gutter) 44px;color:var(--hh-ink);display:grid;gap:18px;font-family:var(--hh-font)}
  h1,h2,p{margin:0}
  .workspace-head{display:grid;gap:8px;margin-bottom:4px}
  .eyebrow{display:flex;align-items:center;gap:7px;font-size:10px;letter-spacing:.14em;font-weight:750;color:var(--hh-accent)}
  .workspace-head h1{font:500 clamp(36px,5vw,60px)/1.1 var(--hh-display);letter-spacing:-.04em}
  .workspace-head>p:last-child,.day-heading>p:last-child,.coverage{font-size:13px;line-height:1.6;color:var(--hh-muted)}
  .day-header,.moments-section,.journal-page{background:var(--hh-card-background);border:1px solid var(--hh-line);border-radius:var(--hh-radius-panel);padding:clamp(16px,3vw,28px);min-width:0;overflow-wrap:anywhere}
  .day-header{display:grid;gap:16px;background:radial-gradient(ellipse at 90% 0%,#3f5140,transparent 70%),var(--hh-card-background)}
  .day-heading{display:grid;gap:8px}
  h2{font:400 clamp(24px,4vw,36px)/1.16 var(--hh-display);letter-spacing:-.025em}
  .day-controls{display:flex;align-items:end;gap:7px;min-width:0}
  .date-field{display:grid;flex:1;min-width:0;gap:5px}
  .date-field label{font-size:12px;color:var(--hh-muted)}
  select{min-width:0;width:100%;height:46px;background:var(--hh-control);color:var(--hh-ink);border:1px solid var(--hh-line);border-radius:10px;padding:6px 10px;font:inherit;font-size:16px}
  button{cursor:pointer;font-family:inherit}
  button:disabled{cursor:not-allowed;opacity:.5}
  .icon-button,.rail-action,.filters button{display:inline-flex;align-items:center;justify-content:center;gap:7px;min-height:44px;border:1px solid var(--hh-line);border-radius:11px;background:var(--hh-control);color:var(--hh-ink);padding:8px 12px;font-size:12px;font-weight:600}
  .icon-button{flex:0 0 46px;height:46px;padding:0}
  button:hover:not(:disabled){background:var(--hh-control-hover)}
  button:focus-visible,select:focus-visible{outline:3px solid var(--hh-focus);outline-offset:2px}
  .moments-section,.journal-page{display:grid;gap:14px}
  .section-head{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
  .section-head>div:first-child{display:grid;gap:7px}
  .coverage{max-width:80ch}
  .notice{padding:13px 14px;border:1px solid var(--hh-line);border-radius:12px;background:var(--hh-control);font-size:13px;line-height:1.55;color:var(--hh-muted)}
  .warning{color:#f4c4b2}
  .moment-counts{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
  .count-card{display:grid;gap:5px;border:1px solid var(--hh-line);background:var(--hh-panel-deep);border-radius:14px;padding:14px 10px;min-width:0}
  .count-card span{font-size:12px;color:var(--hh-muted)}
  .count-card strong{font:400 32px/1 var(--hh-display);color:var(--hh-ink)}
  .count-card small{font-size:10px;color:var(--hh-muted)}
  .filters,.summary-actions{display:flex;gap:7px;flex-wrap:wrap}
  .filters button.active{border-color:var(--hh-accent);color:var(--hh-accent)}
  .timeline{list-style:none;display:grid;gap:0;padding:0;margin:0}
  .timeline li{position:relative;display:grid;grid-template-columns:84px 36px minmax(0,1fr);gap:10px;align-items:start;padding:13px 0;border-bottom:1px solid var(--hh-line)}
  .timeline li:last-child{border-bottom:0}
  .timeline time{font-size:12px;color:var(--hh-muted);padding-top:10px;font-variant-numeric:tabular-nums}
  .moment-icon{display:grid;place-items:center;width:36px;height:36px;border-radius:12px;background:var(--hh-expressive,var(--hh-control));color:var(--event-accent,var(--hh-accent))}
  .moment-copy{display:grid;gap:4px;min-width:0;padding-top:2px}
  .moment-copy strong{font-size:14px;font-weight:650;line-height:1.4}
  .moment-copy p,.moment-copy small{color:var(--hh-muted);font-size:12px;line-height:1.45}
  .light-settings{display:grid;gap:6px;margin:4px 0 0;font-size:12px;line-height:1.45}
  .light-settings dt{font-weight:650}
  .light-settings dd{margin:0;color:var(--hh-muted)}
  .journal-content{min-width:0;border-top:1px solid var(--hh-line);padding-top:18px}
  .journal-content :global(h1){font:400 clamp(24px,4vw,34px)/1.2 var(--hh-display);margin:0 0 18px}
  .journal-content :global(h2){font:650 15px/1.4 var(--hh-font);color:var(--hh-accent);margin:24px 0 10px}
  .journal-content :global(p),.journal-content :global(ul){font-size:14px;line-height:1.7;margin:0 0 12px}
  .journal-content :global(ul){padding-left:20px}
  .journal-content :global(li){margin-bottom:6px}
  .journal-content :global(em){color:var(--hh-muted)}
  .latest{justify-self:start}
  @media(min-width:1080px){.day-header{grid-template-columns:1fr minmax(280px,.85fr);align-items:center}}
  @media(max-width:600px){.journal-workspace{padding:18px 12px 32px;gap:12px}.count-card{padding:12px 8px}.timeline li{grid-template-columns:76px 32px minmax(0,1fr);gap:8px}.moment-icon{width:32px;height:32px}.timeline time{font-size:11px}}
</style>
