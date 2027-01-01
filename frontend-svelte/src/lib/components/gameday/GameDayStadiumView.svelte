<script>
  import { gameday } from '$lib/stores/gameday.js'
  import { buildPrototypePresentation, buildViewerSyncPendingPresentation } from '$lib/gameday/presentation.js'

  $: syncKnowledgePending = $gameday.viewerSyncLoaded !== true && $gameday.state !== null
  $: viewerClockActive = syncKnowledgePending || ($gameday.viewerSync?.enabled === true && $gameday.viewerSync?.presentation_active === true)
  $: viewerPresentation = viewerClockActive ? $gameday.viewerState : null
  $: live = viewerClockActive ? viewerPresentation : $gameday.state
  $: schedule = $gameday.schedule
  $: scheduleLoaded = $gameday.scheduleLoaded
  $: view = viewerClockActive && !viewerPresentation
    ? buildViewerSyncPendingPresentation($gameday.state)
    : buildPrototypePresentation(live, schedule, scheduleLoaded, $gameday.scheduleFailed)
  $: opponent = view.opponent
  $: drive = view.drive
  $: report = $gameday.commentary
  $: sync = $gameday.viewerSync
  $: reportLabel = report && commentaryLabel(live, report.kind)
  $: canShowReport = $gameday.viewerSyncLoaded && sync && !sync.recovering
    && (live?.status === 'pregame' || (viewerClockActive && sync.authoritative === true))
    && live?.kickoff_utc && report?.anchor === live.kickoff_utc
    && $gameday.state?.kickoff_utc === live.kickoff_utc
    && reportLabel && typeof report?.text === 'string' && report.text.trim()

  /** @param {any} frame @param {string} kind */
  function commentaryLabel(frame, kind) {
    if (frame?.status === 'pregame' && kind === 'pregame') return 'Pregame'
    if (frame?.status === 'final' && kind === 'postgame') return 'Postgame'
    if (frame?.status !== 'in-progress') return null
    if (frame.halftime === true) return kind === 'halftime' ? 'Halftime' : null
    if (kind === 'drive') return 'Drive analysis'
    if (kind === 'celebration') return 'Colts'
    return null
  }
</script>

