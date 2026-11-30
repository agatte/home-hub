<script>
  /** @type {{x: number, y: number}} */
  export let from
  /** @type {{x: number, y: number}} */
  export let to
</script>

<!-- Matching marks indicate a timing association, without a direction or route. -->
<g class="pulse-link" aria-hidden="true">
  <circle cx={from.x} cy={from.y} r="12" />
  <circle cx={to.x} cy={to.y} r="12" />
</g>

<style>
  .pulse-link {
    fill: none;
    stroke: rgba(235, 235, 242, 0.85);
    stroke-width: 2;
    pointer-events: none;
    animation: association-pulse 1.2s ease-out 1 forwards;
  }

  @keyframes association-pulse {
    0% { opacity: 0; }
    20% { opacity: 0.85; }
    70% { opacity: 0.65; }
    100% { opacity: 0; }
  }

  @media (prefers-reduced-motion: reduce) {
    .pulse-link {
      animation: none;
      opacity: 0.75;
    }
  }
</style>
