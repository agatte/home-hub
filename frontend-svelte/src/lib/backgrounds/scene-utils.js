/**
 * Shared drawing utilities for Canvas2D background scenes.
 */

const TARGET_FPS = 15
const FRAME_INTERVAL = 1000 / TARGET_FPS

/**
 * Initialize a canvas with DPR scaling. Returns {ctx, w, h, dpr}.
 * @param {HTMLCanvasElement} canvas
 */
export function initSceneCanvas(canvas) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2)
  const w = canvas.clientWidth
  const h = canvas.clientHeight
  canvas.width = w * dpr
  canvas.height = h * dpr
  const ctx = canvas.getContext('2d')
  if (!ctx) throw new Error('canvas 2d context unavailable')
  ctx.scale(dpr, dpr)
  return { ctx, w, h, dpr }
}

/**
 * Create a 15fps animation loop. Returns a stop function.
 *
 * Honours prefers-reduced-motion: when set, the loop renders one frame so the
 * scene isn't a black rectangle, then stops. Pure-CSS gates can't do that for
 * canvas-based scenes — they just freeze whatever was last drawn.
 *
 * Also pauses when the document is hidden (tab backgrounded, kiosk screen
 * blanked) and resumes on visibility. Without this the loop keeps churning
 * the GPU while no one's watching.
 * @param {(time: number, dt: number) => void} onFrame
 */
export function createAnimationLoop(onFrame) {
  let animId = 0
  let lastFrame = 0
  let time = 0
  let running = false

  // matchMedia is unavailable during SSR — guard the access.
  const reduceMotion =
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches

  if (reduceMotion) {
    // One static frame so the scene shows something, then stop.
    requestAnimationFrame((ts) => onFrame(ts * 0.001, 0))
    return () => {}
  }

  function tick(ts) {
    if (!running) return
    animId = requestAnimationFrame(tick)
    const elapsed = ts - lastFrame
    if (elapsed < FRAME_INTERVAL) return
    lastFrame = ts - (elapsed % FRAME_INTERVAL)
    time += elapsed * 0.001
    onFrame(time, elapsed * 0.001)
  }

  function start() {
    if (running) return
    running = true
    // Re-prime lastFrame so the first post-resume tick doesn't see a
    // multi-second elapsed jump (would advance `time` discontinuously).
    lastFrame = performance.now()
    animId = requestAnimationFrame(tick)
  }

  function stop() {
    running = false
    cancelAnimationFrame(animId)
  }

  function onVisibilityChange() {
    if (typeof document === 'undefined') return
    if (document.hidden) stop()
    else start()
  }

  if (typeof document !== 'undefined') {
    document.addEventListener('visibilitychange', onVisibilityChange)
  }

  start()
  return () => {
    stop()
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', onVisibilityChange)
    }
  }
}

/**
 * Parse hex color to {r, g, b}.
 * @param {string} hex
 */
export function hexToRGB(hex) {
  const n = parseInt(hex.slice(1), 16)
  return { r: (n >> 16) & 0xff, g: (n >> 8) & 0xff, b: n & 0xff }
}

/**
 * Create an array of star objects.
 * @param {number} count
 * @param {number} w
 * @param {number} maxY - max Y position (stars only in upper portion)
 */
export function createStars(count, w, maxY) {
  const stars = []
  for (let i = 0; i < count; i++) {
    stars.push({
      x: Math.random() * w,
      y: Math.random() * maxY,
      phase: Math.random() * Math.PI * 2,
      size: Math.random() > 0.85 ? 2 : 1,
    })
  }
  return stars
}

/**
 * Rain drop system — creates and animates raindrops.
 */
export function createRainDrops(count, w, h) {
  const drops = []
  for (let i = 0; i < count; i++) {
    drops.push({
      x: Math.random() * w,
      y: Math.random() * h,
      speed: 3 + Math.random() * 4,
      length: 8 + Math.random() * 15,
      opacity: 0.1 + Math.random() * 0.2,
    })
  }
  return drops
}

/**
 * Snow flake system.
 */
export function createSnowFlakes(count, w, h) {
  const flakes = []
  for (let i = 0; i < count; i++) {
    flakes.push({
      x: Math.random() * w,
      y: Math.random() * h,
      speed: 0.5 + Math.random() * 1.5,
      size: 1 + Math.random() * 3,
      drift: Math.random() * Math.PI * 2,
      opacity: 0.3 + Math.random() * 0.5,
    })
  }
  return flakes
}
