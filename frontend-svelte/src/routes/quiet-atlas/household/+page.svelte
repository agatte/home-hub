<script>
  import { onMount } from 'svelte'
  import FigHarbour from './FigHarbour.svelte'
  import { letterRack, readLetterRack } from './nightMailRack.js'
  import { connected, deviceStatus } from '$lib/stores/connection.js'
  import ApartmentViz from '$lib/components/ApartmentViz.svelte'
  import PlantWidget from '$lib/components/PlantWidget.svelte'
  import BarHosting from '$lib/components/BarHosting.svelte'
  let barRead = 0
  import BarWidget from '$lib/components/BarWidget.svelte'
  import GuestWifiWidget from '$lib/components/GuestWifiWidget.svelte'
  import RoutineCard from '$lib/components/RoutineCard.svelte'
  import AmbientSoundWidget from '$lib/components/AmbientSoundWidget.svelte'
  import PiholeCard from '$lib/components/PiholeCard.svelte'
  import { CONTROL_SCENES_HREF } from '$lib/quietAtlas/navigation.js'

  let mail = letterRack(null)
  onMount(() => { mail = readLetterRack() })
  function restoreMail(event) {
    if (event.persisted) mail = readLetterRack()
  }
</script>

<svelte:window on:pageshow={restoreMail} />

<svelte:head>
  <title>Household | HomeHub</title>
  <meta name="description" content="HomeHub household tools, routines, plants, bar, guests, ambient sound and network." />
</svelte:head>

