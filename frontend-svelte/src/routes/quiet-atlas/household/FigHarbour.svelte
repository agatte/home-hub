<script>
  export let delivered = 0
  export let perfect = false
</script>

<!-- Fig at the letter rack, with Gannet Light across the water. The left
     edge of the sky crops away first so the little harbour stays intact. -->
<svg xmlns:xlink="http://www.w3.org/1999/xlink" class="harbour" aria-hidden="true" focusable="false" viewBox="0 0 620 108" preserveAspectRatio="xMaxYMid slice">
  <defs>
    <linearGradient id="fig-dusk" x2="0" y2="1">
      <stop stop-color="#081936"/>
      <stop offset=".3" stop-color="#314978"/>
      <stop offset=".6" stop-color="#bc6680"/>
      <stop offset=".9" stop-color="#ff9960"/>
      <stop offset="1" stop-color="#ffcb84"/>
    </linearGradient>
    <linearGradient id="fig-bay" x2="0" y2="1">
      <stop stop-color="#9a6a81"/>
      <stop offset=".26" stop-color="#51537d"/>
      <stop offset="1" stop-color="#0c2448"/>
    </linearGradient>
    <linearGradient id="fig-blue">
      <stop stop-color="#0d1a34"/>
      <stop offset=".45" stop-color="#0d1a34" stop-opacity=".94"/>
      <stop offset=".7" stop-color="#0d1a34" stop-opacity=".68"/>
      <stop offset="1" stop-color="#0d1a34" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="fig-beam" x2="1" y2="0">
      <stop stop-color="#fff3b0" stop-opacity="0"/>
      <stop offset="1" stop-color="#ffe389" stop-opacity=".62"/>
    </linearGradient>
    <radialGradient id="fig-halo">
      <stop stop-color="#ffeca5"/>
      <stop offset=".24" stop-color="#ffc156" stop-opacity=".54"/>
      <stop offset="1" stop-color="#ffa348" stop-opacity="0"/>
    </radialGradient>
    <path id="fig-spark" d="M0-3Q.5-.4 2.6 0Q.5.5 0 3Q-.5.5-2.6 0Q-.5-.5 0-3" fill="#ffeeb6"/>
    <path id="fig-pine" d="M0 0l-2.2 9 1.1-.4-2.8 6.8 1.9-.6L-5 22h10l-3.2-7.2 1.8.6L1 8.6l1.2.4Z"/>
    <g id="fig-home">
      <path d="m-1 0 7-8h9l7 8Z" fill="#742f32" stroke="#291c36" stroke-width="1.2"/>
      <path d="M0 0l6-7 6 7v10H0Z" fill="#e5a568"/>
      <path d="M12 0h9v10h-9Z" fill="#7f5359"/>
      <path d="M8-5h9M10-3h9" stroke="#bd5841"/>
      <path d="M3 2h2v5H3zm4 0h2v5H7zm7 0h2v4h-2zm4 0h1.5v4H18z" fill="#ffe391"/>
    </g>
  </defs>

  <path fill="url(#fig-dusk)" d="M0 0h620v80H0z"/>
  <path fill="#bc6581" opacity=".6" d="M521 36q5-3 13-3 11-9 21 0l8 3Zm-103 9q12-5 15-4 17-10 27 0l24 4Z"/>
  <path d="M499 45h9m10-7h29m-11-2h39m-54 10h44m7-5h42M435 47h28" stroke="#ffa577" opacity=".6"/>
  <path d="M584 25 466 18l-37 9 155 1" fill="url(#fig-beam)"/>
  <g transform="translate(23 -3)">
  <circle cx="476" cy="23" r="31" fill="url(#fig-halo)" opacity=".65"/>
  <circle cx="476" cy="23" r="12" fill="#ffe9b3"/>
  <path d="M474 13q5-2 9 3l-5-1-2 2-3-2zM466 25l4-1 4 4-3 3zm16-3 5 2-4 4-2-3z" fill="#f1bd73" opacity=".52"/>
  </g>
  <!-- The little mail ship approaches Gannet Light when its passage has focus. -->
  <g transform="translate(444 18)">
    <g class="starling" stroke="#111831" stroke-width="1.35" stroke-linejoin="round">
      <path d="M-12 3v9l18 2 9-11" fill="none"/>
      <path d="M-14 10L12 8Q7 19-9 16Z" fill="#e65432"/>
      <path d="M-15 0Q-11-8 7-8C15-8 24-5 24-1Q23 6 1 7Q-13 7-15 0Z" fill="#3db9b7"/>
      <path d="M-14 2Q-1 6 24-2M-11 11L11 9" fill="none" stroke="#ffe4ae"/>
      <path d="M-20-8Q-8-7-9 0Q-9 6-19 8L-15 0Z" fill="#e84c2d"/>
      <path d="M-2-4H8V2H-2Z" fill="#fff3bd" stroke-width=".65"/>
      <path d="M-2-4L3 0L8-4" fill="none" stroke="#bb472c" stroke-width=".7"/>
      <circle cx="23.5" cy="-.9" r="1.6" fill="#ffe6b4" stroke-width=".7"/>
    </g>
  </g>
  <path d="m367 66 41-18 8 4 17-13 16 12 11-3 16 10 10-6 10 2 21-13 19 11 13-6 15 7 21-12 8 4 13-8 20 17v28H367Z" fill="#704e70"/>
  <path d="m504 53 13-12 7 6-6-2-3 3-1-2Z" fill="#e0968f"/>
  <path d="M326 68q33-8 68-3l26-7 17 5 17-6 23 8 24-5 24 3 17-9 10 1 25 7 17-9 26-9v34H326" fill="#383b60"/>
  <g fill="#243559">
    <use xlink:href="#fig-pine" x="449" y="49"/><use xlink:href="#fig-pine" x="456" y="55"/>
    <use xlink:href="#fig-pine" x="470" y="56"/><use xlink:href="#fig-pine" x="481" y="49"/>
    <use xlink:href="#fig-pine" x="538" y="52"/><use xlink:href="#fig-pine" x="549" y="44"/>
    <use xlink:href="#fig-pine" x="556" y="39"/><use xlink:href="#fig-pine" x="563" y="45"/>
    <use xlink:href="#fig-pine" x="604" y="43"/><use xlink:href="#fig-pine" x="615" y="35"/>
  </g>
  <path fill="url(#fig-bay)" d="M0 72h620v36H0z"/>
  <path d="M348 72h191m-130 4h40m-4 3h70m-58 6h14m110-7h26m-51 6h64m-71 11h23m-11 5h27m6-2h21m-35 5h25" stroke="#e29c96" opacity=".54"/>
  <path d="M467 73h17m-13 3h8m-18 4h12m-5 3h19m-15 4h8m-13 6h13" stroke="#ffd898" stroke-width="1.3" opacity=".72"/>

  <!-- Gannet Light, its cottages and the strings of lamps on the pier. -->
  <path d="m525 73 15-7 13-6 7-1 13-9 18 3 13 3 16-3v22Z" fill="#111f3c"/>
  <path d="m563 63 12-11 13 4 4 9 7 1 6 6-38-2Z" fill="#293255"/>

  <g stroke="#392637" stroke-width="1.1" stroke-linejoin="round">
    <path fill="#ffdd98" d="M579 29h9l3 27h-15Z"/>
    <path fill="#d24938" d="m578 35 11 0 .7 6h-12.5zM576.8 47h13.1l.6 6h-14.4z" stroke="none"/>
    <path fill="#552a45" opacity=".52" d="M585 30h3l3 26h-5Z" stroke="none"/>
    <path d="M581.5 56v-3a2 2 0 0 1 4 0v3zm.5-11v-3h2v3z" fill="#31243a"/>
    <path d="M578 29h11v-9h-11Zm5.5-13v-5" fill="#9d4f40"/>
    <path d="M576 20q7-12 15 0Z" fill="#f35c32"/>
    <path d="M576 25v4h15v-4m-15 0h15M575 30h17m-14 0 2 4m9-4-2 4" fill="none"/>
  </g>
  <circle cx="583.5" cy="11.5" r="1.35" fill="#ffbf69"/>
  <circle cx="583.5" cy="25" r="17" fill="url(#fig-halo)"/>
  <circle cx="583.5" cy="25" r="3.25" fill="#fff9cb"/>
  <g fill="#102341">
    <use xlink:href="#fig-pine" x="564" y="36"/><use xlink:href="#fig-pine" x="594" y="40"/>
    <use xlink:href="#fig-pine" x="610" y="37"/><use xlink:href="#fig-pine" x="619" y="32"/>
  </g>
  <use xlink:href="#fig-home" x="548" y="60"/>
  <use xlink:href="#fig-home" x="590" y="55"/>
  <use xlink:href="#fig-home" x="606" y="61"/>
  <path d="M525 67q20 10 27-3m15 0q17 3 25-6m14 2 6 5" fill="none" stroke="#ffc67d" stroke-width=".8" stroke-dasharray="1 2"/>
  <path d="M534 75h86m-83-5h14m-12-3v7m7-8v8" stroke="#142243" stroke-width="2"/>
  <g fill="url(#fig-halo)">
    <circle cx="553" cy="64" r="9"/><circle cx="562" cy="63" r="8"/><circle cx="605" cy="59" r="10"/>
  </g>
  <g fill="none" stroke="#ffbb68" stroke-width="1.4" stroke-linecap="round">
    <path opacity=".9" d="M551 76h8m-5 3h9m-12 2h5m36-5h13m-10 2h6m-3 2h9m-12 4h8m4-1h3m-49-2h6m-8 4h5"/>
    <path opacity=".55" d="M555 87h5m-11 3h13m-9 4h3m34-6h15m-7 2h9m-17 4h8m-6 4h9m-5 5h3"/>
  </g>
  <path fill="url(#fig-blue)" d="M0 0h474v108H0Z"/>
  <g fill="#ffe5af">
    <path opacity=".58" d="M204 20h2v1h-2zm50-6h1v1h-1zm40 52h2v1h-2zm-70 26h1v1h-1zm96-64h1v1h-1zm79-13h1v1h-1zm19 13h2v1h-2zm-28 46h1v1h-1zm56-65h1v1h-1zm50 23h1v1h-1zm10-20h2v1h-2zm14 9h1v1h-1zm21-11h1v1h-1zm9 18h2v1h-2zm48-21h1v1h-1zm11 15h1v1h-1Z"/>
    <use xlink:href="#fig-spark" x="262" y="40"/><use xlink:href="#fig-spark" x="362" y="14"/>
    <use xlink:href="#fig-spark" x="432" y="40"/><use xlink:href="#fig-spark" x="481" y="7"/>
    <use xlink:href="#fig-spark" x="549" y="20"/><use xlink:href="#fig-spark" x="605" y="12"/>
  </g>

  <!-- The edge of the mail boat doubles as a little shelf for Nell's letters. -->
  <path d="M410 108q44-20 89-18l62 5-2 13Z" fill="#151830"/>
  <path d="m446 98 27-8 88 4-6 14H444Z" fill="#803133"/>
  <path d="M449 96q60-4 113-1" fill="none" stroke="#ff9868" stroke-width="3"/>
  <path d="M467 104h87" fill="none" stroke="#e45541" stroke-width="4"/>
  <g transform="translate(513 91)" stroke-linecap="round" stroke-linejoin="round">
    <g class="tail">
      <path d="M2 0Q-26 4-28-8q-4-16 9-14" stroke="#141422" stroke-width="7" fill="none"/>
      <path d="m-21-6-1 6m-3-12-6 1m7-5-5-4" stroke="#736677" stroke-width="3"/>
    </g>
    <path d="M-13 1Q-15-22-3-30Q11-31 12-6Q14 3-13 1" fill="#5c5660" stroke="#141422" stroke-width="1.8"/>
    <path d="m-12-14 10 4-10-1m-1 3 12 3-12 1" fill="#292634"/>
    <path d="M6-6 0-20l10-4 1 9-2-2 1 5-3-1Z" fill="#ffdc9c"/>
    <g transform="translate(6 -35) rotate(8)" stroke-width="1.4">
      <path d="M-14-5Q-17-22-13-18L-6-11Q0-13 6-11L14-18Q16-20 14-5L17 1H15L16 4Q13 11 0 12Q-13 11-16 3L-14 4L-16 0Z" fill="#776976" stroke="#141422"/>
      <path d="m-13-16 5 6-4 3Zm26 0-5 6 4 3Z" fill="#ffbf87"/>
      <path d="m-7-10 4 3 2-4 2 5 5-5-2 7-4-1-3 2-2-4Zm-8 7 6 3-6-1m1 3 7 2-6 1m27-9-6 4 7-1m0 3-7 2 6 1" fill="#302934"/>
      <g class="eyes" fill="#eee992" stroke="#141422">
        <ellipse cx="-6" rx="4.3" ry="4.8"/><ellipse cx="6" rx="4.3" ry="4.8"/>
        <path fill="#141422" d="M-7 0a2 3.4 0 1 0 4 0 2 3.4 0 1 0-4 0M5 0a2 3.4 0 1 0 4 0 2 3.4 0 1 0-4 0"/>
        <path stroke="white" d="M-4-2h.5M8-2h.5"/>
      </g>
      <path d="M-10 6Q-6 4 0 5Q6 4 10 6Q4 11 0 11Q-4 11-10 6Z" fill="#ffebca"/>
      <path d="m-2 4 4 0-2 2Z" fill="#e88572" stroke="#392233"/>
      <path d="M-6 6-19 4M-6 7-18 9M6 6 19 4M6 7 17 10" stroke="#fff3cc" stroke-width=".8"/>
    </g>
    {#if delivered >= 2}
      <path d="m6-24-12-6-2 13 14-5 11-6v11Z" fill="#38b8fc" stroke="#9aeaff" stroke-width="1.4"/>
      <circle cx="6" cy="-23.5" r="3.2" fill="#287db6"/>
    {:else}
      <path d="m12-24-19 1-18-5-12 2 9 5 20 3 22-1Z" fill="#ffb61c"/>
    {/if}
  </g>

  <g transform="rotate(-9 465 91)">
    <path d="M448 77h31v20h-31Z" fill="#e69b68" stroke="#352132" stroke-width="1.4"/>
    <path d="m449 78 15 11 14-11Z" fill="#ffd7a0"/>
  </g>
  <g transform="rotate(7 476 92)">
    <path d="M458 81h35v21h-35Z" fill="#ffdd9f" stroke="#44253b" stroke-width="1.4"/>
    <path d="m459 101 16-13 17 13" fill="#fff1c6" stroke="#d48d59"/>
    <path d="m459 82 16 12 17-12" fill="#fff3cc" stroke="#bb6f52"/>
    <circle cx="475" cy="93" r="3.7" fill="#ce4237"/><path d="m474 93 1 1 2-2" fill="none" stroke="#ffe48f"/>
  </g>
  <path d="M428 108q30-11 73-5l53 1 9 4Z" fill="#241e36"/>

  {#if delivered === 5}
    <path d="M548 88v-7q7-5-1-7t2-8" stroke="#fff3cc" stroke-width="1.3" stroke-linecap="round" opacity=".8" fill="none"/>
    <path d="M551 85h4q5 3-4 6" fill="none" stroke="#ffe4a9" stroke-width="2"/>
    <path d="M541 83h12l-1 10h-9Z" fill="#f8e6b9" stroke="#48233a"/>
    <path d="M542 86h10" stroke="#ce5744" stroke-width="2"/>
  {/if}
  {#if perfect}
    <g transform="translate(527 15) rotate(18)" fill="#ffe294">
      <path d="m-6-2 4-4 5 0 4 4-7 4Z" fill="none" stroke="#ffe7ab" stroke-width=".65"/>
      <circle cx="-6" cy="-2" r="1.2"/><circle cx="-2" cy="-6" r="1.5"/>
      <circle cx="3" cy="-6" r="1.4"/><circle cx="7" cy="-2" r="1.25"/>
      <path d="M-4 4Q0-4 4 4Q5.6 7 0 6Q-6 7-4 4"/>
    </g>
  {/if}
</svg>

<style>
  .harbour {position:absolute;inset:0;width:100%;height:100%;pointer-events:none;}
  @media (prefers-reduced-motion:no-preference) {
    .starling {transition:transform 1.15s ease-in-out;}
    :global(.mail:has(a.air-service:is(:hover,:focus-visible))) .starling {transform:translate(85px,9px) rotate(-5deg);}
    :global(a:is(:hover,:focus-visible)) > .harbour .eyes {animation:blink .9s ease-out;transform-origin:0 0;}
    :global(a:is(:hover,:focus-visible)) > .harbour .tail {animation:swish .8s ease-in-out;}
  }
  @keyframes blink {0%,24%,42%,100% {transform:scaleY(1)} 33% {transform:scaleY(.06)}}
  @keyframes swish {0%,100% {transform:rotate(0)} 45% {transform:rotate(10deg)}}
</style>
