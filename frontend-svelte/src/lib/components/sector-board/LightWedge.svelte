<script>
  import { Lightbulb } from 'lucide-svelte'
  import { lightPresentation } from './presentation.js'
  import { subBubblePositions } from './sectors.js'

  /** @type {{id: string, label: string, icon: string, kind: string}} */
  export let sectorMeta
  /** @type {{lights: Array<{light_id:string,name:string,on:boolean,bri:number,hue:number,sat:number,ct?:number,colormode?:string,reachable:boolean}>, impactScore?: number}} */
  export let sectorData
  /** @type {number} */
  export let index
  /** @type {number} */
  export let cx
  /** @type {number} */
  export let cy
  /** @type {number} */
  export let R_input
  /** @type {number} */
  export let R_sub
  /** @type {{x: number, y: number}} */
  export let position

  $: lights = sectorData?.lights || []

  // Wedge label disc scales with the lights-cluster impact (% lit × avg bri).
  const MIN_BUBBLE_R = 32
  const MAX_BUBBLE_R = 58
  $: impactScore = Math.max(0, Math.min(1, sectorData?.impactScore ?? 0.4))
  $: bubbleRadius = MIN_BUBBLE_R + (MAX_BUBBLE_R - MIN_BUBBLE_R) * impactScore
  $: iconSize = Math.round(bubbleRadius * 0.55)
  $: labelFontSize = Math.round(10 + bubbleRadius * 0.08)
  $: subFontSize = Math.round(8 + bubbleRadius * 0.04)
  $: labelY = Math.round(bubbleRadius * 0.3)

  /**
   * Per-bulb radius — on/off + brightness drives size.
   * Min 14 (off), max 24 (full bri); off lights are clearly smaller.
   */
  function bulbRadius(light) {
    if (lightPresentation(light).on !== true) return 14
    const briFraction = Math.max(0, Math.min(1, (Number.isFinite(light.bri) ? light.bri : 0) / 254))
    return 16 + briFraction * 8
  }

  // Position each light bubble within the sector wedge.
  $: lightPositions = subBubblePositions(index, cx, cy, R_input, R_sub, lights.length)
</script>