<main class="household" aria-label="HomeHub household">
  <header class="welcome">
    <div class="heading">
      <p class="eyebrow">HOMEHUB / HOUSEHOLD</p>
      <h1>Household</h1>
      <p>Care for your space, set the atmosphere, and welcome guests.</p>
    </div>

    <nav class="mail" aria-label="Night Mail and travel games">
      <a href="/night-mail/index.html" data-sveltekit-reload>
        <FigHarbour delivered={mail.delivered} perfect={mail.perfect} />
        <span class="invitation">
          <strong>Night Mail</strong>
          <span>{mail.caption}</span>
          <span class="seals" aria-hidden="true">
            {#each [0, 1, 2, 3, 4] as number}
              <i class:inked={number < mail.kept}></i>
            {/each}
          </span>
          {#if mail.kept}
            <span class="sr-only">{mail.kept} of 5 stamps collected.{mail.perfect ? ' Fig’s postcard unlocked.' : ''}</span>
          {/if}
        </span>
      </a>
      <a href="/night-mail/post/index.html#two-knocks" data-sveltekit-reload>
        <svg aria-hidden="true" viewBox="0 0 24 24">
          <path d="M8 7a4 4 0 1 1 8 0v2H8zM10 9v2a2 2 0 0 0 4 0V9M7 10a7 7 0 1 0 10 0M4 5 2 3m18 2 2-2"/>
        </svg>
        Two Knocks
      </a>
      <a href="/night-mail/post/index.html" data-sveltekit-reload>
        <svg aria-hidden="true" viewBox="0 0 24 24">
          <circle cx="12" cy="9" r="1.6"/>
          <path d="m7 21 5-10 5 10m-8-3h6M7.8 5a6 6 0 0 0 0 8m8.4-8a6 6 0 0 1 0 8M5 2a10 10 0 0 0 0 14M19 2a10 10 0 0 1 0 14"/>
        </svg>
        Listening Post
      </a>
      <a href="/night-mail/post/index.html#night-watch" data-sveltekit-reload>
        <svg aria-hidden="true" viewBox="0 0 24 24">
          <circle cx="12" cy="12" r="9"/>
          <path d="M12 6v6l4 2M4 21l2-2m12 0 2 2"/>
        </svg>
        Night Watch
      </a>
      <a href="/night-mail/post/index.html#midnight-local" data-sveltekit-reload>
        <svg aria-hidden="true" viewBox="0 0 24 24">
          <path d="M4 4h8v10H5V4m9 10V9h6v5M16 9V5h4v4M2 14h20m-2 0 2 5h-3M2 21h20M8 7v3"/>
          <circle cx="8" cy="17" r="3"/><circle cx="15" cy="17" r="2"/>
        </svg>
        Midnight Local
      </a>
      <a class="air-service" href="/night-mail/post/index.html#starling" data-sveltekit-reload>
        <svg aria-hidden="true" viewBox="0 0 24 24">
          <path d="M4 10C7 1 22 4 22 10s-15 9-18 0ZM4 10 2 6h5M4 10l-2 4h5m1 0 1 5h6l2-5M5 10h17"/>
        </svg>
        The Starling
      </a>
      <a href="/night-mail/post/index.html#harbor" data-sveltekit-reload>
        <svg aria-hidden="true" viewBox="0 0 24 24">
          <path d="M2 11l10 3 10-3-4 7H6ZM4 11l2-4h3V4h6v3h3l2 4M12 7v4M3 21q2-2 4 0 2-2 5 0 3-2 5 0 2-2 4 0"/>
        </svg>
        Gannet Harbour
      </a>
      <a class="trips" href="/night-mail/post/index.html#my-travels" data-sveltekit-reload>
        <svg aria-hidden="true" viewBox="0 0 24 24">
          <path d="m2 5 7-2 6 2 7-2v16l-7 2-6-2-7 2Zm7-2v16m6-14v16"/>
        </svg>
        <strong>My travels</strong>
        <span>Import visits or open your save</span>
        <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 12h14m-6-6 6 6-6 6"/></svg>
      </a>
      <a class="letter" href="/night-mail/post/index.html#letter-home" data-sveltekit-reload>
        <svg aria-hidden="true" viewBox="0 0 48 28">
          <path d="M3 20V7L23 17 43 7V20Z" fill="#b23c30" stroke="none"/>
          <rect x="3" y="5" width="40" height="20" rx="2" fill="#ffe9b2"/>
          <path d="M4 24l14-10m24 10L28 14M3 6l18 10q2 1 4 0L43 6"/>
          <circle cx="23" cy="16" r="4" fill="#a12b22" stroke="none"/>
        </svg>
        <strong>A Letter Home</strong>
        <span>One postcard, three journeys</span>
        <svg aria-hidden="true" viewBox="0 0 24 24"><path d="M5 12h14m-6-6 6 6-6 6"/></svg>
      </a>
    </nav>
  </header>
  <nav class="jump" aria-label="Household sections">
    <a href="#household-care">Plants &amp; bar</a>
    <a href="#household-routines">Routines &amp; ambient</a>
    <a href="#household-guests">Guests &amp; network</a>
    <a href="#household-apartment">Apartment</a>
  </nav>

  <section class="household-section" id="household-care" aria-labelledby="care-heading">
    <div class="section-heading"><p class="eyebrow">01 / EVERYDAY</p><h2 id="care-heading">Care &amp; hospitality</h2></div>
    <div class="cards">
      <section class="house-card plant" aria-labelledby="plants-heading">
        <h3 id="plants-heading">Plants</h3>
        <p class="description">Care and watering overview.</p>
        <PlantWidget />
      </section>
      <section class="house-card bar" aria-labelledby="bar-heading">
        <h3 id="bar-heading">Home bar</h3>
        <p class="description">Inventory, cocktails and orders.</p>
        {#key barRead}<BarWidget />{/key}
        <BarHosting on:refresh={() => barRead += 1} />
      </section>
    </div>
  </section>

  <section class="household-section" id="household-routines" aria-labelledby="routines-heading">
    <div class="section-heading"><p class="eyebrow">02 / RHYTHM</p><h2 id="routines-heading">Routines &amp; atmosphere</h2></div>
    <div class="cards">
      <section class="house-card" aria-labelledby="routine-heading">
        <h3 id="routine-heading">Routines</h3>
        <p class="description">Configured morning routine. Testing can run real actions.</p>
        <RoutineCard />
      </section>
      <section class="house-card" aria-labelledby="ambient-heading">
        <h3 id="ambient-heading">Ambient sound</h3>
        <p class="description">Soundscape, volume and weather-reactive audio.</p>
        <AmbientSoundWidget />
      </section>
    </div>
  </section>

  <section class="household-section" id="household-guests" aria-labelledby="guests-heading">
    <div class="section-heading"><p class="eyebrow">03 / CONNECTION</p><h2 id="guests-heading">Guests &amp; network</h2></div>
    <div class="cards">
      <section class="house-card" aria-labelledby="wifi-heading">
        <h3 id="wifi-heading">Guest Wi-Fi</h3>
        <p class="description">Use the existing guest QR tools when needed.</p>
        <GuestWifiWidget quietAtlas />
      </section>
      <section class="house-card" aria-labelledby="network-heading">
        <h3 id="network-heading">Network</h3>
        <p class="description">Reported Pi-hole statistics.</p>
        <PiholeCard />
      </section>
    </div>
  </section>

  <section class="household-section" id="household-apartment" aria-labelledby="apartment-heading">
    <div class="section-heading"><p class="eyebrow">04 / SPACE</p><h2 id="apartment-heading">Apartment</h2></div>
    <div class="house-card apartment">
      <div>
        <h3>Lighting overview</h3>
        <p class="description">Schematic of reported fixture states. Unknown and unreachable states are marked separately; this is not a measured floor plan or physical confirmation.</p>
      </div>
      {#if $connected && $deviceStatus.hue}
        <ApartmentViz />
      {:else}
        <p class="description" role="status">Lighting connection unavailable. Schematic state hidden.</p>
      {/if}
      <div class="jump">
        <a href="/quiet-atlas/control">Room and fixture controls</a>
        <a href={CONTROL_SCENES_HREF}>Scenes &amp; presets</a>
      </div>
    </div>
  </section>

</main>

<style>
  .household {
    display:grid;gap:26px;max-width:1400px;min-width:0;margin:0 auto;padding:clamp(18px,3vw,42px) var(--hh-gutter) 44px;
    color:var(--hh-ink);--bg-primary:var(--hh-panel-deep);--bg-secondary:var(--hh-panel);--bg-card:var(--hh-card-background);
    --bg-card-hover:var(--hh-control-hover);--text-primary:var(--hh-ink);--text-secondary:var(--hh-muted);--text-muted:var(--hh-muted);
    --accent:var(--hh-accent);--border:var(--hh-line);--radius:var(--hh-radius-panel);--radius-sm:var(--hh-radius-control);--font-body:var(--hh-font);
  }
  .welcome {display:flex;flex-wrap:wrap;align-items:center;gap:16px 24px;min-width:0;}
  .heading {flex:1 1 286px;min-width:0;}
  .mail {
    flex:1.2 1 418px;min-width:0;max-width:680px;display:flex;flex-wrap:wrap;
    border-radius:var(--hh-radius-panel);overflow:hidden;border:1px solid #495361;
    color:#fff0d3;background:#101e36;container-type:inline-size;
  }
  .mail a {display:flex;align-items:center;justify-content:center;gap:8px;text-decoration:none;color:inherit;min-height:44px;}
  .mail a:first-child {
    position:relative;isolation:isolate;flex:0 0 100%;justify-content:flex-start;
    min-height:108px;background:#0d1a34;
  }
  .mail a:first-child::after {
    content:"";position:absolute;inset:0;pointer-events:none;
    background:linear-gradient(90deg,#0d1a34fe,#0d1a34d8 36%,#0d1a3480 49%,#0d1a3400 58%);
  }
  .invitation {
    z-index:1;position:relative;display:grid;gap:5px;margin:12px 0 12px clamp(14px,4.5cqi,26px);
    max-width:45%;color:#f9ddbc;font:500 13px/1.35 var(--hh-font);
  }
  .invitation strong {color:#fff0ce;font:italic 600 clamp(23px,7.6cqi,34px)/1.07 var(--hh-display);letter-spacing:-.04em;word-spacing:.07em;}
  .seals {display:flex;gap:5px;margin-top:4px;}
  .seals i {display:block;width:13px;height:8px;border:1px solid #ae99a0;border-radius:1px;}
  .seals i.inked {
    border-color:#fff0c9;background:linear-gradient(33deg,transparent 46%,#844635 48% 52%,transparent 54%) left / 50% 100% no-repeat,
    linear-gradient(-33deg,transparent 46%,#844635 48% 52%,transparent 54%) right / 50% 100% no-repeat,#ffcf89;
  }
  .mail a + a {flex:1 0 16.66%;box-sizing:border-box;min-width:0;padding:6px;font-size:13px;font-weight:600;line-height:1.25;border-top:1px solid #454960;text-align:center;}
  .mail a + a + a {border-left:1px solid #454960;}
  .mail a + a svg {flex:none;width:18px;height:18px;fill:none;stroke:#ffc474;stroke-width:1.6;stroke-linejoin:round;stroke-linecap:round;}
  .mail a + a:is(:hover,:focus-visible) {background:#233354;}
  .mail a:focus-visible {outline:3px solid #ffdf9a;outline-offset:-4px;border-radius:inherit;z-index:1;}
  .mail a:first-child:focus-visible::after {outline:3px solid #ffdf9a;outline-offset:-4px;border-radius:var(--hh-radius-panel) var(--hh-radius-panel) 0 0;}
  .mail a.letter:focus-visible {outline-color:#853726;border-radius:0 0 var(--hh-radius-panel) var(--hh-radius-panel);}
  .mail a:first-child:is(:hover,:focus-visible) strong {text-decoration:underline;text-underline-offset:.12em;text-decoration-thickness:1px;}
  .sr-only {position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;border:0;}
  @container (max-width:780px) {
    .mail a + a {flex-direction:column;gap:4px;padding:8px 3px;font-size:12px;text-wrap:balance;overflow-wrap:anywhere;}
  }
  @container (max-width:510px) {
    .mail a + a {flex-basis:33%;}
    .mail a:nth-child(5) {border-left:none;}
    .invitation {font-size:12px;}
  }
  @container (max-width:275px) {
    .mail a + a svg {display:none;}
    .mail a:first-child::after {background:linear-gradient(90deg,#0d1a34 20%,#0d1a34d9 52%,transparent 90%);}
    .invitation {max-width:66%;}
  }
  .mail a.trips {
    flex:0 0 100%;flex-direction:row;gap:12px;align-items:center;
    padding:8px 12px;border-left:0;color:#bcf4e7;background:#132d39;
  }
  .mail a.trips span {font-weight:400;color:#d3e1e6;}
  .mail a.trips svg {display:block;stroke:currentColor;}
  @container (max-width:410px) { .mail a.trips span {display:none;} }
  .mail a.letter {
    flex:0 0 100%;flex-direction:row;gap:12px;align-items:center;
    padding:7px clamp(10px,3.8cqi,24px);border-left:0;color:#291d2a;
    background:linear-gradient(101deg,#ffd599,#fff1ce 35%,#ffe8c0);
  }
  .mail a.letter strong {font:italic 700 19px/1.08 var(--hh-display);letter-spacing:-.02em;}
  .mail a.letter span {font-size:13px;font-weight:500;color:#634231;}
  .mail a.letter svg {display:block;width:21px;height:22px;stroke:#6b312b;}
  .mail a.letter svg:first-child {width:37px;height:25px;transform:rotate(-7deg);}
  .mail a.letter:is(:hover,:focus-visible) {background:#fff1cc;}
  @container (max-width:488px) { .mail a.letter span {display:none;} }
  .heading,.section-heading {display:grid;gap:7px;}
  .eyebrow {font-size:11px;font-weight:750;letter-spacing:.14em;color:var(--hh-accent);}
  h1 {font:500 clamp(36px,5vw,60px)/1.1 var(--hh-display);letter-spacing:-.04em;}
  h2 {font:500 clamp(24px,3vw,34px)/1.15 var(--hh-display);}
  h3 {font-size:17px;font-weight:650;line-height:1.3;}
  .heading p:not(.eyebrow),.description {font-size:13px;line-height:1.55;color:var(--hh-muted);}
  .household-section {display:grid;gap:12px;min-width:0;scroll-margin-top:84px;}
  .cards {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;}
  .house-card {min-width:0;display:flex;flex-direction:column;gap:10px;padding:clamp(16px,2vw,24px);background:var(--hh-card-background);border:1px solid var(--hh-line);border-radius:var(--hh-radius-panel);}
  .plant {background:linear-gradient(145deg,rgba(69,106,73,.22),transparent 70%),var(--hh-card-background);}
  #bar-heading {scroll-margin-top:96px;}
  .bar {background:linear-gradient(145deg,rgba(128,76,46,.24),transparent 70%),var(--hh-card-background);}
  .apartment {gap:14px;}
  .apartment :global(.apartment-viz) {max-width:560px;width:100%;margin:0 auto;}
  .jump {display:flex;flex-wrap:wrap;gap:8px;min-width:0;}
  .jump a {display:inline-flex;align-items:center;min-height:44px;padding:8px 14px;border:1px solid var(--hh-line);border-radius:var(--hh-radius-control);color:var(--hh-ink);background:var(--hh-control);font-size:13px;text-decoration:none;}
  .jump a:hover {background:var(--hh-control-hover);}
  .jump a:focus-visible {outline:3px solid var(--hh-focus);outline-offset:3px;}
  .house-card :global(button) {min-height:44px;}
  @media(max-width:800px) {.cards{grid-template-columns:minmax(0,1fr);}}
  @media(max-width:600px) {.household{gap:20px;padding:18px 16px 32px;}.jump a{flex:1 1 auto;justify-content:center;}.house-card{padding:16px;}}
</style>
