import { expect, it, vi } from 'vitest'
import { createPanorama, projectorCorners } from '../../src/lib/quietAtlas/apartmentPanorama.js'

const names = ['Room', 'Screen', 'Hearth', 'Shade', 'Glass', 'GradientLow', 'GradientHigh']
const images = Object.fromEntries(names.map(key => [key, { width: 2720, height: 1560 }]))
const peaks = Object.fromEntries(names.map((key, i) => [key, i + 1]))
const lut = new Uint8Array(64 ** 3 * 3)
const pose = { yaw: -21, shift: -.193, lens: 24, desk: 0, cinema: 1 }
const lights = { shade: [1, .5, .1], glass: [0, 0, 0], low: [1, 0, 0], high: [0, 0, 1] }

function fixture() {
  const gl = {
    getParameter: () => 4096, createProgram: () => ({}), createShader: () => ({}),
    getShaderParameter: () => true, getProgramParameter: () => true, getError: () => 0,
    createTexture: () => ({}), getUniformLocation: (_, name) => name, isContextLost: () => false,
    NO_ERROR: 0, TEXTURE0: 0, TEXTURE_2D: 2, TEXTURE_3D: 3,
  }
  for (const key of [
    'shaderSource', 'compileShader', 'attachShader', 'deleteShader', 'linkProgram', 'useProgram',
    'pixelStorei', 'activeTexture', 'bindTexture', 'texParameteri', 'uniform1i', 'texImage2D',
    'texImage3D', 'viewport', 'uniform2f', 'uniform3f', 'drawArrays', 'deleteTexture',
    'deleteProgram', 'clearColor', 'clear', 'uniform4fv',
  ]) gl[key] = vi.fn()
  return { gl, canvas: { getContext: () => gl, width: 1280, height: 720 } }
}

it('keeps the continuing projector registered in the cinema view and rejects a plane behind the viewer', () => {
  const expected = [341.692, 131.771, 892.993, 98.471, 880.087, 374.059, 360.84, 476.392]
  const corners = projectorCorners(pose, 1280, 720)
  expected.forEach((v, i) => expect(corners?.[i]).toBeCloseTo(v, 2))
  expect(projectorCorners({ ...pose, yaw: 180 }, 1280, 720)).toBeNull()
})

it('uploads the layers once and updates only the display and linear gains', () => {
  const { gl, canvas } = fixture()
  const renderer = createPanorama(canvas, images, peaks, lut)
  const frame = { width: 1280, height: 720 }
  renderer.draw({ ...pose, original: pose, overlay: 'desk' }, lights, frame)
  expect(gl.texImage2D.mock.calls.slice(0, 7).map(args => args.at(-1))).toEqual(Object.values(images))
  expect(gl.texImage2D.mock.calls.at(-1).at(-1)).toBe(frame)
  expect(gl.texImage3D.mock.calls[0].at(-1)).toBe(lut)
  expect(gl.uniform1i).toHaveBeenLastCalledWith('overlay', 1)
  expect(gl.uniform3f).toHaveBeenCalledWith('gainScreen', 0, 0, 0)
  expect(gl.uniform3f).toHaveBeenCalledWith('gainHearth', 3, 3, 3)
  expect(gl.uniform3f).toHaveBeenCalledWith('gainShade', 4, 2, .4)
  expect(gl.uniform3f).toHaveBeenCalledWith('gainGlass', 0, 0, 0)
  expect(gl.uniform3f).toHaveBeenCalledWith('gainGradientLow', 6, 0, 0)
  expect(gl.uniform3f).toHaveBeenCalledWith('gainGradientHigh', 0, 0, 7)
  renderer.draw({ ...pose, original: pose, overlay: 'cinema' }, lights, frame)
  expect(gl.uniform1i).toHaveBeenLastCalledWith('overlay', 2)
  renderer.draw(pose, lights)
  expect(gl.uniform1i).toHaveBeenLastCalledWith('overlay', 0)
  expect(gl.texImage2D).toHaveBeenCalledTimes(10)
  expect(gl.drawArrays).toHaveBeenCalledTimes(3)
  renderer.close()
  renderer.close()
  expect(gl.deleteTexture).toHaveBeenCalledTimes(9)
  expect(gl.deleteProgram).toHaveBeenCalledTimes(1)
  expect(() => renderer.draw(pose, lights)).toThrow()
})

it('rejects malformed or unsupported packages and releases partial allocations', () => {
  const { gl, canvas } = fixture()
  expect(() => createPanorama(canvas, images, peaks, new Uint8Array(3))).toThrow()
  expect(() => createPanorama(canvas, images, { ...peaks, Shade: Infinity }, lut)).toThrow()
  expect(() => createPanorama(canvas, { ...images, Room: {} }, peaks, lut)).toThrow()
  expect(() => createPanorama({ getContext: () => null }, images, peaks, lut)).toThrow()
  gl.getError = () => 1
  expect(() => createPanorama(canvas, images, peaks, lut)).toThrow()
  expect(gl.deleteTexture).toHaveBeenCalledTimes(9)
  expect(gl.deleteProgram).toHaveBeenCalledTimes(1)
})
