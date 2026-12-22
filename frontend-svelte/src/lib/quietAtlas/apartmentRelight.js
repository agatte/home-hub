import { motionFetch, MotionAccessError } from './apartmentMotionAssets.js'
import { createPanorama, projectorCorners } from './apartmentPanorama.js'
import { hueLayers, watchHue } from './apartmentHue.js'

const poses = { rest: [-45, -.173], desk: [-70, -.154], cinema: [-21, -.193] }
const layers = ['Room', 'Screen', 'Hearth', 'Shade', 'Glass', 'GradientLow', 'GradientHigh']

export function roomPose({ appearance, move, slot }, view) {
  const { yaw, desk, cinema } = appearance
  const [start, a] = poses[move?.from.view ?? view]
  const [end, b] = poses[move?.to.view ?? view]
  const t = start === end ? 1 : (yaw - start) / (end - start)
  const shift = a + (b - a) * t
  const zoom = view === 'desk' ? t : start === -70 ? 1 - t : 0
  // Retain the original projected display animation in the new camera.
  let overlay = null
  if (move && slot < 210) {
    if (move.ignition) overlay = 'cinema'
    else if (move.phase.startsWith('desk-') && !move.from.desk && slot / 30 < 5.83) overlay = 'desk'
  }
  return {
    yaw: yaw - zoom * 9.75, shift: shift - zoom * .106, lens: 24 + zoom * 12,
    desk, cinema, original: { yaw, shift, lens: 24 }, overlay,
  }
}

// The old package remains usable on browsers without this optional renderer.
export function loadRoom(path, size, ready, denied, redraw) {
  const controller = new AbortController()
  const { signal } = controller
  function fallback() {
    if (signal.aborted) return
    close()
    ready(null)
  }
  const timer = setTimeout(fallback, 30000)
  const canvas = document.createElement('canvas')
  ;[canvas.width, canvas.height] = size
  let renderer, stop, lights = hueLayers(null)
  const get = name => motionFetch(path + '/panorama/' + name, signal)
  function close() {
    clearTimeout(timer)
    controller.abort()
    stop?.()
    renderer?.close()
    renderer = stop = null
  }
  async function start() {
    const images = {}
    try {
      const { peaks } = await (await get('meta')).json()
      const lut = new Uint8Array(await (await get('lut')).arrayBuffer())
      // Limit the burst of simultaneous texture requests on phones.
      for (const name of layers) {
        const blob = await (await get(name)).blob()
        images[name] = await createImageBitmap(blob, { colorSpaceConversion: 'none' })
        if (signal.aborted) return
      }
      renderer = createPanorama(canvas, images, peaks, lut)
      clearTimeout(timer)
      const paint = (ink, selection, view, image) => {
        const pose = roomPose(selection, view)
        renderer.draw(pose, lights, image)
        ink.drawImage(canvas, 0, 0)
        if (selection.projection) selection.projection = projectorCorners(pose, ...size)
      }
      let first = true
      stop = watchHue(next => {
        lights = next
        if (first) {
          first = false
          ready(paint)
        } else redraw()
      }, denied)
    } catch (error) {
      if (signal.aborted) return
      if (error instanceof MotionAccessError) {
        close()
        denied(error)
      } else fallback()
    } finally {
      for (const image of Object.values(images)) image.close()
    }
  }
  if (typeof createImageBitmap === 'function' && typeof WebGL2RenderingContext !== 'undefined') start()
  else fallback()
  return close
}