<main class="prototype-page" aria-label="Game Day stadium view">
  <img
    class="hero-render"
    src="/gameday/futuristic-colts-clean-fascia.webp"
    alt="Futuristic Indianapolis Colts stadium scoreboard"
  />


  <section class="team home" aria-label="Colts score">
    <span>COLTS</span>
    <strong>{view.scoreColts}</strong>
  </section>

  <section class="clock" aria-label={view.isLive ? 'Live game clock' : 'Next game information'}>
    <span>{view.periodLabel}</span>
    <strong>{view.clock}</strong>
    <small>{view.subline}</small>
  </section>

  <section class="team away" aria-label={`${opponent} score`}>
    <span>{opponent}</span>
    <strong>{view.scoreOpp}</strong>
  </section>

  <aside class:placeholder={!drive} class="drive-overlay" aria-label={view.isLive ? 'Current game context' : 'Next game context'}>
    {#if drive}
      <span>CURRENT DRIVE</span>
      <strong>{drive.plays ?? '--'} PLAYS</strong>
      <strong>{drive.yards ?? '--'} YARDS</strong>
      <strong>{drive.elapsed ?? drive.time ?? '--'}</strong>
    {:else}
      <span>{view.sideLabel}</span>
      <strong>{view.sidePrimary}</strong>
      <strong>{view.sideSecondary}</strong>
    {/if}
  </aside>

  <div role="status" aria-atomic="true" class="commentary">
    {#if canShowReport}
      <span>{reportLabel}</span>
      <p>{report?.text}</p>
    {/if}
  </div>
</main>

<style>
  :global(html), :global(body) {
    margin: 0;
    background: #020711;
  }

  .prototype-page {
    position: relative;
    width: 100vw;
    height: 100dvh;
    overflow: hidden;
    background: #020711;
    color: #f7f9fc;
    font-family: "Arial Narrow", "Roboto Condensed", "Helvetica Neue", Arial, sans-serif;
  }
  .hero-render {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
  }

  .team, .clock, .drive-overlay {
    position: absolute;
    z-index: 2;
    text-shadow: 0 2px 11px rgba(0, 0, 0, .92);
    top: 70.5%;
    transform: translateY(-50%);
  }
  .team {
    width: 8.5%;
    display: grid;
    justify-items: center;
    gap: 2px;
  }

  .team.home { left: 24.1%; }
  .team.away { left: 55.3%; }

  .team span, .clock span, .drive-overlay span {
    color: #d9e0e8;
    font-size: 11px;
    font-weight: 650;
    letter-spacing: .14em;
    line-height: 1;
  }

  .team strong {
    font-size: 46px;
    line-height: .9;
    font-weight: 600;
    font-stretch: condensed;
    font-variant-numeric: tabular-nums;
  }

  .clock {
    left: 40.1%;
    width: 10.6%;
    display: grid;
    justify-items: center;
    gap: 2px;
  }
  .clock strong {
    font-size: 38px;
    line-height: .94;
    font-weight: 600;
    font-stretch: condensed;
    font-variant-numeric: tabular-nums;
  }

  .clock small {
    color: #e5eaf0;
    font-size: 10px;
    font-weight: 600;
    letter-spacing: .11em;
    line-height: 1;
    white-space: nowrap;
  }

  .drive-overlay {
    left: 70.8%;
    width: 12.3%;
    display: grid;
    gap: 3px;
    justify-items: start;
  }

  .drive-overlay.placeholder {
    justify-items: center;
    text-align: center;
  }

  .drive-overlay.placeholder strong {
    width: 100%;
  }

  .drive-overlay span {
    color: #d4dde7;
    font-size: 13px;
    font-weight: 700;
    margin-bottom: 2px;
  }

  .drive-overlay strong {
    color: #f1f5f9;
    font-size: 16px;
    line-height: 1.08;
    font-weight: 600;
    letter-spacing: .08em;
  }

  .commentary:not(:empty) {
    position: absolute;
    inset: 81% 12% auto;
    max-height: calc(19% - 58px - env(safe-area-inset-bottom, 0px));
    overflow: auto;
    display: flex;
    align-items: baseline;
    gap: 1em;
    color: #f7fbff;
    background: rgba(4, 16, 34, .95);
    border-left: 4px solid #73b8ff;
    font: 500 clamp(14px, 1.2vw, 23px)/1.35 system-ui, sans-serif;
  }
  .commentary span {
    margin: .7em 0 .7em 1em;
    color: #99ceff;
    font-size: .78em;
    font-weight: 750;
    letter-spacing: .09em;
    text-transform: uppercase;
    white-space: nowrap;
  }
  .commentary p { margin: .55em 1em .55em 0; overflow-wrap: anywhere; }
  @media (max-height: 580px) and (min-aspect-ratio: 5/4) {
    .commentary:not(:empty) { top: 31%; max-height: 24%; }
  }
  @media (max-aspect-ratio: 5/4) {
    .commentary:not(:empty) {
      position: relative;
      inset: auto;
      grid-column: 1 / -1;
      display: grid;
      gap: 0;
      max-height: none;
      padding: 12px;
    }
    .commentary span, .commentary p { margin: 0; }
  }

  @media (max-width: 1100px) {
    .team span, .clock span, .drive-overlay span { font-size: 7px; }
    .team strong { font-size: 36px; }
    .clock strong { font-size: 28px; }
    .clock small { font-size: 6px; }
    .drive-overlay strong { font-size: 8px; }
  }

  /* Preserve the accepted wide-screen fascia exactly. On portrait displays
     there is not enough horizontal space for the physical scoreboard, so the
     same authoritative DOM becomes a legible companion scoreboard below
     the uncropped stadium. No extra feed or score calculation. */
  @media (max-aspect-ratio: 5/4) {
    .prototype-page {
      width: 100%; height: auto; min-height: 100dvh; overflow: visible;
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
      align-content: start; gap: 12px; padding: 16px 16px calc(184px + env(safe-area-inset-bottom, 0px));
      background: radial-gradient(ellipse at 50% 0%, #132b4a, transparent 60%), #020711;
    }
    :global(body:has(.stadium-navigation)) .prototype-page {
      padding-top: calc(84px + env(safe-area-inset-top, 0px));
    }
    .hero-render {
      position: relative; inset: auto; grid-column: 1 / -1; width: 100%; height: auto;
      object-fit: contain; border-radius: 18px; border: 1px solid rgba(151, 188, 233, .22);
    }
    .team, .clock, .drive-overlay {
      position: relative; top: auto; left: auto; width: auto; transform: none;
      min-width: 0; text-shadow: none; padding: 18px 12px; border-radius: 15px;
      border: 1px solid rgba(151, 188, 233, .2);
      background: linear-gradient(145deg, #132b48, #0b192b);
    }
    .team.home { left: auto; grid-column: 1; grid-row: 2; }
    .team.away { left: auto; grid-column: 2; grid-row: 2; }
    .team { justify-items: center; gap: 8px; text-align: center; }
    .team span, .clock span, .drive-overlay span {
      font-size: 12px; line-height: 1.35; letter-spacing: .08em; overflow-wrap: anywhere;
    }
    .team strong { font-size: clamp(38px, 10vw, 60px); }
    .clock { grid-column: 1 / -1; grid-row: 3; gap: 8px; text-align: center; }
    .clock strong { font-size: clamp(30px, 8vw, 48px); }
    .clock small { font-size: 11px; white-space: normal; line-height: 1.4; text-align: center; }
    .drive-overlay { grid-column: 1 / -1; grid-row: 4; gap: 7px; }
    .drive-overlay strong { font-size: 15px; line-height: 1.35; overflow-wrap: anywhere; }
  }
</style>