<g class="wedge light-wedge">
  <!-- Each light as a colored bubble within the wedge -->
  {#each lights as light, i (light.light_id)}
    {#if lightPositions[i]}
      {@const view = lightPresentation(light)}
      <g transform="translate({lightPositions[i].x}, {lightPositions[i].y})">
        <g
          class="light-cell"
          class:light-off={view.on === false}
          class:light-unreachable={view.reachable === false}
          class:light-unknown={view.on === null && view.reachable !== false}
          style="animation-delay: {(i * 2.1) % 9}s; animation-duration: {12 + ((i * 3) % 5)}s;"
        >
          {#key `${light.bri}-${light.hue}-${light.sat}-${light.on}`}
            <circle r={bulbRadius(light) - 3} class="light-pulse" style="--light-color: {view.color};" />
          {/key}
          <circle
            r={bulbRadius(light)}
            fill={view.color}
            class="light-bulb"
          />
          <text class="light-name" text-anchor="middle" y={bulbRadius(light) + 14}>{light.name}</text>
          <text class="light-name" text-anchor="middle" y={bulbRadius(light) + 27}>{view.status}</text>
        </g>
      </g>
    {/if}
  {/each}

  <!-- Input bubble (the wedge label) — same shape as InputWedge for consistency -->
  <g transform="translate({position.x}, {position.y})">
    <g class="input-bubble">
    <circle r={bubbleRadius + 4} class="input-halo" />
    <circle r={bubbleRadius} class="input-disc" />

    <foreignObject x={-iconSize / 2} y={-bubbleRadius / 2 - iconSize / 2 + 2} width={iconSize} height={iconSize} class="icon-host">
      <div class="icon-wrap">
        <Lightbulb size={iconSize} color="rgba(0, 0, 0, 0.78)" strokeWidth={2.2} />
      </div>
    </foreignObject>

    <text class="input-label" text-anchor="middle" y={labelY} style="font-size: {labelFontSize}px">{sectorMeta.label.toUpperCase()}</text>
    <text class="input-sub" text-anchor="middle" y={labelY + labelFontSize + 2} style="font-size: {subFontSize}px">{lights.length} fixtures</text>
    </g>
  </g>
</g>

<style>
  .input-bubble {
    animation: input-drift 17s ease-in-out infinite;
    transform-origin: center;
    transform-box: fill-box;
  }
  @keyframes input-drift {
    0%   { transform: translate(0, 0); }
    25%  { transform: translate(4px, -3px); }
    50%  { transform: translate(-3px, -5px); }
    75%  { transform: translate(-5px, 3px); }
    100% { transform: translate(0, 0); }
  }

  .light-cell {
    animation: light-drift 13s ease-in-out infinite;
    transform-origin: center;
    transform-box: fill-box;
  }
  @keyframes light-drift {
    0%   { transform: translate(0, 0) scale(1); }
    25%  { transform: translate(7px, -5px) scale(1.04); }
    50%  { transform: translate(-4px, -8px) scale(0.97); }
    75%  { transform: translate(-7px, 4px) scale(1.02); }
    100% { transform: translate(0, 0) scale(1); }
  }

  .input-disc {
    fill: rgba(255, 220, 130, 0.55);
    filter: drop-shadow(0 0 12px rgba(255, 220, 130, 0.4));
  }
  .input-halo {
    fill: none;
    stroke: rgba(255, 220, 130, 0.45);
    stroke-width: 1.4;
    transform-origin: center;
    transform-box: fill-box;
    animation: light-halo 6s ease-in-out infinite;
  }
  @keyframes light-halo {
    0%, 100% { transform: scale(1.0); stroke-opacity: 0.4; }
    50%      { transform: scale(1.06); stroke-opacity: 0.75; }
  }

  .icon-host { overflow: visible; pointer-events: none; }
  .icon-wrap {
    width: 100%;
    height: 100%;
    display: flex;
    align-items: center;
    justify-content: center;
    line-height: 0;
  }

  .input-label {
    font-family: 'Bebas Neue', sans-serif;
    font-size: 11px;
    letter-spacing: 1.6px;
    fill: rgba(0, 0, 0, 0.78);
    pointer-events: none;
  }
  .input-sub {
    font-family: var(--font-body, 'Source Sans 3', sans-serif);
    font-size: 9px;
    fill: rgba(0, 0, 0, 0.55);
    text-transform: uppercase;
    letter-spacing: 0.8px;
    pointer-events: none;
  }

  .light-bulb {
    transition: fill 600ms ease, r 300ms ease;
    stroke: rgba(255, 255, 255, 0.18);
    stroke-width: 1;
    filter: drop-shadow(0 0 10px currentColor);
  }
  .light-cell.light-off .light-bulb {
    opacity: 0.55;
    filter: none;
  }
  .light-cell.light-unreachable .light-bulb {
    stroke: rgba(255, 100, 100, 0.55);
    stroke-dasharray: 3 3;
  }
  .light-cell.light-unknown .light-bulb {
    stroke: rgba(235, 235, 242, 0.55);
    stroke-dasharray: 3 3;
    filter: none;
  }
  .light-name {
    font-family: var(--font-body, 'Source Sans 3', sans-serif);
    font-size: 12px;
    font-weight: 500;
    fill: rgba(255, 255, 255, 0.85);
    paint-order: stroke;
    stroke: rgba(0, 0, 0, 0.8);
    stroke-width: 3;
    stroke-linejoin: round;
  }

  /* Pulse ring — re-mounts via {#key} on every state change, runs once. */
  .light-pulse {
    fill: none;
    stroke: var(--light-color, rgba(255, 220, 130, 0.8));
    stroke-width: 2;
    opacity: 0;
    transform-origin: center;
    transform-box: fill-box;
    animation: light-pulse 700ms ease-out 1;
    pointer-events: none;
  }
  @keyframes light-pulse {
    0%   { opacity: 0.85; transform: scale(0.85); }
    100% { opacity: 0;    transform: scale(2.4); }
  }
</style>
